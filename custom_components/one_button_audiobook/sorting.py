"""Natural episode sorting and deduplication for audiobook albums."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import re
from typing import Any

# Matches explicit episode markers like "Folge 131.2", "Episode 4", "Nr. 05", "#12", "Teil 2"
_EPISODE_KEYWORD_RE = re.compile(
    r"\b(?:folge|episode|kapitel|nr\.?|no\.?|band|teil|part|vol\.?|volume)\s*[:#-]?\s*(\d+(?:[.,]\d+)?)",
    re.IGNORECASE,
)
# Matches leading numbers like "001 - Title", "12: Title", "131.2 Title"
_LEADING_NUMBER_RE = re.compile(r"^\s*#?(\d+(?:[.,]\d+)?)(?:\s*[:.\-/–—]|\s+)")
# Matches any numeric tokens for natural string comparison
_NATURAL_TOKEN_RE = re.compile(r"(\d+)")
# Used for normalizing album names during deduplication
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
    """Extract an episode number tuple from an album title if present."""
    match = _EPISODE_KEYWORD_RE.search(name)
    if match:
        parsed = _parse_dotted_number(match.group(1))
        if parsed:
            return parsed

    leading = _LEADING_NUMBER_RE.match(name)
    if leading:
        parsed = _parse_dotted_number(leading.group(1))
        if parsed:
            return parsed

    return None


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
    """Sort key placing numbered episodes in natural order, then by year/name."""
    name = str(album.get("name") or "").strip()
    episode_num = extract_episode_number(name)
    year = album.get("year")
    year_key = int(year) if isinstance(year, int) else 9999

    if episode_num is not None:
        # Group 0: albums with explicit episode numbers
        return (0, episode_num, natural_sort_tokens(name), year_key)

    # Group 1: albums without explicit episode numbers (sort by year, then natural name)
    return (1, (), year_key, natural_sort_tokens(name))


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
