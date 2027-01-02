"""Deterministic write-once URL slugs for catalog benchmarks (#1537).

Each benchmark gets a readable ASCII slug derived from its normalized name and
frozen in ``data/catalog/benchmark_slugs.yml`` keyed by exact source record key.
Once persisted, a record's slug is never recomputed when its title changes or
when another record with an earlier date or arXiv id is ingested later.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import yaml

from .blog_lead import _GREEK
from .catalog import CatalogError, slugify
from .catalog_names import plain_name

DEFAULT_SLUGS_PATH = Path("data/catalog/benchmark_slugs.yml")
DEFAULT_LEGACY_SLUGS_PATH = Path("data/catalog/legacy_benchmark_slugs.yml")
MAX_SLUG_LENGTH = 60

_SAFE_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
_APOSTROPHES = re.compile(r"['’`´]")
_NON_ALNUM = re.compile(r"[^a-z0-9]+")
_ARXIV_URL_RE = re.compile(r"arxiv\.org/(?:abs|pdf)/(\d{4}\.\d{4,5})", re.IGNORECASE)

# Site routes and Windows reserved device names that a benchmark slug must not
# collide with when written under site/benchmarks/<slug>/ or site/data/benchmarks/<slug>.json.
RESERVED_SLUGS = frozenset(
    {
        "404",
        "about",
        "admin",
        "api",
        "assets",
        "benchmarks",
        "bfe",
        "blog",
        "cards",
        "cite",
        "cli",
        "data",
        "edit",
        "explore",
        "feed",
        "guides",
        "index",
        "leaderboard",
        "levels",
        "library",
        "logos",
        "media",
        "models",
        "new",
        "records",
        "robots",
        "rubric",
        "saturation",
        "search",
        "showcase",
        "sitemap",
        "talk",
        "talks",
        "trends",
        "aux",
        "con",
        "nul",
        "prn",
        *(f"com{i}" for i in range(1, 10)),
        *(f"lpt{i}" for i in range(1, 10)),
    }
)


def _build_transliterations() -> dict[str, str]:
    table: dict[str, str] = {}
    for latex_name, char in _GREEK.items():
        ascii_name = latex_name.lower()
        if ascii_name.startswith("var"):
            ascii_name = ascii_name[3:]
        table.setdefault(char, ascii_name)
    # Variant Greek glyphs and mathematical arrows that appear in benchmark titles.
    table.update(
        {
            "\u03d5": "phi",  # ϕ
            "\u03f5": "epsilon",  # ϵ
            "\u2192": " to ",  # →
            "\u2190": " from ",  # ←
            "\u2194": " ",  # ↔
            "\u00d7": "x",  # ×
            "\u00f7": " ",  # ÷
        }
    )
    return table


_TRANSLITERATIONS = _build_transliterations()


def _drop_subtitle(name: str) -> str:
    """Drop long descriptive paper subtitles while keeping short variant qualifiers.

    Paper-style names such as ``SWE-bench: Can Language Models Resolve Real-World
    GitHub Issues?`` carry five or more words after ``: `` and collapse cleanly to
    their leading benchmark name. Short qualifiers such as ``OpenAI-MRCR: 2 needle
    128k`` stay intact so distinct splits keep distinct base slugs.
    """
    text = " ".join(name.split())
    if ": " in text:
        head, tail = text.split(": ", 1)
        if len(head.strip()) >= 2 and len(tail.split()) >= 5:
            return head.strip()
    return text


def _cap_at_hyphen(slug: str, max_length: int) -> str:
    if len(slug) <= max_length:
        return slug
    prefix = slug[:max_length]
    if "-" in prefix:
        prefix = prefix.rsplit("-", 1)[0]
    return prefix.strip("-") or slug[:max_length].strip("-")


def benchmark_slug(name: str, *, max_length: int = MAX_SLUG_LENGTH) -> str:
    """Generate a deterministic SEO slug from a benchmark's display name."""
    text = _drop_subtitle(plain_name(name))
    text = "".join(_TRANSLITERATIONS.get(ch, ch) for ch in text)
    text = unicodedata.normalize("NFKD", text)
    # Keep meaningful operator suffixes (+, ++, #, V*) distinguishable from plain
    # punctuation before stripping non-alphanumeric characters.
    text = re.sub(r"(?<=[A-Za-z0-9])\+\+", "-plus-plus-", text)
    text = re.sub(r"(?<!\S)\+\+(?=\s|$)", "plus-plus", text)
    text = re.sub(r"(?<=[A-Za-z0-9])\+", "-plus-", text)
    text = re.sub(r"(?<=[A-Za-z0-9])#", "-sharp-", text)
    text = re.sub(r"\b([Vv])\*", r"\1-star", text)
    text = _APOSTROPHES.sub("", text)
    text = text.encode("ascii", "ignore").decode("ascii").lower()
    slug = _NON_ALNUM.sub("-", text).strip("-")
    if not slug:
        return ""
    slug = _cap_at_hyphen(slug, max_length)
    if slug in RESERVED_SLUGS:
        suffix = "-benchmark"
        slug = _cap_at_hyphen(slug, max_length - len(suffix)) + suffix
    return slug


def _arxiv_id(record: dict[str, Any]) -> str | None:
    for artifact in record.get("artifacts") or []:
        match = _ARXIV_URL_RE.search(str(artifact.get("url") or ""))
        if match:
            return match.group(1)
    source_url = str((record.get("provenance") or {}).get("source_url") or "")
    match = _ARXIV_URL_RE.search(source_url)
    return match.group(1) if match else None


def _has_paper(record: dict[str, Any]) -> bool:
    return any(artifact.get("kind") == "paper" for artifact in record.get("artifacts") or [])


def migration_sort_key(record: dict[str, Any]) -> tuple[int, str, str, str]:
    """One-time migration ordering: paper/arXiv first, else earliest date, then key."""
    paper_rank = 0 if _arxiv_id(record) else (1 if _has_paper(record) else 2)
    released = str(record.get("released") or "9999-99-99")
    crawled_at = str((record.get("provenance") or {}).get("crawled_at") or "9999-99-99")
    return (paper_rank, released, crawled_at, str(record["key"]))


def _with_suffix(base: str, number: int, *, max_length: int = MAX_SLUG_LENGTH) -> str:
    suffix = f"-{number}"
    stem = _cap_at_hyphen(base, max_length - len(suffix))
    return f"{stem}{suffix}"


def load_benchmark_slugs(
    path: Path = DEFAULT_SLUGS_PATH, *, allow_missing: bool = False
) -> dict[str, str]:
    """Load and validate the frozen key -> slug registry.

    Retired keys stay in the file so their slugs remain reserved and cannot be
    silently reassigned to a later homonym; callers therefore do not reject keys
    absent from the current crawl.
    """
    if not path.exists():
        if allow_missing:
            return {}
        raise CatalogError(f"{path}: benchmark slug registry is missing")
    try:
        payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise CatalogError(f"{path}: cannot read benchmark slugs: {exc}") from exc
    if not isinstance(payload, dict) or payload.get("schema_version") != 1:
        raise CatalogError(f"{path}: expected benchmark slugs schema_version 1")
    mapping = payload.get("benchmarks")
    if not isinstance(mapping, dict):
        raise CatalogError(f"{path}: benchmarks must be a key-to-slug mapping")
    validated: dict[str, str] = {}
    seen_slugs: dict[str, str] = {}
    for key, slug in mapping.items():
        if not isinstance(key, str) or not key.strip():
            raise CatalogError(f"{path}: invalid benchmark key {key!r}")
        if not isinstance(slug, str) or not _SAFE_SLUG_RE.fullmatch(slug):
            raise CatalogError(f"{path}: {key}: unsafe benchmark slug {slug!r}")
        if len(slug) > MAX_SLUG_LENGTH:
            raise CatalogError(f"{path}: {key}: slug {slug!r} exceeds {MAX_SLUG_LENGTH} characters")
        if slug in RESERVED_SLUGS:
            raise CatalogError(f"{path}: {key}: slug {slug!r} is a reserved route word")
        prior = seen_slugs.get(slug)
        if prior is not None:
            raise CatalogError(
                f"{path}: duplicate slug {slug!r} assigned to both {prior!r} and {key!r}"
            )
        seen_slugs[slug] = key
        validated[key] = slug
    return validated


def resolve_benchmark_slugs(
    records: list[dict[str, Any]],
    persisted: dict[str, str],
    reserved: Iterable[str] = (),
) -> dict[str, str]:
    """Return immutable slugs for ``records``, preserving every persisted mapping.

    Existing keys in ``persisted`` never change. Every slug in ``persisted``
    (including retired keys) stays reserved. Unassigned records are ordered by
    ``migration_sort_key`` and assigned in two passes so a ``-2`` collision
    suffix cannot steal another unassigned benchmark's natural base slug (such
    as ``arc-agi-2``).

    ``reserved`` holds addresses a new record must not take either: the
    pre-#1537 slugs that forward to another record. A live slug wins over such a
    redirect, so handing one out would silently move a saved link to a
    different record (``hle`` forwards to model-reports:hle, #1871).
    """
    assigned: dict[str, str] = {}
    used: set[str] = set(persisted.values()) | set(reserved)
    unassigned: list[dict[str, Any]] = []

    for record in records:
        key = str(record["key"])
        if key in persisted:
            assigned[key] = persisted[key]
        else:
            unassigned.append(record)

    ordered = sorted(unassigned, key=migration_sort_key)
    bases: dict[str, str] = {}
    for record in ordered:
        key = str(record["key"])
        base = benchmark_slug(str(record.get("name") or ""))
        if not base:
            base = benchmark_slug(key) or _NON_ALNUM.sub("-", key.lower()).strip("-")
        if not base:
            raise CatalogError(f"record {key!r} has no slug-safe characters")
        bases[key] = base

    # Pass 1: claim natural base slugs for the highest-priority unassigned record.
    for record in ordered:
        key = str(record["key"])
        base = bases[key]
        if base not in used:
            assigned[key] = base
            used.add(base)

    # Pass 2: disambiguate remaining collisions with -2, -3, ... skipping used slugs.
    for record in ordered:
        key = str(record["key"])
        if key in assigned:
            continue
        base = bases[key]
        number = 2
        candidate = _with_suffix(base, number)
        while candidate in used:
            number += 1
            candidate = _with_suffix(base, number)
        assigned[key] = candidate
        used.add(candidate)

    return assigned


def apply_benchmark_slugs(
    records: list[dict[str, Any]],
    slugs: dict[str, str],
    legacy: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Attach the resolved immutable slug, and any former slugs, to every record."""
    result = []
    for record in records:
        row = {**record, "slug": slugs[str(record["key"])]}
        previous = former_slugs(row, legacy or {})
        if previous:
            row["former_slugs"] = previous
        result.append(row)
    return result


def write_benchmark_slugs(slugs: dict[str, str], path: Path = DEFAULT_SLUGS_PATH) -> Path:
    """Write the sorted, immutable slug registry YAML."""
    path.parent.mkdir(parents=True, exist_ok=True)
    header = (
        "# Immutable benchmark URL slugs (#1537).\n"
        "#\n"
        "# Generated once from each benchmark's normalized name and frozen here so\n"
        "# title edits, recrawls, or newly added records never shift an existing\n"
        "# /benchmarks/<slug>/ URL. Retired keys remain here so their slugs are\n"
        "# never silently reassigned. Run `python scripts/sync_benchmark_slugs.py`\n"
        "# after adding new benchmarks to freeze their slugs without altering\n"
        "# existing entries.\n"
    )
    payload = {
        "schema_version": 1,
        "benchmarks": dict(sorted(slugs.items())),
    }
    path.write_text(
        header + yaml.safe_dump(payload, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
        newline="\n",
    )
    return path


def load_legacy_benchmark_slugs(path: Path = DEFAULT_LEGACY_SLUGS_PATH) -> dict[str, str]:
    """The frozen key -> slug map of pages from before #1537 (#1106)."""
    if not path.exists():
        return {}
    try:
        payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise CatalogError(f"{path}: cannot read legacy benchmark slugs: {exc}") from exc
    mapping = payload.get("benchmarks") if isinstance(payload, dict) else None
    if payload.get("schema_version") != 1 or not isinstance(mapping, dict):
        raise CatalogError(f"{path}: expected legacy slugs schema_version 1 with a benchmarks map")
    for key, slug in mapping.items():
        if not isinstance(key, str) or not isinstance(slug, str) or not slug:
            raise CatalogError(f"{path}: invalid legacy slug entry {key!r}: {slug!r}")
    return dict(mapping)


def former_slugs(record: dict[str, Any], legacy: dict[str, str]) -> list[str]:
    """Slugs a record was published under before its current one (#1106).

    Its page from before #1537 (``legacy``, by key) and, for a record renamed
    by #1589, the address its former key gave it.
    """
    slugs = [
        legacy.get(str(record["key"])),
        *(slugify(str(k)) for k in record.get("former_keys") or []),
    ]
    return [slug for slug in dict.fromkeys(slugs) if slug and slug != record.get("slug")]


def legacy_benchmark_slugs(records: list[dict[str, Any]]) -> dict[str, str]:
    """Each former slug to the key of the record it now forwards to.

    A former slug that is another record's live slug, or that two records
    claim, is left alone: the live page keeps its address.
    """
    live = {str(record.get("slug")) for record in records}
    legacy: dict[str, str] = {}
    shared: set[str] = set()
    for record in records:
        key = str(record.get("key") or "")
        if not key:
            continue
        for slug in record.get("former_slugs") or []:
            if slug in live:
                continue
            if slug in legacy and legacy[slug] != key:
                shared.add(slug)
            legacy.setdefault(slug, key)
    return {slug: key for slug, key in legacy.items() if slug not in shared}
