"""Unit tests for natural sorting and deduplication of audiobook albums."""

from __future__ import annotations

import importlib.util
from pathlib import Path

_SORTING_PATH = (
    Path(__file__).resolve().parents[1]
    / "custom_components"
    / "one_button_audiobook"
    / "sorting.py"
)
_SPEC = importlib.util.spec_from_file_location("oba_sorting", _SORTING_PATH)
assert _SPEC and _SPEC.loader
sorting = importlib.util.module_from_spec(_SPEC)
import sys

sys.modules["oba_sorting"] = sorting
_SPEC.loader.exec_module(sorting)


def test_natural_episode_sorting_sherlock_style() -> None:
    raw = [
        {"name": "Folge 131.2: Der Fluch der Mandragora, 2.Teil", "uri": "library://album/32"},
        {"name": "Folge 14: Der Club des Höllenfeuers", "uri": "apple_music://album/1508619981"},
        {"name": "Folge 1: Die Moriarty-Lüge", "uri": "apple_music://album/1451507025"},
        {"name": "Folge 131.1: Der Fluch der Mandragora, 1.Teil", "uri": "apple_music://album/999"},
        {"name": "Folge 2: Die Zeitmaschine", "uri": "apple_music://album/1451507483"},
        {"name": "Folge 10: Das Zeichen der Vier", "uri": "apple_music://album/10"},
    ]

    result = sorting.deduplicate_and_sort_albums(raw)

    assert [a.index for a in result] == [1, 2, 3, 4, 5, 6]
    assert [a.name for a in result] == [
        "Folge 1: Die Moriarty-Lüge",
        "Folge 2: Die Zeitmaschine",
        "Folge 10: Das Zeichen der Vier",
        "Folge 14: Der Club des Höllenfeuers",
        "Folge 131.1: Der Fluch der Mandragora, 1.Teil",
        "Folge 131.2: Der Fluch der Mandragora, 2.Teil",
    ]


def test_deduplication_prefers_library_uri_and_merges_metadata() -> None:
    raw = [
        {
            "name": "Folge 1: Die Moriarty-Lüge",
            "uri": "apple_music://album/1451507025",
            "image": "https://example.com/cover.jpg",
            "year": 2019,
        },
        {
            "name": "Folge 1: Die Moriarty-Lüge",
            "uri": "library://album/1",
            "image": None,
            "year": None,
        },
    ]

    result = sorting.deduplicate_and_sort_albums(raw)

    assert len(result) == 1
    assert result[0].uri == "library://album/1"
    assert result[0].image == "https://example.com/cover.jpg"
    assert result[0].year == 2019


def test_unnumbered_albums_fall_back_to_year_then_name() -> None:
    raw = [
        {"name": "Sonderfolge B", "uri": "apple_music://album/2", "year": 2021},
        {"name": "Sonderfolge A", "uri": "apple_music://album/1", "year": 2020},
        {"name": "Folge 1: Start", "uri": "apple_music://album/3", "year": 2022},
    ]

    result = sorting.deduplicate_and_sort_albums(raw)

    assert [a.name for a in result] == [
        "Folge 1: Start",
        "Sonderfolge A",
        "Sonderfolge B",
    ]


def test_tiered_sorting_separates_main_specials_and_collections() -> None:
    raw = [
        {"name": "Ultimative Sammlung Volume 10", "uri": "apple_music://album/c10"},
        {"name": "Ultimative Sammlung Volume 1", "uri": "apple_music://album/c1"},
        {"name": "X-Mas Special 10: Der verschneite Brief", "uri": "apple_music://album/x10"},
        {"name": "X-Mas Special Folge 2: Tödliche Weihnachten", "uri": "apple_music://album/x2"},
        {"name": "X-Mas Special 1: Der diebische Weihnachtsmann", "uri": "apple_music://album/x1"},
        {"name": "Sonderedition: Der Blutsauger von London, Teil 2: Ende", "uri": "apple_music://album/s2"},
        {"name": "Sonderedition: Der Blutsauger von London, Teil 1: Start", "uri": "apple_music://album/s1"},
        {"name": "Folge 2: Die Zeitmaschine", "uri": "apple_music://album/f2"},
        {"name": "Folge 1: Die Moriarty-Lüge", "uri": "apple_music://album/f1"},
        {"name": "Immer Ostern für Sherlock Holmes", "uri": "apple_music://album/st1", "year": 2022},
    ]

    result = sorting.deduplicate_and_sort_albums(raw)

    assert [a.name for a in result] == [
        "Folge 1: Die Moriarty-Lüge",
        "Folge 2: Die Zeitmaschine",
        "Sonderedition: Der Blutsauger von London, Teil 1: Start",
        "Sonderedition: Der Blutsauger von London, Teil 2: Ende",
        "X-Mas Special 1: Der diebische Weihnachtsmann",
        "X-Mas Special Folge 2: Tödliche Weihnachten",
        "X-Mas Special 10: Der verschneite Brief",
        "Immer Ostern für Sherlock Holmes",
        "Ultimative Sammlung Volume 1",
        "Ultimative Sammlung Volume 10",
    ]
