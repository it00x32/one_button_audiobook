"""Unit tests for the Music Assistant client adapter."""

from __future__ import annotations

import asyncio
import importlib.util
from pathlib import Path
import sys
import types
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

_PKG_DIR = (
    Path(__file__).resolve().parents[1] / "custom_components" / "one_button_audiobook"
)


def _load_ma_client() -> Any:
    pkg_name = "one_button_audiobook_testpkg"
    if pkg_name not in sys.modules:
        pkg = types.ModuleType(pkg_name)
        pkg.__path__ = [str(_PKG_DIR)]
        sys.modules[pkg_name] = pkg

    full_name = f"{pkg_name}.ma_client"
    if full_name in sys.modules:
        return sys.modules[full_name]
    spec = importlib.util.spec_from_file_location(full_name, _PKG_DIR / "ma_client.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[full_name] = mod
    spec.loader.exec_module(mod)
    return mod


ma_client = _load_ma_client()


def _make_hass(
    mass: object | None, search_response: dict[str, Any] | None = None
) -> SimpleNamespace:
    entry = (
        SimpleNamespace(runtime_data=SimpleNamespace(mass=mass))
        if mass is not None
        else None
    )
    return SimpleNamespace(
        config=SimpleNamespace(country="DE"),
        config_entries=SimpleNamespace(async_get_entry=lambda _entry_id: entry),
        services=SimpleNamespace(
            async_call=AsyncMock(return_value=search_response or {})
        ),
    )


def test_fetch_artist_albums_via_get_artist_albums_non_apple() -> None:
    """Uses mass.music.get_artist_albums and does not call iTunes for non-Apple providers."""

    async def _run() -> None:
        album_obj = SimpleNamespace(
            name="Folge 1: Die Moriarty-Lüge",
            uri="spotify://album/1",
            image=SimpleNamespace(path="https://example.com/1.jpg"),
            year=2013,
        )
        get_artist_albums = AsyncMock(return_value=[album_obj])
        mass = SimpleNamespace(
            music=SimpleNamespace(get_artist_albums=get_artist_albums)
        )
        hass = _make_hass(mass)

        with patch.object(ma_client, "_async_http_get_json", AsyncMock()) as http_mock:
            albums = await ma_client.async_fetch_artist_albums(
                hass, "ma_entry", "Sherlock Holmes Chronicles", "abc", "spotify"
            )

        assert albums == [
            {
                "name": "Folge 1: Die Moriarty-Lüge",
                "uri": "spotify://album/1",
                "image": "https://example.com/1.jpg",
                "year": 2013,
            }
        ]
        get_artist_albums.assert_awaited_once_with(
            item_id="abc",
            provider_instance_id_or_domain="spotify",
            in_library_only=False,
        )
        http_mock.assert_not_awaited()
        hass.services.async_call.assert_not_awaited()

    asyncio.run(_run())


def test_fetch_artist_albums_via_send_command_fallback() -> None:
    """Falls back to mass.send_command('music/artists/artist_albums') and extracts metadata.images."""

    async def _run() -> None:
        raw_albums = [
            {
                "name": "Folge 2: Die Zeitmaschine",
                "provider": "spotify",
                "item_id": "222",
                "year": 2013,
                "metadata": {
                    "images": [
                        {"type": "fanart", "path": "https://example.com/fanart.jpg"},
                        {"type": "thumb", "path": "https://example.com/thumb.jpg"},
                    ]
                },
            }
        ]
        send_command = AsyncMock(return_value=raw_albums)
        mass = SimpleNamespace(music=SimpleNamespace(), send_command=send_command)
        hass = _make_hass(mass)

        albums = await ma_client.async_fetch_artist_albums(
            hass, "ma_entry", "Sherlock Holmes Chronicles", "abc", "spotify"
        )

        assert albums == [
            {
                "name": "Folge 2: Die Zeitmaschine",
                "uri": "spotify://album/222",
                "image": "https://example.com/thumb.jpg",
                "year": 2013,
            }
        ]
        send_command.assert_awaited_once_with(
            "music/artists/artist_albums",
            item_id="abc",
            provider_instance_id_or_domain="spotify",
            in_library_only=False,
        )

    asyncio.run(_run())


def test_fetch_library_artist_supplements_with_itunes_catalog() -> None:
    """Library artist linked to Apple Music gets full catalog via iTunes Lookup."""

    async def _run() -> None:
        lib_album = SimpleNamespace(
            name="Folge 131.2: Der Fluch der Mandragora, 2.Teil",
            uri="library://album/32",
            image=None,
            year=2025,
        )
        lib_artist = SimpleNamespace(
            provider_mappings=[
                SimpleNamespace(provider_domain="apple_music", provider_instance="apple_music--1", item_id="970177710")
            ]
        )
        get_artist_albums = AsyncMock(side_effect=[[lib_album], []])
        get_artist = AsyncMock(return_value=lib_artist)
        search = AsyncMock(return_value=SimpleNamespace(artists=[]))
        mass = SimpleNamespace(
            music=SimpleNamespace(
                get_artist_albums=get_artist_albums,
                get_artist=get_artist,
                search=search,
            )
        )
        hass = _make_hass(mass)

        itunes_lookup = {
            "results": [
                {"wrapperType": "artist", "artistId": 970177710, "artistName": "Sherlock Holmes Chronicles"},
                {
                    "wrapperType": "collection",
                    "collectionId": 1451507025,
                    "collectionName": "Folge 1: Die Moriarty-Lüge",
                    "artworkUrl100": "https://img/100x100bb.jpg",
                    "releaseDate": "2013-01-01T00:00:00Z",
                },
                {
                    "wrapperType": "collection",
                    "collectionId": 1451507026,
                    "collectionName": "Folge 2: Die Zeitmaschine",
                    "artworkUrl100": "https://img/100x100bb.jpg",
                    "releaseDate": "2013-02-01T00:00:00Z",
                },
            ]
        }

        with patch.object(ma_client, "_async_http_get_json", AsyncMock(return_value=itunes_lookup)) as http_mock:
            albums = await ma_client.async_fetch_artist_albums(
                hass, "ma_entry", "Sherlock Holmes Chronicles", "52", "library"
            )

        assert len(albums) == 3
        uris = {a["uri"] for a in albums}
        assert "library://album/32" in uris
        assert "apple_music://album/1451507025" in uris
        assert "apple_music://album/1451507026" in uris
        assert any(a["image"] == "https://img/600x600bb.jpg" for a in albums)
        http_mock.assert_awaited_once()

    asyncio.run(_run())


def test_itunes_lookup_fetches_sort_recent_when_hitting_200_cap() -> None:
    """When iTunes Lookup returns 200 albums, also fetches sort=recent and merges."""

    async def _run() -> None:
        batch1 = [
            {
                "wrapperType": "collection",
                "collectionId": i,
                "collectionName": f"Folge {i}",
                "releaseDate": "2010-01-01T00:00:00Z",
            }
            for i in range(1, 201)
        ]
        batch2 = [
            {
                "wrapperType": "collection",
                "collectionId": i,
                "collectionName": f"Folge {i}",
                "releaseDate": "2024-01-01T00:00:00Z",
            }
            for i in range(150, 251)
        ]
        http_mock = AsyncMock(
            side_effect=[{"results": batch1}, {"results": batch2}]
        )
        hass = _make_hass(None)

        with patch.object(ma_client, "_async_http_get_json", http_mock):
            albums = await ma_client._async_fetch_itunes_artist_albums(
                hass, "Die drei ???", "201306317", "apple_music"
            )

        assert len(albums) == 250
        assert http_mock.await_count == 2
        assert "sort=recent" in http_mock.call_args_list[1].args[1]

    asyncio.run(_run())


def test_fetch_artist_albums_falls_back_to_ha_search_service() -> None:
    """Falls back to music_assistant.search when direct client methods fail."""

    async def _run() -> None:
        send_command = AsyncMock(side_effect=RuntimeError("boom"))
        mass = SimpleNamespace(music=SimpleNamespace(), send_command=send_command)
        hass = _make_hass(
            mass,
            search_response={
                "albums": [
                    {
                        "name": "Folge 1: Test",
                        "uri": "spotify://album/1",
                        "image": "https://example.com/1.jpg",
                        "artists": [{"name": "Sherlock Holmes Chronicles"}],
                    },
                    {
                        "name": "Unrelated Album",
                        "uri": "spotify://album/99",
                        "artists": [{"name": "Other Artist"}],
                    },
                ]
            },
        )

        albums = await ma_client.async_fetch_artist_albums(
            hass, "ma_entry", "Sherlock Holmes Chronicles", "abc", "spotify"
        )

        assert len(albums) == 1
        assert albums[0]["name"] == "Folge 1: Test"
        hass.services.async_call.assert_awaited_once()

    asyncio.run(_run())


def test_format_announcement_message_and_fallback() -> None:
    """Formats valid placeholders and safely falls back on invalid ones."""
    msg = ma_client.format_announcement_message(
        "Jetzt läuft {artist}: {title} ({episode}/{total})",
        artist_name="Sherlock Holmes Chronicles",
        album_title="Folge 1: Die Moriarty-Lüge",
        episode_number=1,
        total_episodes=165,
    )
    assert msg == "Jetzt läuft Sherlock Holmes Chronicles: Folge 1: Die Moriarty-Lüge (1/165)"

    fallback = ma_client.format_announcement_message(
        "Broken {unknown_key}",
        artist_name="Sherlock Holmes Chronicles",
        album_title="Folge 1: Die Moriarty-Lüge",
        episode_number=1,
        total_episodes=165,
    )
    assert fallback == "Sherlock Holmes Chronicles: Folge 1: Die Moriarty-Lüge"


def test_async_announce_album_calls_play_announcement_and_handles_errors() -> None:
    """Calls music_assistant.play_announcement with expected payload and swallows errors."""

    async def _run() -> None:
        hass = _make_hass(None)
        with patch.object(ma_client, "_async_wait_for_announcement", AsyncMock()) as wait_mock:
            await ma_client.async_announce_album(
                hass,
                "ma_entry",
                "media_player.bedroom",
                "Sherlock: Folge 1",
                "tts.piper",
                use_pre_announce=False,
                announce_volume=25,
            )

        hass.services.async_call.assert_awaited_once_with(
            "music_assistant",
            "play_announcement",
            {
                "message": "Sherlock: Folge 1",
                "tts_entity_id": "tts.piper",
                "use_pre_announce": False,
                "announce_volume": 25,
            },
            target={"entity_id": "media_player.bedroom"},
            blocking=True,
        )
        wait_mock.assert_awaited_once()

        # Volume 0 is omitted; errors do not raise
        hass_err = _make_hass(None)
        hass_err.services.async_call = AsyncMock(side_effect=RuntimeError("tts offline"))
        await ma_client.async_announce_album(
            hass_err,
            "ma_entry",
            "media_player.bedroom",
            "Sherlock: Folge 1",
            "tts.piper",
            announce_volume=0,
        )

    asyncio.run(_run())
