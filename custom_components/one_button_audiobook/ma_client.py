"""Music Assistant adapter for searching artists, fetching all albums, and playback."""

from __future__ import annotations

from dataclasses import dataclass
import logging
from typing import Any

_LOGGER = logging.getLogger(__name__)


@dataclass(slots=True)
class ArtistCandidate:
    """An artist returned from Music Assistant search."""

    name: str
    uri: str
    item_id: str
    provider: str
    image: str | None = None


def parse_ma_uri(uri: str) -> tuple[str, str]:
    """Parse a Music Assistant URI like 'apple_music://artist/123' into (provider, item_id)."""
    if "://" not in uri:
        return ("library", uri)
    provider, rest = uri.split("://", 1)
    parts = rest.split("/", 1)
    item_id = parts[1] if len(parts) == 2 else parts[0]
    return (provider, item_id)


def _get_mass_client(hass: Any, ma_config_entry_id: str) -> Any | None:
    """Return the underlying MusicAssistantClient from the loaded HA music_assistant entry."""
    entry = hass.config_entries.async_get_entry(ma_config_entry_id)
    if entry is None:
        return None
    runtime_data = getattr(entry, "runtime_data", None)
    if runtime_data is not None and hasattr(runtime_data, "mass"):
        return runtime_data.mass
    return None


def _extract_image(item: Any) -> str | None:
    """Extract an image URL from a Music Assistant model or raw dict."""
    if isinstance(item, dict):
        image = item.get("image")
        if isinstance(image, str) and image:
            return image
        if isinstance(image, dict) and image.get("path"):
            return str(image["path"])
        metadata = item.get("metadata")
        if isinstance(metadata, dict):
            images = metadata.get("images") or []
            for img in images:
                if isinstance(img, dict) and img.get("type") == "thumb" and img.get("path"):
                    return str(img["path"])
            for img in images:
                if isinstance(img, dict) and img.get("path"):
                    return str(img["path"])
        return None

    image = getattr(item, "image", None)
    if isinstance(image, str) and image:
        return image
    if image is not None and getattr(image, "path", None):
        return str(image.path)

    metadata = getattr(item, "metadata", None)
    images = getattr(metadata, "images", None) or []
    for img in images:
        if getattr(img, "type", None) == "thumb" and getattr(img, "path", None):
            return str(img.path)
    for img in images:
        if getattr(img, "path", None):
            return str(img.path)
    return None


def _serialize_album_object(album: Any) -> dict[str, Any]:
    """Convert a Music Assistant Album model or dict into a normalized raw dict."""
    if isinstance(album, dict):
        uri = str(album.get("uri") or "")
        if not uri and album.get("provider") and album.get("item_id"):
            uri = f"{album['provider']}://album/{album['item_id']}"
        return {
            "name": album.get("name", ""),
            "uri": uri,
            "image": _extract_image(album),
            "year": album.get("year"),
        }
    uri = str(getattr(album, "uri", "") or "")
    if not uri:
        provider = getattr(album, "provider", None)
        item_id = getattr(album, "item_id", None)
        if provider and item_id:
            uri = f"{provider}://album/{item_id}"
    return {
        "name": getattr(album, "name", ""),
        "uri": uri,
        "image": _extract_image(album),
        "year": getattr(album, "year", None),
    }


async def async_search_artists(
    hass: Any,
    ma_config_entry_id: str,
    query: str,
    limit: int = 25,
) -> list[ArtistCandidate]:
    """Search for artists via Music Assistant."""
    results: list[ArtistCandidate] = []
    seen_uris: set[str] = set()

    mass = _get_mass_client(hass, ma_config_entry_id)
    if mass is not None:
        try:
            search_res = await mass.music.search(search_query=query, limit=limit)
            for artist in getattr(search_res, "artists", []) or []:
                uri = str(getattr(artist, "uri", "") or "")
                name = str(getattr(artist, "name", "") or "")
                if not uri or not name or uri in seen_uris:
                    continue
                seen_uris.add(uri)
                provider = str(getattr(artist, "provider", "") or "")
                item_id = str(getattr(artist, "item_id", "") or "")
                if not provider or not item_id:
                    provider, item_id = parse_ma_uri(uri)
                results.append(
                    ArtistCandidate(
                        name=name,
                        uri=uri,
                        item_id=item_id,
                        provider=provider,
                        image=_extract_image(artist),
                    )
                )
            if results:
                return results
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug(
                "Direct Music Assistant client artist search failed, falling back to HA service: %s",
                err,
            )

    response = await hass.services.async_call(
        "music_assistant",
        "search",
        {
            "config_entry_id": ma_config_entry_id,
            "name": query,
            "media_type": ["artist"],
            "limit": limit,
        },
        blocking=True,
        return_response=True,
    )
    for artist in (response or {}).get("artists", []):
        uri = str(artist.get("uri") or "")
        name = str(artist.get("name") or "")
        if not uri or not name or uri in seen_uris:
            continue
        seen_uris.add(uri)
        provider, item_id = parse_ma_uri(uri)
        results.append(
            ArtistCandidate(
                name=name,
                uri=uri,
                item_id=item_id,
                provider=provider,
                image=artist.get("image"),
            )
        )
    return results


async def async_fetch_artist_albums(
    hass: Any,
    ma_config_entry_id: str,
    artist_name: str,
    artist_item_id: str,
    artist_provider: str,
) -> list[dict[str, Any]]:
    """Fetch all albums for an artist (direct MA client without 100-item cap, with HA service fallback)."""
    mass = _get_mass_client(hass, ma_config_entry_id)
    if mass is not None:
        music = getattr(mass, "music", None)
        get_artist_albums = getattr(music, "get_artist_albums", None)
        if callable(get_artist_albums):
            try:
                albums = await get_artist_albums(
                    item_id=artist_item_id,
                    provider_instance_id_or_domain=artist_provider,
                    in_library_only=False,
                )
                if albums:
                    return [_serialize_album_object(album) for album in albums]
            except Exception as err:  # noqa: BLE001
                _LOGGER.warning(
                    "Direct Music Assistant music.get_artist_albums(%s, %s) failed (%s); trying send_command",
                    artist_item_id,
                    artist_provider,
                    err,
                )

        send_command = getattr(mass, "send_command", None)
        if callable(send_command):
            try:
                albums = await send_command(
                    "music/artists/artist_albums",
                    item_id=artist_item_id,
                    provider_instance_id_or_domain=artist_provider,
                    in_library_only=False,
                )
                if albums:
                    return [_serialize_album_object(album) for album in albums]
            except Exception as err:  # noqa: BLE001
                _LOGGER.warning(
                    "Direct Music Assistant send_command(music/artists/artist_albums, %s, %s) failed (%s); "
                    "falling back to music_assistant.search",
                    artist_item_id,
                    artist_provider,
                    err,
                )

    response = await hass.services.async_call(
        "music_assistant",
        "search",
        {
            "config_entry_id": ma_config_entry_id,
            "name": artist_name,
            "media_type": ["album"],
            "limit": 100,
        },
        blocking=True,
        return_response=True,
    )
    raw_albums = (response or {}).get("albums", [])
    if len(raw_albums) >= 100:
        _LOGGER.warning(
            "music_assistant.search returned %d albums (service limit reached) for '%s'; "
            "some albums may be missing until direct Music Assistant client access is available.",
            len(raw_albums),
            artist_name,
        )

    artist_lower = artist_name.casefold().strip()
    filtered: list[dict[str, Any]] = []
    for album in raw_albums:
        album_artists = album.get("artists") or []
        if not album_artists or any(
            str(a.get("name", "")).casefold().strip() == artist_lower
            for a in album_artists
        ):
            filtered.append(_serialize_album_object(album))
    return filtered


async def async_play_album(
    hass: Any,
    speaker_entity_id: str,
    album_uri: str,
    *,
    use_start_volume: bool = False,
    start_volume: int | None = None,
) -> None:
    """Play a single audiobook album on the target speaker and stop automatically after it finishes."""
    if use_start_volume and start_volume is not None:
        clamped = max(0, min(100, int(start_volume)))
        await hass.services.async_call(
            "media_player",
            "volume_set",
            {
                "entity_id": speaker_entity_id,
                "volume_level": round(clamped / 100.0, 2),
            },
            blocking=True,
        )

    # Always replace the queue and disable radio_mode so playback stops automatically after the album.
    await hass.services.async_call(
        "music_assistant",
        "play_media",
        {
            "media_id": album_uri,
            "media_type": "album",
            "enqueue": "replace",
            "radio_mode": False,
        },
        target={"entity_id": speaker_entity_id},
        blocking=True,
    )


async def async_stop_playback(
    hass: Any,
    speaker_entity_id: str,
) -> None:
    """Stop playback on the target speaker."""
    await hass.services.async_call(
        "media_player",
        "media_stop",
        {},
        target={"entity_id": speaker_entity_id},
        blocking=True,
    )
