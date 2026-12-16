"""Persistent state model and Home Assistant storage helper."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .const import STORAGE_KEY_PREFIX, STORAGE_VERSION
from .sorting import AlbumEntry


@dataclass
class AudiobookState:
    """Persistent state for one audiobook series."""

    albums: list[AlbumEntry] = field(default_factory=list)
    next_episode: int = 1
    current_episode: int | None = None
    end_reached: bool = False
    last_sync: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize state to JSON-compatible dict."""
        return {
            "albums": [album.to_dict() for album in self.albums],
            "next_episode": self.next_episode,
            "current_episode": self.current_episode,
            "end_reached": self.end_reached,
            "last_sync": self.last_sync,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> AudiobookState:
        """Deserialize state from stored dict."""
        if not data:
            return cls()
        albums = [AlbumEntry.from_dict(item) for item in data.get("albums", [])]
        raw_next = data.get("next_episode", 1)
        raw_current = data.get("current_episode")
        return cls(
            albums=albums,
            next_episode=int(raw_next) if raw_next is not None else 1,
            current_episode=int(raw_current) if raw_current is not None else None,
            end_reached=bool(data.get("end_reached", False)),
            last_sync=data.get("last_sync"),
        )


class AudiobookStore:
    """Wrapper around Home Assistant's Store helper."""

    def __init__(self, hass: Any, entry_id: str) -> None:
        from homeassistant.helpers.storage import Store

        self._store: Store[dict[str, Any]] = Store(
            hass,
            STORAGE_VERSION,
            f"{STORAGE_KEY_PREFIX}_{entry_id}",
        )

    async def async_load(self) -> AudiobookState:
        """Load persisted audiobook state."""
        data = await self._store.async_load()
        return AudiobookState.from_dict(data)

    async def async_save(self, state: AudiobookState) -> None:
        """Save audiobook state to disk."""
        await self._store.async_save(state.to_dict())

    async def async_remove(self) -> None:
        """Remove persisted data when config entry is deleted."""
        await self._store.async_remove()
