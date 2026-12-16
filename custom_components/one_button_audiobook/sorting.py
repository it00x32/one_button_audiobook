"""Natural episode sorting and deduplication for audiobook albums."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import re
from typing import Any

# Main-series episode keywords (intentionally excludes Teil/Part/Vol./Volume so
# multi-part specials and boxsets don't interleave with regular numbered episodes).
_MAIN_EPISODE_START_RE = re.compile(
    r"^\s*(?:folge|episode|kapitel|nr\.?|no\.?|band)\s*[:#-]?\s*(\d+(?:[.,]\d+)?)",
    re.IGNORECASE,
)
_MAIN_EPISODE_ANY_RE = re.compile(
    r"\b(?:folge|episode|kapitel|nr\.?|no\.?|band)\s*[:#-]?\s*(\d+(?:[.,]\d+)?)",
    re.IGNORECASE,
)
# Leading numbers like "001 - Title", "12: Title", "131.2 Title"
_LEADING_NUMBER_RE = re.compile(r"^\s*#?(\d+(?:[.,]\d+)?)(?:\s*[:.\-/–—]|\s+)")

# Sub-series / part / volume markers for grouping specials & collections
_SUB_NUMBER_RE = re.compile(
    r"\b(?:folge|episode|kapitel|nr\.?|no\.?|band|teil|part|vol\.?|volume)\s*[:#-]?\s*(\d+(?:[.,]\d+)?)",
    re.IGNORECASE,
)

# Compilations, boxsets, and collections (placed after main episodes & specials)
_COLLECTION_RE = re.compile(
    r"\b(?:sammlung|sammelband|sammelbox|box\s*-?\s*set|gesamtausgabe|komplettbox|"
    r"dreierbox|hörspielbox|best\s+of|collection|anthologie|anthology|paket|bundle)\b",
    re.IGNORECASE,
)
_VOLUME_ONLY_RE = re.compile(r"\b(?:vol\.?|volume)\s*[:#-]?\s*(\d+(?:[.,]\d+)?)", re.IGNORECASE)

# Specials & bonus editions (placed after regular main episodes, grouped by sub-series)
_SPECIAL_RE = re.compile(
    r"\b(?:sonderedition|sonderfolge|special|spezial|x-?mas|weihnachts|advents|"
    r"bonus|extra|jubiläums|jubilaums|live)\b",
    re.IGNORECASE,
)

# Matches any numeric tokens for natural string comparison
_NATURAL_TOKEN_RE = re.compile(r"(\d+)")
# Used for normalizing album names during deduplication and grouping
_NON_ALNUM_RE = re.compile(r"[^a-z0-9äöüß]+", re.IGNORECASE)


@dataclass(slots=True)
class AlbumEntry:
    """Represents a single numbered audiobook album."""

    index: int
    name: str
    uri: str
    image: str | None = None
    year: int | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize to JSON-compatible dict."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AlbumEntry:
        """Deserialize from dict."""
        return cls(
            index=int(data["index"]),
            name=str(data["name"]),
            uri=str(data["uri"]),
            image=data.get("image"),
            year=data.get("year"),
        )


def normalize_album_name(name: str) -> str:
    """Normalize an album title for deduplication."""
    return _NON_ALNUM_RE.sub(" ", name.casefold()).strip()


def _parse_dotted_number(raw: str) -> tuple[int, ...]:
    """Convert '131.2' or '014' into a comparable tuple of ints."""
    parts = raw.replace(",", ".").split(".")
    return tuple(int(part) for part in parts if part.isdigit())


def extract_episode_number(name: str) -> tuple[int, ...] | None:
    """Extract a main-series episode number tuple from an album title if present.

    Specials, multi-part editions (Teil/Part), and collections/volumes return None
    so they are sorted in their own dedicated tiers instead of interleaving with
    regular numbered episodes.
    """
    if _COLLECTION_RE.search(name):
        return None

    # Titles explicitly starting with "Folge N" / "Episode N" / "001 - ..." are always main episodes
    start_match = _MAIN_EPISODE_START_RE.match(name)
    if start_match:
        parsed = _parse_dotted_number(start_match.group(1))
        if parsed:
            return parsed

    leading = _LEADING_NUMBER_RE.match(name)
    if leading:
        parsed = _parse_dotted_number(leading.group(1))
        if parsed:
            return parsed

    # If the title is a special (e.g. "X-Mas Special Folge 2"), keep it in the Specials tier
    if _SPECIAL_RE.search(name):
        return None

    # Otherwise allow mid-title main-episode markers (e.g. "Die drei ??? - Folge 42: ...")
    any_match = _MAIN_EPISODE_ANY_RE.search(name)
    if any_match:
        parsed = _parse_dotted_number(any_match.group(1))
        if parsed:
            return parsed

    return None


def _extract_subseries_key(name: str) -> tuple[str, tuple[int, ...]]:
    """Split a special/collection title into (normalized prefix, numeric part/volume)."""
    match = _SUB_NUMBER_RE.search(name)
    if match:
        prefix = normalize_album_name(name[: match.start()])
        num = _parse_dotted_number(match.group(1))
        return (prefix, num)

    # Also handle specials like "X-Mas Special 07: ..." or "X-Mas Special 10: ..."
    num_match = re.search(r"\b(\d+(?:[.,]\d+)?)\b", name)
    if num_match:
        prefix = normalize_album_name(name[: num_match.start()])
        num = _parse_dotted_number(num_match.group(1))
        return (prefix, num)

    return (normalize_album_name(name), ())


def natural_sort_tokens(text: str) -> tuple[tuple[int, int | str], ...]:
    """Produce a natural sort key where digits compare numerically."""
    tokens: list[tuple[int, int | str]] = []
    for part in _NATURAL_TOKEN_RE.split(text.casefold()):
        if not part:
            continue
        if part.isdigit():
            tokens.append((0, int(part)))
        else:
            tokens.append((1, part))
    return tuple(tokens)


def album_sort_key(album: dict[str, Any]) -> tuple[Any, ...]:
    """Tiered sort key:

    Tier 0: Regular numbered main episodes (Folge 1, 2, ..., 131.1, 131.2, ...)
    Tier 1: Specials, Sondereditionen, and multi-part stories (grouped by sub-series, then Teil/Folge)
    Tier 2: Standalone unnumbered albums (sorted by year, then natural title)
    Tier 3: Collections, boxsets, and Volume compilations (grouped by collection, then volume)
    """
    name = str(album.get("name") or "").strip()
    year = album.get("year")
    year_key = int(year) if isinstance(year, int) else 9999

    # Tier 3: Collections / boxsets / Volume compilations go at the very end
    if _COLLECTION_RE.search(name) or (
        _VOLUME_ONLY_RE.search(name) and not _MAIN_EPISODE_ANY_RE.search(name)
    ):
        prefix, num = _extract_subseries_key(name)
        return (3, prefix, num, natural_sort_tokens(name), year_key)

    # Tier 0: Regular numbered main episodes come first in strict numerical order
    episode_num = extract_episode_number(name)
    if episode_num is not None:
        return (0, episode_num, natural_sort_tokens(name), year_key)

    # Tier 1: Specials, Sondereditionen, and multi-part stories (Teil/Part)
    if _SPECIAL_RE.search(name) or _SUB_NUMBER_RE.search(name):
        prefix, num = _extract_subseries_key(name)
        return (1, prefix, num, natural_sort_tokens(name), year_key)

    # Tier 2: Other standalone albums without episode numbers
    return (2, year_key, natural_sort_tokens(name))


def _uri_priority(uri: str) -> int:
    """Prefer unified library:// URIs over provider-specific URIs when deduplicating."""
    if uri.startswith("library://"):
        return 0
    return 1


def deduplicate_and_sort_albums(raw_albums: list[dict[str, Any]]) -> list[AlbumEntry]:
    """Deduplicate raw album dicts, sort naturally, and assign 1-based episode indices."""
    by_uri: dict[str, dict[str, Any]] = {}
    for album in raw_albums:
        uri = str(album.get("uri") or "").strip()
        name = str(album.get("name") or "").strip()
        if not uri or not name:
            continue
        if uri not in by_uri:
            by_uri[uri] = album

    by_norm_name: dict[str, dict[str, Any]] = {}
    for album in by_uri.values():
        norm = normalize_album_name(str(album["name"]))
        existing = by_norm_name.get(norm)
        if existing is None:
            by_norm_name[norm] = album
            continue

        # Prefer library:// URI; preserve image/year metadata if missing on preferred item
        existing_uri = str(existing["uri"])
        new_uri = str(album["uri"])
        if _uri_priority(new_uri) < _uri_priority(existing_uri):
            merged = dict(album)
            if not merged.get("image") and existing.get("image"):
                merged["image"] = existing["image"]
            if merged.get("year") is None and existing.get("year") is not None:
                merged["year"] = existing["year"]
            by_norm_name[norm] = merged
        else:
            if not existing.get("image") and album.get("image"):
                existing = dict(existing)
                existing["image"] = album["image"]
            if existing.get("year") is None and album.get("year") is not None:
                existing = dict(existing)
                existing["year"] = album["year"]
            by_norm_name[norm] = existing

    sorted_raw = sorted(by_norm_name.values(), key=album_sort_key)

    return [
        AlbumEntry(
            index=idx,
            name=str(item["name"]).strip(),
            uri=str(item["uri"]).strip(),
            image=item.get("image"),
            year=item.get("year") if isinstance(item.get("year"), int) else None,
        )
        for idx, item in enumerate(sorted_raw, start=1)
    ]
