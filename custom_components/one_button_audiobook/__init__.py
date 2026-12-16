"""The One Button Audiobook integration."""

from __future__ import annotations

import logging
from typing import Any, TypeAlias

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import (
    CONF_ARTIST_ITEM_ID,
    CONF_ARTIST_NAME,
    CONF_ARTIST_PROVIDER,
    CONF_MA_CONFIG_ENTRY_ID,
    CONF_SPEAKER_ENTITY_ID,
    CONF_START_EPISODE,
    CONF_START_VOLUME,
    CONF_USE_START_VOLUME,
    DEFAULT_START_EPISODE,
    DEFAULT_START_VOLUME,
    DEFAULT_USE_START_VOLUME,
    PLATFORMS,
)
from .ma_client import async_fetch_artist_albums, async_play_album, async_stop_playback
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
    artist_name: str = entry.data[CONF_ARTIST_NAME]
    artist_item_id: str = entry.data[CONF_ARTIST_ITEM_ID]
    artist_provider: str = entry.data[CONF_ARTIST_PROVIDER]
    initial_start_episode: int = int(
        entry.data.get(CONF_START_EPISODE, DEFAULT_START_EPISODE)
    )

    speaker_entity_id: str = _get_option(entry, CONF_SPEAKER_ENTITY_ID, "")
    use_start_volume: bool = bool(
        _get_option(entry, CONF_USE_START_VOLUME, DEFAULT_USE_START_VOLUME)
    )
    start_volume: int | None = int(
        _get_option(entry, CONF_START_VOLUME, DEFAULT_START_VOLUME)
    )

    store = AudiobookStore(hass, entry.entry_id)

    async def _fetch_albums() -> list[dict[str, Any]]:
        return await async_fetch_artist_albums(
            hass,
            ma_entry_id,
            artist_name,
            artist_item_id,
            artist_provider,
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

    async def _stop_playback() -> None:
        await async_stop_playback(hass, manager.speaker_entity_id)

    manager = AudiobookManager(
        entry_id=entry.entry_id,
        artist_name=artist_name,
        speaker_entity_id=speaker_entity_id,
        use_start_volume=use_start_volume,
        start_volume=start_volume,
        initial_start_episode=initial_start_episode,
        fetch_albums=_fetch_albums,
        play_album=_play_album,
        stop_playback=_stop_playback,
        load_state=store.async_load,
        save_state=store.async_save,
    )

    try:
        await manager.async_initialize()
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning(
            "Initial album sync failed for '%s' (%s); entities will still be created so you can retry Sync.",
            artist_name,
            err,
        )

    entry.runtime_data = manager
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _async_options_updated(
    hass: HomeAssistant, entry: AudiobookConfigEntry
) -> None:
    """Handle options update without reloading the entire entry."""
    manager = entry.runtime_data
    manager.update_options(
        speaker_entity_id=_get_option(entry, CONF_SPEAKER_ENTITY_ID, ""),
        use_start_volume=bool(
            _get_option(entry, CONF_USE_START_VOLUME, DEFAULT_USE_START_VOLUME)
        ),
        start_volume=int(_get_option(entry, CONF_START_VOLUME, DEFAULT_START_VOLUME)),
    )


async def async_unload_entry(hass: HomeAssistant, entry: AudiobookConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Clean up persisted storage when the config entry is removed."""
    store = AudiobookStore(hass, entry.entry_id)
    await store.async_remove()
