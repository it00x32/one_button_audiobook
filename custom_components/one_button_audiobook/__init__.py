"""The One Button Audiobook integration."""

from __future__ import annotations

import logging
from typing import Any, TypeAlias

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import (
    CONF_ANNOUNCE_ENABLED,
    CONF_ANNOUNCE_PRE_CHIME,
    CONF_ANNOUNCE_TEMPLATE,
    CONF_ARTIST_ITEM_ID,
    CONF_ARTIST_NAME,
    CONF_ARTIST_PROVIDER,
    CONF_ARTIST_URI,
    CONF_MA_CONFIG_ENTRY_ID,
    CONF_SPEAKER_ENTITY_ID,
    CONF_START_EPISODE,
    CONF_START_VOLUME,
    CONF_TTS_ENTITY_ID,
    CONF_USE_START_VOLUME,
    DEFAULT_ANNOUNCE_ENABLED,
    DEFAULT_ANNOUNCE_PRE_CHIME,
    DEFAULT_ANNOUNCE_TEMPLATE,
    DEFAULT_NAME,
    DEFAULT_START_EPISODE,
    DEFAULT_START_VOLUME,
    DEFAULT_TTS_ENTITY_ID,
    DEFAULT_USE_START_VOLUME,
    PLATFORMS,
)
from .ma_client import (
    async_announce_album,
    async_fetch_artist_albums,
    async_play_album,
    async_stop_playback,
    format_announcement_message,
)
from .manager import AudiobookManager
from .storage import AudiobookStore

_LOGGER = logging.getLogger(__name__)

AudiobookConfigEntry: TypeAlias = ConfigEntry[AudiobookManager]


def _get_option(entry: ConfigEntry, key: str, default: Any) -> Any:
    """Return value from entry.options with fallback to entry.data."""
    if key in entry.options:
        return entry.options[key]
    return entry.data.get(key, default)


async def async_setup_entry(hass: HomeAssistant, entry: AudiobookConfigEntry) -> bool:
    """Set up One Button Audiobook from a config entry."""
    ma_entry_id: str = entry.data[CONF_MA_CONFIG_ENTRY_ID]
    device_name: str = entry.title or DEFAULT_NAME

    artist_name: str = str(_get_option(entry, CONF_ARTIST_NAME, "") or "")
    artist_uri: str = str(_get_option(entry, CONF_ARTIST_URI, "") or "")
    artist_item_id: str = str(_get_option(entry, CONF_ARTIST_ITEM_ID, "") or "")
    artist_provider: str = str(_get_option(entry, CONF_ARTIST_PROVIDER, "") or "")
    initial_start_episode: int = int(
        _get_option(entry, CONF_START_EPISODE, DEFAULT_START_EPISODE)
    )

    speaker_entity_id: str = str(_get_option(entry, CONF_SPEAKER_ENTITY_ID, "") or "")
    use_start_volume: bool = bool(
        _get_option(entry, CONF_USE_START_VOLUME, DEFAULT_USE_START_VOLUME)
    )
    start_volume: int | None = int(
        _get_option(entry, CONF_START_VOLUME, DEFAULT_START_VOLUME)
    )
    announce_enabled: bool = bool(
        _get_option(entry, CONF_ANNOUNCE_ENABLED, DEFAULT_ANNOUNCE_ENABLED)
    )
    tts_entity_id: str = str(
        _get_option(entry, CONF_TTS_ENTITY_ID, DEFAULT_TTS_ENTITY_ID) or ""
    )
    announce_template: str = str(
        _get_option(entry, CONF_ANNOUNCE_TEMPLATE, DEFAULT_ANNOUNCE_TEMPLATE)
        or DEFAULT_ANNOUNCE_TEMPLATE
    )
    announce_pre_chime: bool = bool(
        _get_option(entry, CONF_ANNOUNCE_PRE_CHIME, DEFAULT_ANNOUNCE_PRE_CHIME)
    )

    store = AudiobookStore(hass, entry.entry_id)

    async def _fetch_albums(
        name: str, item_id: str, provider: str
    ) -> list[dict[str, Any]]:
        return await async_fetch_artist_albums(
            hass,
            ma_entry_id,
            name,
            item_id,
            provider,
        )

    async def _play_album(
        album_uri: str,
        use_vol: bool,
        vol: int | None,
    ) -> None:
        await async_play_album(
            hass,
            manager.speaker_entity_id,
            album_uri,
            use_start_volume=use_vol,
            start_volume=vol,
        )

    async def _announce_album(album: Any) -> None:
        message = format_announcement_message(
            manager.announce_template,
            artist_name=manager.artist_name,
            album_title=album.name,
            episode_number=album.index,
            total_episodes=manager.total_episodes,
        )
        announce_vol = (
            manager.start_volume if manager.use_start_volume else None
        )
        await async_announce_album(
            hass,
            ma_entry_id,
            manager.speaker_entity_id,
            message,
            manager.tts_entity_id,
            use_pre_announce=manager.announce_pre_chime,
            announce_volume=announce_vol,
        )

    async def _stop_playback() -> None:
        await async_stop_playback(hass, manager.speaker_entity_id)

    manager = AudiobookManager(
        entry_id=entry.entry_id,
        device_name=device_name,
        artist_name=artist_name,
        artist_uri=artist_uri,
        artist_item_id=artist_item_id,
        artist_provider=artist_provider,
        speaker_entity_id=speaker_entity_id,
        use_start_volume=use_start_volume,
        start_volume=start_volume,
        initial_start_episode=initial_start_episode,
        fetch_albums=_fetch_albums,
        play_album=_play_album,
        announce_album=_announce_album,
        stop_playback=_stop_playback,
        load_state=store.async_load,
        save_state=store.async_save,
        announce_enabled=announce_enabled,
        tts_entity_id=tts_entity_id,
        announce_template=announce_template,
        announce_pre_chime=announce_pre_chime,
    )

    try:
        await manager.async_initialize()
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning(
            "Initial album sync failed for '%s' (%s); entities will still be created so you can retry Sync.",
            artist_name or device_name,
            err,
        )

    entry.runtime_data = manager
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _async_options_updated(
    hass: HomeAssistant, entry: AudiobookConfigEntry
) -> None:
    """Handle options update live, including switching to a new artist."""
    manager = entry.runtime_data
    manager.update_options(
        speaker_entity_id=str(_get_option(entry, CONF_SPEAKER_ENTITY_ID, "") or ""),
        use_start_volume=bool(
            _get_option(entry, CONF_USE_START_VOLUME, DEFAULT_USE_START_VOLUME)
        ),
        start_volume=int(_get_option(entry, CONF_START_VOLUME, DEFAULT_START_VOLUME)),
        announce_enabled=bool(
            _get_option(entry, CONF_ANNOUNCE_ENABLED, DEFAULT_ANNOUNCE_ENABLED)
        ),
        tts_entity_id=str(
            _get_option(entry, CONF_TTS_ENTITY_ID, DEFAULT_TTS_ENTITY_ID) or ""
        ),
        announce_template=str(
            _get_option(entry, CONF_ANNOUNCE_TEMPLATE, DEFAULT_ANNOUNCE_TEMPLATE)
            or DEFAULT_ANNOUNCE_TEMPLATE
        ),
        announce_pre_chime=bool(
            _get_option(entry, CONF_ANNOUNCE_PRE_CHIME, DEFAULT_ANNOUNCE_PRE_CHIME)
        ),
    )

    new_artist_uri = str(_get_option(entry, CONF_ARTIST_URI, "") or "")
    new_artist_name = str(_get_option(entry, CONF_ARTIST_NAME, "") or "")
    new_artist_item_id = str(_get_option(entry, CONF_ARTIST_ITEM_ID, "") or "")
    new_artist_provider = str(_get_option(entry, CONF_ARTIST_PROVIDER, "") or "")
    new_start_episode = int(
        _get_option(entry, CONF_START_EPISODE, DEFAULT_START_EPISODE)
    )

    if new_artist_uri != manager.artist_uri:
        try:
            await manager.async_switch_artist(
                artist_name=new_artist_name,
                artist_uri=new_artist_uri,
                artist_item_id=new_artist_item_id,
                artist_provider=new_artist_provider,
                start_episode=new_start_episode,
            )
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning(
                "Album sync after switching artist to '%s' failed (%s); retry via Sync button.",
                new_artist_name,
                err,
            )


async def async_unload_entry(hass: HomeAssistant, entry: AudiobookConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Clean up persisted storage when the config entry is removed."""
    store = AudiobookStore(hass, entry.entry_id)
    await store.async_remove()
