"""Unit tests for the Music Assistant client adapter."""

from __future__ import annotations

import asyncio
import importlib.util
from pathlib import Path
import sys
import types
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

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
        config_entries=SimpleNamespace(async_get_entry=lambda _entry_id: entry),
        services=SimpleNamespace(
            async_call=AsyncMock(return_value=search_response or {})
        ),
    )


def test_fetch_artist_albums_via_get_artist_albums() -> None:
    """Uses mass.music.get_artist_albums when available."""

    async def _run() -> None:
        album_obj = SimpleNamespace(
            name="Folge 1: Die Moriarty-Lüge",
            uri="apple_music://album/1",
            image=SimpleNamespace(path="https://example.com/1.jpg"),
            year=2013,
        )
        get_artist_albums = AsyncMock(return_value=[album_obj])
        mass = SimpleNamespace(
            music=SimpleNamespace(get_artist_albums=get_artist_albums)
        )
        hass = _make_hass(mass)

        albums = await ma_client.async_fetch_artist_albums(
            hass, "ma_entry", "Sherlock Holmes Chronicles", "52", "library"
        )

        assert albums == [
            {
                "name": "Folge 1: Die Moriarty-Lüge",
                "uri": "apple_music://album/1",
                "image": "https://example.com/1.jpg",
                "year": 2013,
            }
        ]
        get_artist_albums.assert_awaited_once_with(
            item_id="52",
            provider_instance_id_or_domain="library",
            in_library_only=False,
        )
        hass.services.async_call.assert_not_awaited()

    asyncio.run(_run())


def test_fetch_artist_albums_via_send_command_fallback() -> None:
    """Falls back to mass.send_command('music/artists/artist_albums') and extracts metadata.images."""

    async def _run() -> None:
        raw_albums = [
            {
                "name": "Folge 2: Die Zeitmaschine",
                "provider": "apple_music",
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
            hass, "ma_entry", "Sherlock Holmes Chronicles", "52", "library"
        )

        assert albums == [
            {
                "name": "Folge 2: Die Zeitmaschine",
                "uri": "apple_music://album/222",
                "image": "https://example.com/thumb.jpg",
                "year": 2013,
            }
        ]
        send_command.assert_awaited_once_with(
            "music/artists/artist_albums",
            item_id="52",
            provider_instance_id_or_domain="library",
            in_library_only=False,
        )
        hass.services.async_call.assert_not_awaited()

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
                        "uri": "apple_music://album/1",
                        "image": "https://example.com/1.jpg",
                        "artists": [{"name": "Sherlock Holmes Chronicles"}],
                    },
                    {
                        "name": "Unrelated Album",
                        "uri": "apple_music://album/99",
                        "artists": [{"name": "Other Artist"}],
                    },
                ]
            },
        )

        albums = await ma_client.async_fetch_artist_albums(
            hass, "ma_entry", "Sherlock Holmes Chronicles", "52", "library"
        )

        assert len(albums) == 1
        assert albums[0]["name"] == "Folge 1: Test"
        hass.services.async_call.assert_awaited_once()

    asyncio.run(_run())
