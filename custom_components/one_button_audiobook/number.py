"""Number entity to edit the next episode number for One Button Audiobook."""

from __future__ import annotations

from collections.abc import Callable

from homeassistant.components.number import NumberEntity, NumberMode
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
    """Set up the editable next-episode number entity."""
    async_add_entities([NextEpisodeNumber(entry.runtime_data)])


class NextEpisodeNumber(NumberEntity):
    """Editable number representing the next audiobook episode to play."""

    _attr_has_entity_name = True
    _attr_translation_key = "next_episode"
    _attr_icon = "mdi:format-list-numbered"
    _attr_mode = NumberMode.BOX
    _attr_native_min_value = 1.0
    _attr_native_step = 1.0

    def __init__(self, manager: AudiobookManager) -> None:
        self._manager = manager
        self._unsub: Callable[[], None] | None = None
        self._attr_unique_id = f"{manager.entry_id}_next_episode"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, manager.entry_id)},
            name=manager.artist_name,
            manufacturer="One Button Audiobook",
            model="Music Assistant Audiobook Series",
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
    def native_max_value(self) -> float:
        """Maximum selectable episode equals total synced albums."""
        return float(max(1, self._manager.total_episodes))

    @property
    def native_value(self) -> float:
        """Return the next episode index (1-based)."""
        return float(self._manager.state.next_episode)

    async def async_set_native_value(self, value: float) -> None:
        """Update the next episode index."""
        await self._manager.async_set_next_episode(int(round(value)))
