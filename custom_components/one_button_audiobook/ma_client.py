"""Music Assistant adapter for searching artists, fetching all albums, and playback."""

from __future__ import annotations

from dataclasses import dataclass
import json
import logging
from typing import Any
from urllib.parse import urlencode

_LOGGER = logging.getLogger(__name__)
_ITUNES_TIMEOUT = 15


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


async def _async_fetch_mass_artist_albums(
    mass: Any,
    artist_item_id: str,
    artist_provider: str,
) -> list[dict[str, Any]]:
    """Fetch albums for a single (item_id, provider) pair from the direct MA client."""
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
                "Direct Music Assistant send_command(music/artists/artist_albums, %s, %s) failed (%s)",
                artist_item_id,
                artist_provider,
                err,
            )

    return []


async def _async_get_artist_provider_mappings(
    mass: Any,
    artist_item_id: str,
    artist_provider: str,
) -> list[tuple[str, str]]:
    """Return list of (provider_domain_or_instance, item_id) mappings for an artist."""
    artist_obj: Any = None
    music = getattr(mass, "music", None)
    get_artist = getattr(music, "get_artist", None)
    if callable(get_artist):
        try:
            artist_obj = await get_artist(
                item_id=artist_item_id,
                provider_instance_id_or_domain=artist_provider,
            )
        except Exception:  # noqa: BLE001
            artist_obj = None

    if artist_obj is None:
        send_command = getattr(mass, "send_command", None)
        if callable(send_command):
            try:
                artist_obj = await send_command(
                    "music/artists/get_artist",
                    item_id=artist_item_id,
                    provider_instance_id_or_domain=artist_provider,
                )
            except Exception:  # noqa: BLE001
                artist_obj = None

    if artist_obj is None:
        return []

    raw_mappings = (
        artist_obj.get("provider_mappings")
        if isinstance(artist_obj, dict)
        else getattr(artist_obj, "provider_mappings", None)
    ) or []

    mappings: list[tuple[str, str]] = []
    for mapping in raw_mappings:
        if isinstance(mapping, dict):
            prov = str(
                mapping.get("provider_instance")
                or mapping.get("provider_domain")
                or ""
            )
            item_id = str(mapping.get("item_id") or "")
        else:
            prov = str(
                getattr(mapping, "provider_instance", None)
                or getattr(mapping, "provider_domain", None)
                or ""
            )
            item_id = str(getattr(mapping, "item_id", None) or "")
        if prov and item_id:
            mappings.append((prov, item_id))
    return mappings


def _has_apple_music_provider(mass: Any) -> str | None:
    """Return the Apple Music provider domain/instance if configured in Music Assistant."""
    providers = getattr(mass, "providers", None)
    if providers is None:
        return None
    items = providers.values() if isinstance(providers, dict) else providers
    for prov in items:
        domain = str(
            prov.get("domain", "")
            if isinstance(prov, dict)
            else getattr(prov, "domain", "") or ""
        )
        if domain == "apple_music":
            return "apple_music"
    return None


async def _async_http_get_json(hass: Any, url: str) -> dict[str, Any]:
    """Fetch JSON from an HTTP endpoint using Home Assistant's aiohttp session."""
    from homeassistant.helpers.aiohttp_client import async_get_clientsession

    session = async_get_clientsession(hass)
    async with session.get(url, timeout=_ITUNES_TIMEOUT) as resp:
        resp.raise_for_status()
        text = await resp.text()
        return json.loads(text)


async def _async_fetch_itunes_artist_albums(
    hass: Any,
    artist_name: str,
    apple_artist_id: str | None,
    apple_provider: str = "apple_music",
) -> list[dict[str, Any]]:
    """Fetch full Apple Music catalog discography via public iTunes Lookup API.

    Music Assistant's Apple Music provider caps get_artist_albums at ARTIST_ALBUMS_LIMIT (100).
    Querying iTunes Lookup (default + sort=recent when >=200) retrieves up to 350+ albums
    with exact Apple Music catalog collectionIds playable via apple_music://album/<id>.
    """
    country = (
        str(getattr(getattr(hass, "config", None), "country", None) or "de")
        .strip()
        .lower()
        or "de"
    )
    resolved_id = apple_artist_id if (apple_artist_id and apple_artist_id.isdigit()) else None

    try:
        if resolved_id is None:
            qs = urlencode(
                {
                    "term": artist_name,
                    "entity": "musicArtist",
                    "country": country,
                    "limit": 10,
                }
            )
            search_data = await _async_http_get_json(
                hass, f"https://itunes.apple.com/search?{qs}"
            )
            target_lower = artist_name.casefold().strip()
            for item in search_data.get("results", []):
                if str(item.get("artistName", "")).casefold().strip() == target_lower:
                    aid = item.get("artistId")
                    if aid is not None:
                        resolved_id = str(aid)
                        break

        if not resolved_id:
            return []

        base_params = {
            "id": resolved_id,
            "entity": "album",
            "country": country,
            "limit": 200,
        }
        first_data = await _async_http_get_json(
            hass, f"https://itunes.apple.com/lookup?{urlencode(base_params)}"
        )
        raw_collections = [
            item
            for item in first_data.get("results", [])
            if item.get("wrapperType") == "collection"
        ]

        # If the 200-item cap was hit (e.g. Die drei ???), also fetch sorted by recent
        if len(raw_collections) >= 200:
            recent_params = {**base_params, "sort": "recent"}
            recent_data = await _async_http_get_json(
                hass, f"https://itunes.apple.com/lookup?{urlencode(recent_params)}"
            )
            raw_collections.extend(
                item
                for item in recent_data.get("results", [])
                if item.get("wrapperType") == "collection"
            )
    except Exception as err:  # noqa: BLE001
        _LOGGER.debug(
            "iTunes catalog supplement for '%s' (id=%s) failed: %s",
            artist_name,
            resolved_id,
            err,
        )
        return []

    albums: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for item in raw_collections:
        cid = item.get("collectionId")
        name = str(item.get("collectionName") or "").strip()
        if cid is None or not name:
            continue
        cid_str = str(cid)
        if cid_str in seen_ids:
            continue
        seen_ids.add(cid_str)

        artwork = str(item.get("artworkUrl100") or "")
        if artwork:
            artwork = artwork.replace("100x100bb", "600x600bb")
        release_date = str(item.get("releaseDate") or "")
        year: int | None = None
        if len(release_date) >= 4 and release_date[:4].isdigit():
            year = int(release_date[:4])

        albums.append(
            {
                "name": name,
                "uri": f"{apple_provider}://album/{cid_str}",
                "image": artwork or None,
                "year": year,
            }
        )

    return albums


async def async_fetch_artist_albums(
    hass: Any,
    ma_config_entry_id: str,
    artist_name: str,
    artist_item_id: str,
    artist_provider: str,
) -> list[dict[str, Any]]:
    """Fetch all albums for an artist across MA library, streaming providers, and Apple Music catalog."""
    combined: list[dict[str, Any]] = []
    apple_provider: str | None = (
        artist_provider if artist_provider.startswith("apple_music") else None
    )
    apple_artist_id: str | None = (
        artist_item_id if (apple_provider and artist_item_id.isdigit()) else None
    )

    mass = _get_mass_client(hass, ma_config_entry_id)
    if mass is not None:
        combined.extend(
            await _async_fetch_mass_artist_albums(mass, artist_item_id, artist_provider)
        )

        # If a library artist was selected, also query its linked streaming provider mappings
        # (and exact-name streaming matches) so we don't get stuck with only locally saved albums.
        if artist_provider == "library":
            queried: set[tuple[str, str]] = {(artist_provider, artist_item_id)}
            mappings = await _async_get_artist_provider_mappings(
                mass, artist_item_id, artist_provider
            )
            for prov, item_id in mappings:
                if prov.startswith("apple_music"):
                    apple_provider = apple_provider or "apple_music"
                    if item_id.isdigit():
                        apple_artist_id = apple_artist_id or item_id
                if prov != "library" and (prov, item_id) not in queried:
                    queried.add((prov, item_id))
                    combined.extend(
                        await _async_fetch_mass_artist_albums(mass, item_id, prov)
                    )

            # Also check artist search for exact-name provider matches not linked on the library entry
            try:
                candidates = await async_search_artists(
                    hass, ma_config_entry_id, artist_name, limit=15
                )
            except Exception:  # noqa: BLE001
                candidates = []

            target_lower = artist_name.casefold().strip()
            for cand in candidates:
                if cand.name.casefold().strip() != target_lower:
                    continue
                if cand.provider.startswith("apple_music"):
                    apple_provider = apple_provider or "apple_music"
                    if cand.item_id.isdigit():
                        apple_artist_id = apple_artist_id or cand.item_id
                if cand.provider != "library" and (cand.provider, cand.item_id) not in queried:
                    queried.add((cand.provider, cand.item_id))
                    combined.extend(
                        await _async_fetch_mass_artist_albums(
                            mass, cand.item_id, cand.provider
                        )
                    )

        # Detect Apple Music from returned album URIs or active MA providers (when library had few hits)
        if apple_provider is None:
            for album in combined:
                uri = str(album.get("uri") or "")
                if uri.startswith("apple_music://"):
                    apple_provider = "apple_music"
                    break
        if apple_provider is None and artist_provider == "library":
            apple_provider = _has_apple_music_provider(mass)

    # Supplement Apple Music artists via iTunes Lookup to bypass Music Assistant's 100-album cap
    if apple_provider is not None:
        itunes_albums = await _async_fetch_itunes_artist_albums(
            hass,
            artist_name=artist_name,
            apple_artist_id=apple_artist_id,
            apple_provider="apple_music",
        )
        if itunes_albums:
            combined.extend(itunes_albums)

    if combined:
        return combined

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
