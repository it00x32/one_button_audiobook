"""Button entities for One Button Audiobook."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import AudiobookConfigEntry
from .const import DOMAIN
from .manager import AudiobookManager


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AudiobookConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up button entities for a One Button Audiobook config entry."""
    manager = entry.runtime_data
    async_add_entities(
        [
            PlayNextAudiobookButton(manager),
            ReplayCurrentAudiobookButton(manager),
            StopAudiobookButton(manager),
            SyncAudiobookAlbumsButton(manager),
        ]
    )


class _BaseAudiobookButton(ButtonEntity):
    """Base class for One Button Audiobook button entities."""

    _attr_has_entity_name = True

    def __init__(self, manager: AudiobookManager, suffix: str) -> None:
        self._manager = manager
        self._attr_unique_id = f"{manager.entry_id}_{suffix}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, manager.entry_id)},
            name=manager.artist_name,
            manufacturer="One Button Audiobook",
            model="Music Assistant Audiobook Series",
        )


class PlayNextAudiobookButton(_BaseAudiobookButton):
    """Primary button: play the next audiobook album."""

    _attr_translation_key = "play_next"
    _attr_icon = "mdi:play-box-outline"

    def __init__(self, manager: AudiobookManager) -> None:
        super().__init__(manager, "play_next")

    async def async_press(self) -> None:
        """Play the next album in the numbered sequence."""
        await self._manager.async_play_next()


class ReplayCurrentAudiobookButton(_BaseAudiobookButton):
    """Secondary button: replay the current/last played album."""

    _attr_translation_key = "replay_current"
    _attr_icon = "mdi:replay"

    def __init__(self, manager: AudiobookManager) -> None:
        super().__init__(manager, "replay_current")

    async def async_press(self) -> None:
        """Replay the currently selected album without advancing."""
        await self._manager.async_replay_current()


class StopAudiobookButton(_BaseAudiobookButton):
    """Stop button: stop playback on the configured speaker."""

    _attr_translation_key = "stop"
    _attr_icon = "mdi:stop-circle-outline"

    def __init__(self, manager: AudiobookManager) -> None:
        super().__init__(manager, "stop")

    async def async_press(self) -> None:
        """Stop playback on the target speaker."""
        await self._manager.async_stop()


class SyncAudiobookAlbumsButton(_BaseAudiobookButton):
    """Button to re-sync and re-number the artist's albums from Music Assistant."""

    _attr_translation_key = "sync_albums"
    _attr_icon = "mdi:sync"

    def __init__(self, manager: AudiobookManager) -> None:
        super().__init__(manager, "sync_albums")

    async def async_press(self) -> None:
        """Re-fetch and re-number albums from Music Assistant."""
        await self._manager.async_sync()
