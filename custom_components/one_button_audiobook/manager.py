"""Core state machine and coordinator for a One Button Audiobook instance."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
import logging
from typing import Any

from .sorting import AlbumEntry, deduplicate_and_sort_albums
from .storage import AudiobookState

_LOGGER = logging.getLogger(__name__)

FetchAlbumsFn = Callable[[str, str, str], Awaitable[list[dict[str, Any]]]]
PlayAlbumFn = Callable[[str, bool, int | None], Awaitable[None]]
AnnounceAlbumFn = Callable[[AlbumEntry], Awaitable[None]]
StopPlaybackFn = Callable[[], Awaitable[None]]
SaveStateFn = Callable[[AudiobookState], Awaitable[None]]
LoadStateFn = Callable[[], Awaitable[AudiobookState]]


class AudiobookManager:
    """Manages numbered audiobook albums, playback progression, sync, and artist switching."""

    def __init__(
        self,
        *,
        entry_id: str,
        device_name: str,
        artist_name: str,
        artist_uri: str,
        artist_item_id: str,
        artist_provider: str,
        speaker_entity_id: str,
        use_start_volume: bool,
        start_volume: int | None,
        initial_start_episode: int,
        fetch_albums: FetchAlbumsFn,
        play_album: PlayAlbumFn,
        stop_playback: StopPlaybackFn,
        load_state: LoadStateFn,
        save_state: SaveStateFn,
        announce_album: AnnounceAlbumFn | None = None,
        announce_enabled: bool = False,
        tts_entity_id: str = "",
        announce_template: str = "{artist}: {title}",
        announce_pre_chime: bool = False,
    ) -> None:
        self.entry_id = entry_id
        self.device_name = device_name
        self.artist_name = artist_name
        self.artist_uri = artist_uri
        self.artist_item_id = artist_item_id
        self.artist_provider = artist_provider
        self.speaker_entity_id = speaker_entity_id
        self.use_start_volume = use_start_volume
        self.start_volume = start_volume
        self.announce_enabled = announce_enabled
        self.tts_entity_id = tts_entity_id
        self.announce_template = announce_template
        self.announce_pre_chime = announce_pre_chime
        self._initial_start_episode = max(1, int(initial_start_episode))
        self._fetch_albums = fetch_albums
        self._play_album = play_album
        self._announce_album = announce_album
        self._stop_playback = stop_playback
        self._load_state = load_state
        self._save_state = save_state

        self.state = AudiobookState(next_episode=self._initial_start_episode)
        self._listeners: list[Callable[[], None]] = []

    @property
    def has_artist(self) -> bool:
        """Return True if an artist is currently configured."""
        return bool(self.artist_uri and self.artist_name)

    def add_listener(self, callback: Callable[[], None]) -> Callable[[], None]:
        """Register a callback invoked whenever state changes."""
        self._listeners.append(callback)

        def _remove() -> None:
            if callback in self._listeners:
                self._listeners.remove(callback)

        return _remove

    def _notify_listeners(self) -> None:
        for callback in list(self._listeners):
            callback()

    def update_options(
        self,
        *,
        speaker_entity_id: str,
        use_start_volume: bool,
        start_volume: int | None,
        announce_enabled: bool | None = None,
        tts_entity_id: str | None = None,
        announce_template: str | None = None,
        announce_pre_chime: bool | None = None,
    ) -> None:
        """Apply updated speaker/volume/TTS options without changing the artist."""
        self.speaker_entity_id = speaker_entity_id
        self.use_start_volume = use_start_volume
        self.start_volume = start_volume
        if announce_enabled is not None:
            self.announce_enabled = announce_enabled
        if tts_entity_id is not None:
            self.tts_entity_id = tts_entity_id
        if announce_template is not None:
            self.announce_template = announce_template
        if announce_pre_chime is not None:
            self.announce_pre_chime = announce_pre_chime
        self._notify_listeners()

    async def async_switch_artist(
        self,
        *,
        artist_name: str,
        artist_uri: str,
        artist_item_id: str,
        artist_provider: str,
        start_episode: int = 1,
    ) -> int:
        """Switch to a new artist, reload all albums from scratch, and start at start_episode (default 1)."""
        self.artist_name = artist_name
        self.artist_uri = artist_uri
        self.artist_item_id = artist_item_id
        self.artist_provider = artist_provider
        self._initial_start_episode = max(1, int(start_episode))
        self.state = AudiobookState(next_episode=self._initial_start_episode)

        if not self.has_artist:
            await self._save_state(self.state)
            self._notify_listeners()
            return 0

        return await self.async_sync(apply_initial_start=True)

    @property
    def total_episodes(self) -> int:
        """Return total number of synced albums."""
        return len(self.state.albums)

    def get_album(self, episode_number: int | None) -> AlbumEntry | None:
        """Return the 1-based AlbumEntry or None if out of bounds."""
        if episode_number is None:
            return None
        if 1 <= episode_number <= len(self.state.albums):
            return self.state.albums[episode_number - 1]
        return None

    @property
    def current_album(self) -> AlbumEntry | None:
        """Return the currently/last played album."""
        return self.get_album(self.state.current_episode)

    @property
    def next_album(self) -> AlbumEntry | None:
        """Return the album queued for the next button press, or None if finished."""
        if self.state.end_reached:
            return None
        return self.get_album(self.state.next_episode)

    async def async_initialize(self) -> None:
        """Load persisted state and perform an initial sync if an artist is set and cache is empty."""
        loaded = await self._load_state()
        if not self.has_artist:
            self.state = AudiobookState(next_episode=1)
            self._notify_listeners()
            return

        if loaded.albums:
            self.state = loaded
            self._clamp_indices()
            self._notify_listeners()
            return

        self.state = AudiobookState(next_episode=self._initial_start_episode)
        await self.async_sync(apply_initial_start=True)

    def _clamp_indices(self) -> None:
        total = len(self.state.albums)
        if total == 0:
            self.state.current_episode = None
            self.state.next_episode = 1
            self.state.end_reached = False
            return

        if self.state.current_episode is not None and not (
            1 <= self.state.current_episode <= total
        ):
            self.state.current_episode = None

        if self.state.next_episode < 1:
            self.state.next_episode = 1
        elif self.state.next_episode > total:
            self.state.next_episode = total

    async def async_sync(self, *, apply_initial_start: bool = False) -> int:
        """Fetch albums from Music Assistant, sort/number them, and preserve playback position."""
        if not self.has_artist:
            _LOGGER.warning(
                "One Button Audiobook (%s): No artist selected yet; configure an artist in Options first.",
                self.device_name,
            )
            return 0

        prev_current_album = self.current_album
        prev_next_album = self.next_album
        was_end_reached = self.state.end_reached
        prev_total = len(self.state.albums)

        raw_albums = await self._fetch_albums(
            self.artist_name,
            self.artist_item_id,
            self.artist_provider,
        )
        new_albums = deduplicate_and_sort_albums(raw_albums)
        uri_to_index = {album.uri: album.index for album in new_albums}

        self.state.albums = new_albums
        self.state.last_sync = datetime.now(timezone.utc).isoformat()
        new_total = len(new_albums)

        if new_total == 0:
            self.state.current_episode = None
            self.state.next_episode = 1
            self.state.end_reached = False
        elif apply_initial_start:
            self.state.current_episode = None
            self.state.next_episode = min(self._initial_start_episode, new_total)
            self.state.end_reached = False
        else:
            # Preserve current_episode by stable URI when possible
            if prev_current_album and prev_current_album.uri in uri_to_index:
                self.state.current_episode = uri_to_index[prev_current_album.uri]
            elif (
                self.state.current_episode is not None
                and self.state.current_episode > new_total
            ):
                self.state.current_episode = new_total

            # Preserve next_episode or advance into newly added episodes after end_reached
            if was_end_reached:
                if (
                    self.state.current_episode is not None
                    and self.state.current_episode < new_total
                ):
                    self.state.next_episode = self.state.current_episode + 1
                    self.state.end_reached = False
                elif new_total > prev_total:
                    self.state.next_episode = prev_total + 1
                    self.state.end_reached = False
                else:
                    self.state.next_episode = new_total
                    self.state.end_reached = True
            elif prev_next_album and prev_next_album.uri in uri_to_index:
                self.state.next_episode = uri_to_index[prev_next_album.uri]
                self.state.end_reached = False
            else:
                self.state.next_episode = max(
                    1, min(self.state.next_episode, new_total)
                )
                self.state.end_reached = False

        await self._save_state(self.state)
        self._notify_listeners()
        return new_total

    async def async_set_next_episode(self, episode_number: int) -> None:
        """Manually set the next episode number (1-based) and clear end_reached."""
        total = len(self.state.albums)
        if total == 0:
            self.state.next_episode = 1
            self.state.end_reached = False
        else:
            self.state.next_episode = max(1, min(int(episode_number), total))
            self.state.end_reached = False

        await self._save_state(self.state)
        self._notify_listeners()

    async def async_play_next(self) -> AlbumEntry | None:
        """Play the next album and advance the counter; stop without looping at the end."""
        if not self.has_artist:
            _LOGGER.warning(
                "One Button Audiobook (%s): No artist selected yet; configure an artist in Options first.",
                self.device_name,
            )
            return None

        if not self.state.albums:
            _LOGGER.warning(
                "One Button Audiobook (%s): No albums synced yet; run Sync first.",
                self.artist_name,
            )
            return None

        if self.state.end_reached:
            _LOGGER.info(
                "One Button Audiobook (%s): End of album list reached (%d/%d). Playback stopped.",
                self.artist_name,
                len(self.state.albums),
                len(self.state.albums),
            )
            return None

        album = self.get_album(self.state.next_episode)
        if album is None:
            self.state.end_reached = True
            await self._save_state(self.state)
            self._notify_listeners()
            return None

        if self.announce_enabled and self.tts_entity_id and self._announce_album is not None:
            await self._announce_album(album)

        await self._play_album(album.uri, self.use_start_volume, self.start_volume)

        self.state.current_episode = album.index
        if album.index >= len(self.state.albums):
            self.state.next_episode = len(self.state.albums)
            self.state.end_reached = True
        else:
            self.state.next_episode = album.index + 1
            self.state.end_reached = False

        await self._save_state(self.state)
        self._notify_listeners()
        return album

    async def async_replay_current(self) -> AlbumEntry | None:
        """Replay the current/last played album without advancing next_episode."""
        album = self.current_album
        if album is None:
            _LOGGER.info(
                "One Button Audiobook (%s): No current episode to replay yet.",
                self.device_name,
            )
            return None

        if self.announce_enabled and self.tts_entity_id and self._announce_album is not None:
            await self._announce_album(album)

        await self._play_album(album.uri, self.use_start_volume, self.start_volume)
        return album

    async def async_stop(self) -> None:
        """Stop playback on the configured speaker without changing episode progress."""
        await self._stop_playback()
