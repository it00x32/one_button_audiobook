"""Unit tests for AudiobookManager state machine, artist switching, and playback rules."""

from __future__ import annotations

import asyncio
import importlib.util
from pathlib import Path
import sys
import types
from typing import Any

# Load package modules directly without importing Home Assistant core
_PKG_DIR = (
    Path(__file__).resolve().parents[1] / "custom_components" / "one_button_audiobook"
)


def _load_pkg() -> tuple[Any, Any, Any]:
    pkg_name = "one_button_audiobook_testpkg"
    if pkg_name not in sys.modules:
        pkg = types.ModuleType(pkg_name)
        pkg.__path__ = [str(_PKG_DIR)]
        sys.modules[pkg_name] = pkg

    def _load(mod_name: str) -> Any:
        full_name = f"{pkg_name}.{mod_name}"
        if full_name in sys.modules:
            return sys.modules[full_name]
        spec = importlib.util.spec_from_file_location(
            full_name, _PKG_DIR / f"{mod_name}.py"
        )
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        sys.modules[full_name] = mod
        spec.loader.exec_module(mod)
        return mod

    _load("const")
    _load("sorting")
    storage = _load("storage")
    manager = _load("manager")
    ma_client = _load("ma_client")
    return storage, manager, ma_client


storage_mod, manager_mod, ma_client_mod = _load_pkg()


def _make_manager(
    albums_by_artist: dict[str, list[dict[str, Any]]],
    *,
    artist_name: str = "Sherlock Holmes Chronicles",
    artist_uri: str = "library://artist/52",
    artist_item_id: str = "52",
    artist_provider: str = "library",
    initial_start_episode: int = 1,
    use_start_volume: bool = False,
    start_volume: int | None = 25,
) -> tuple[Any, list[tuple[str, bool, int | None]], list[Any], list[bool]]:
    saved: list[Any] = []
    played: list[tuple[str, bool, int | None]] = []
    stopped: list[bool] = []

    async def _fetch(name: str, item_id: str, provider: str) -> list[dict[str, Any]]:
        return list(albums_by_artist.get(name, []))

    async def _play(uri: str, use_vol: bool, vol: int | None) -> None:
        played.append((uri, use_vol, vol))

    async def _stop() -> None:
        stopped.append(True)

    async def _load() -> Any:
        return storage_mod.AudiobookState()

    async def _save(state: Any) -> None:
        saved.append(state.to_dict())

    mgr = manager_mod.AudiobookManager(
        entry_id="test_entry",
        device_name="One Button Audiobook",
        artist_name=artist_name,
        artist_uri=artist_uri,
        artist_item_id=artist_item_id,
        artist_provider=artist_provider,
        speaker_entity_id="media_player.bedroom",
        use_start_volume=use_start_volume,
        start_volume=start_volume,
        initial_start_episode=initial_start_episode,
        fetch_albums=_fetch,
        play_album=_play,
        stop_playback=_stop,
        load_state=_load,
        save_state=_save,
    )
    return mgr, played, saved, stopped


def test_play_next_replay_stop_and_stop_at_end() -> None:
    catalog = {
        "Sherlock Holmes Chronicles": [
            {"name": "Folge 1: Eins", "uri": "apple_music://album/1"},
            {"name": "Folge 2: Zwei", "uri": "apple_music://album/2"},
            {"name": "Folge 3: Drei", "uri": "apple_music://album/3"},
        ]
    }
    mgr, played, _, stopped = _make_manager(
        catalog, initial_start_episode=2, use_start_volume=True, start_volume=30
    )

    async def _run() -> None:
        await mgr.async_initialize()
        assert mgr.device_name == "One Button Audiobook"
        assert mgr.total_episodes == 3
        assert mgr.state.next_episode == 2
        assert mgr.state.current_episode is None

        # Replay before anything played does nothing
        assert await mgr.async_replay_current() is None
        assert played == []

        # First press plays episode 2, advances next to 3
        ep2 = await mgr.async_play_next()
        assert ep2 is not None and ep2.index == 2
        assert mgr.state.current_episode == 2
        assert mgr.state.next_episode == 3
        assert mgr.state.end_reached is False
        assert played[-1] == ("apple_music://album/2", True, 30)

        # Replay plays episode 2 again without changing next_episode (3)
        replayed = await mgr.async_replay_current()
        assert replayed is not None and replayed.index == 2
        assert mgr.state.current_episode == 2
        assert mgr.state.next_episode == 3
        assert len(played) == 2

        # Stop calls stop callback without changing current_episode or next_episode
        await mgr.async_stop()
        assert len(stopped) == 1
        assert mgr.state.current_episode == 2
        assert mgr.state.next_episode == 3

        # Next press plays episode 3 (last) and marks end_reached=True
        ep3 = await mgr.async_play_next()
        assert ep3 is not None and ep3.index == 3
        assert mgr.state.current_episode == 3
        assert mgr.state.end_reached is True

        # Pressing again stops (no loop!)
        assert await mgr.async_play_next() is None
        assert len(played) == 3

        # Manually editing next_episode clears end_reached and resumes from chosen episode
        await mgr.async_set_next_episode(1)
        assert mgr.state.end_reached is False
        assert mgr.state.next_episode == 1
        ep1 = await mgr.async_play_next()
        assert ep1 is not None and ep1.index == 1

    asyncio.run(_run())


def test_sync_preserves_position_and_unlocks_new_episodes() -> None:
    albums = [
        {"name": "Folge 1: Eins", "uri": "apple_music://album/1"},
        {"name": "Folge 2: Zwei", "uri": "apple_music://album/2"},
    ]
    mgr, played, _, _ = _make_manager({"Sherlock Holmes Chronicles": albums})

    async def _run() -> None:
        await mgr.async_initialize()
        await mgr.async_play_next()  # #1
        await mgr.async_play_next()  # #2 -> end_reached=True
        assert mgr.state.end_reached is True

        # A prequel (0) and a new episode (3) appear in Music Assistant
        albums.append({"name": "Folge 0: Prolog", "uri": "apple_music://album/0"})
        albums.append({"name": "Folge 3: Drei", "uri": "apple_music://album/3"})

        total = await mgr.async_sync()
        assert total == 4
        # Current episode URI (album/2) is now at index 3, so next should be index 4 (album/3)
        assert mgr.state.current_episode == 3
        assert mgr.state.next_episode == 4
        assert mgr.state.end_reached is False

        ep = await mgr.async_play_next()
        assert ep is not None and ep.uri == "apple_music://album/3"
        assert played[-1][0] == "apple_music://album/3"

    asyncio.run(_run())


def test_switch_artist_reloads_and_resets_to_episode_one() -> None:
    catalog = {
        "Sherlock Holmes Chronicles": [
            {"name": "Folge 1: Eins", "uri": "apple_music://album/1"},
            {"name": "Folge 2: Zwei", "uri": "apple_music://album/2"},
        ],
        "Küsten-Krimi": [
            {"name": "Folge 1: Nebel", "uri": "apple_music://album/101"},
            {"name": "Folge 2: Flut", "uri": "apple_music://album/102"},
            {"name": "Folge 3: Sturm", "uri": "apple_music://album/103"},
        ],
    }
    # Start without an artist configured yet
    mgr, played, _, _ = _make_manager(
        catalog,
        artist_name="",
        artist_uri="",
        artist_item_id="",
        artist_provider="",
    )

    async def _run() -> None:
        await mgr.async_initialize()
        assert mgr.has_artist is False
        assert mgr.total_episodes == 0
        assert await mgr.async_play_next() is None

        # Configure first artist
        count = await mgr.async_switch_artist(
            artist_name="Sherlock Holmes Chronicles",
            artist_uri="library://artist/52",
            artist_item_id="52",
            artist_provider="library",
            start_episode=1,
        )
        assert count == 2
        await mgr.async_play_next()
        assert mgr.state.current_episode == 1
        assert mgr.state.next_episode == 2

        # Switch to second artist -> reloads cleanly and starts at episode 1
        count2 = await mgr.async_switch_artist(
            artist_name="Küsten-Krimi",
            artist_uri="library://artist/25",
            artist_item_id="25",
            artist_provider="library",
        )
        assert count2 == 3
        assert mgr.artist_name == "Küsten-Krimi"
        assert mgr.state.current_episode is None
        assert mgr.state.next_episode == 1
        assert mgr.state.end_reached is False

        first_kk = await mgr.async_play_next()
        assert first_kk is not None and first_kk.uri == "apple_music://album/101"
        assert played[-1][0] == "apple_music://album/101"

    asyncio.run(_run())


def test_play_album_enforces_replace_no_radio_and_optional_volume() -> None:
    calls: list[tuple[str, str, dict[str, Any], dict[str, Any] | None]] = []

    class _FakeServices:
        async def async_call(
            self,
            domain: str,
            service: str,
            service_data: dict[str, Any],
            *,
            target: dict[str, Any] | None = None,
            blocking: bool = False,
        ) -> None:
            calls.append((domain, service, service_data, target))

    class _FakeHass:
        services = _FakeServices()

    async def _run() -> None:
        await ma_client_mod.async_play_album(
            _FakeHass(),
            "media_player.bedroom",
            "apple_music://album/1451507025",
            use_start_volume=True,
            start_volume=25,
        )
        assert len(calls) == 2
        assert calls[0] == (
            "media_player",
            "volume_set",
            {"entity_id": "media_player.bedroom", "volume_level": 0.25},
            None,
        )
        assert calls[1] == (
            "music_assistant",
            "play_media",
            {
                "media_id": "apple_music://album/1451507025",
                "media_type": "album",
                "enqueue": "replace",
                "radio_mode": False,
            },
            {"entity_id": "media_player.bedroom"},
        )

        await ma_client_mod.async_stop_playback(
            _FakeHass(), "media_player.bedroom"
        )
        assert calls[2] == (
            "media_player",
            "media_stop",
            {},
            {"entity_id": "media_player.bedroom"},
        )

    asyncio.run(_run())


def test_optional_tts_announcement_runs_before_playback_only_when_enabled() -> None:
    events: list[str] = []

    async def _fetch(_name: str, _item_id: str, _provider: str) -> list[dict[str, Any]]:
        return [{"name": "Folge 1: Start", "uri": "apple_music://album/1"}]

    async def _play(uri: str, _use_vol: bool, _vol: int | None) -> None:
        events.append(f"play:{uri}")

    async def _announce(album: Any) -> None:
        events.append(f"announce:{album.name}")

    async def _stop() -> None:
        pass

    async def _load() -> Any:
        return storage_mod.AudiobookState()

    async def _save(_state: Any) -> None:
        pass

    async def _run() -> None:
        mgr = manager_mod.AudiobookManager(
            entry_id="e1",
            device_name="One Button Audiobook",
            artist_name="Sherlock",
            artist_uri="apple_music://artist/1",
            artist_item_id="1",
            artist_provider="apple_music",
            speaker_entity_id="media_player.bedroom",
            use_start_volume=False,
            start_volume=25,
            initial_start_episode=1,
            fetch_albums=_fetch,
            play_album=_play,
            announce_album=_announce,
            stop_playback=_stop,
            load_state=_load,
            save_state=_save,
        )
        await mgr.async_initialize()

        # Disabled by default -> no announcement
        await mgr.async_play_next()
        assert events == ["play:apple_music://album/1"]

        # Enable live via update_options -> announces before replay
        events.clear()
        mgr.update_options(
            speaker_entity_id="media_player.bedroom",
            use_start_volume=True,
            start_volume=30,
            announce_enabled=True,
            tts_entity_id="tts.piper",
        )
        await mgr.async_replay_current()
        assert events == ["announce:Folge 1: Start", "play:apple_music://album/1"]

    asyncio.run(_run())
