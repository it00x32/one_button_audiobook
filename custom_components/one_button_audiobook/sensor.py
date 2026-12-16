"""Sensor entity showing current/next audiobook status and metadata."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from homeassistant.components.sensor import SensorEntity, SensorStateClass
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
    """Set up sensor entities for a One Button Audiobook config entry."""
    manager = entry.runtime_data
    async_add_entities(
        [
            AudiobookStatusSensor(manager),
            TotalAlbumsSensor(manager),
        ]
    )


class AudiobookStatusSensor(SensorEntity):
    """Displays the current episode title and exposes album list & progress attributes."""

    _attr_has_entity_name = True
    _attr_translation_key = "status"
    _attr_icon = "mdi:book-music"

    def __init__(self, manager: AudiobookManager) -> None:
        self._manager = manager
        self._unsub: Callable[[], None] | None = None
        self._attr_unique_id = f"{manager.entry_id}_status"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, manager.entry_id)},
            name=manager.device_name,
            manufacturer="One Button Audiobook",
            model="Music Assistant Audiobook Player",
        )

    async def async_added_to_hass(self) -> None:
        """Subscribe to manager state updates."""
        self._unsub = self._manager.add_listener(self.async_write_ha_state)

    async def async_will_remove_from_hass(self) -> None:
        """Unsubscribe from manager state updates."""
        if self._unsub is not None:
            self._unsub()
            self._unsub = None

    @property
    def native_value(self) -> str:
        """Return current episode title, finished state, ready state, or no_artist."""
        if not self._manager.has_artist:
            return "no_artist"
        if self._manager.total_episodes == 0:
            return "no_albums"
        if self._manager.state.end_reached:
            return "finished"
        current = self._manager.current_album
        if current is not None:
            return f"#{current.index}: {current.name}"
        return "ready"

    @property
    def entity_picture(self) -> str | None:
        """Return cover image of the current (or next) album."""
        album = self._manager.current_album or self._manager.next_album
        return album.image if album else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose progress, current/next details, and numbered episode list."""
        current = self._manager.current_album
        nxt = self._manager.next_album
        return {
            "artist_name": self._manager.artist_name,
            "speaker_entity_id": self._manager.speaker_entity_id,
            "current_episode": current.index if current else None,
            "current_title": current.name if current else None,
            "current_uri": current.uri if current else None,
            "next_episode": nxt.index if nxt else None,
            "next_title": nxt.name if nxt else None,
            "next_uri": nxt.uri if nxt else None,
            "total_episodes": self._manager.total_episodes,
            "end_reached": self._manager.state.end_reached,
            "use_start_volume": self._manager.use_start_volume,
            "start_volume": (
                self._manager.start_volume if self._manager.use_start_volume else None
            ),
            "last_sync": self._manager.state.last_sync,
            "episodes": [
                {"number": a.index, "title": a.name} for a in self._manager.state.albums
            ],
        }


class TotalAlbumsSensor(SensorEntity):
    """Displays the total number of synced audiobook albums."""

    _attr_has_entity_name = True
    _attr_translation_key = "total_albums"
    _attr_icon = "mdi:album"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, manager: AudiobookManager) -> None:
        self._manager = manager
        self._unsub: Callable[[], None] | None = None
        self._attr_unique_id = f"{manager.entry_id}_total_albums"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, manager.entry_id)},
            name=manager.device_name,
            manufacturer="One Button Audiobook",
            model="Music Assistant Audiobook Player",
        )

    async def async_added_to_hass(self) -> None:
        """Subscribe to manager state updates."""
        self._unsub = self._manager.add_listener(self.async_write_ha_state)

    async def async_will_remove_from_hass(self) -> None:
        """Unsubscribe from manager state updates."""
        if self._unsub is not None:
            self._unsub()
            self._unsub = None

    @property
    def native_value(self) -> int:
        """Return total number of synced albums."""
        return self._manager.total_episodes

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose last sync timestamp."""
        return {
            "last_sync": self._manager.state.last_sync,
        }
