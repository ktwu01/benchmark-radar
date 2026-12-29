"""Attach benchmark-radar.com attention signals to catalog records.

GitHub stars, Hugging Face paper upvotes and dataset downloads are observations
of a repository or paper on a date, exported from Claire Radar with that date
(scripts/export_claire_library_signals.py). They reach a record through the
same exact identity stages as the Library's directions (candidate_stages), and
only when every candidate reports the same values: two .com records that share a
paper but track different repositories would otherwise lend one record the
other's stars.

`github_stars_30d` is the stars gained in the 30 days ending on the observation
date, read from the sparse history (a value is stored only when it changes). The
history starts 2026-08-19, so a longer window would really measure "since
collection began"; when the history does not reach back 30 days the gain is
None rather than a guess.

A record the export does not reach may carry its own dated observation: the
Hugging Face "bench" snapshot (#1806) records each dataset's downloads, which
the Hub reports as the last 30 days, the same window as `hf_dataset_downloads`.
Such a record gets that one signal, dated by the snapshot's crawl, with
`join: "source_metadata"`. An export signal always wins, so one record never
mixes two observation dates.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from .library_directions import candidate_stages

DEFAULT_LIBRARY_SIGNALS_PATH = Path("data/catalog/claire_library_signals.json")
SIGNAL_NAMES = ("github_stars", "hf_paper_upvotes", "hf_dataset_downloads")
GAIN_WINDOW_DAYS = 30


def load_library_signals(path: Path = DEFAULT_LIBRARY_SIGNALS_PATH) -> dict[str, Any] | None:
    if not path.exists():
        return None
    document = json.loads(path.read_text(encoding="utf-8"))
    if document.get("schema_version") != 1:
        raise ValueError(f"{path}: unsupported schema_version")
    return document


def stars_gained(history: list[list[Any]], as_of: str, days: int = GAIN_WINDOW_DAYS) -> int | None:
    """Stars gained in the `days` ending on `as_of`, or None if uncovered."""
    if not history:
        return None
    start = (date.fromisoformat(as_of) - timedelta(days=days)).isoformat()
    points = sorted((str(day), int(value)) for day, value in history)
    if points[0][0] > start:
        return None
    before = [value for day, value in points if day <= start][-1]
    latest = [value for day, value in points if day <= as_of][-1]
    return latest - before


def repository_of(entry: dict[str, Any]) -> str | None:
    """The .com record's GitHub repository (``gh:owner/repo``), or None."""
    repositories = sorted(
        str(artifact).lower()
        for artifact in entry.get("artifacts") or []
        if str(artifact).startswith("gh:")
    )
    return ",".join(repositories) or None


def _signals(entry: dict[str, Any], record_id: str, join: str, observed_on: str) -> dict[str, Any]:
    as_of = entry.get("as_of") or observed_on
    return {
        **{name: entry.get(name) for name in SIGNAL_NAMES},
        "github_stars_30d": stars_gained(entry.get("github_stars_history") or [], as_of)
        if as_of
        else None,
        # The record's own day, on which the 30-day gain ends.
        "as_of": as_of,
        # The day of the export, by which every value above was read. ``as_of`` does
        # not fit them all: most stars were refreshed after it, and a value whose
        # refresh failed is older.
        "collected_by": observed_on or as_of,
        "join": join,
        "source_record": record_id,
        # The observed repository, so a total can count it once however many
        # catalog records (sources, or benchmarks sharing it) it reaches.
        "repository": repository_of(entry),
    }


HUB_SOURCES = ("huggingface_bench", "huggingface_hub_stats")


def source_signals(record: dict[str, Any]) -> dict[str, Any] | None:
    """The record's own Hub downloads observation, shaped like an export signal.

    Both Hub sources keep the Hub's downloads and the crawl time in their
    metadata: the popular "bench" datasets (#1806) and the tagged datasets of
    the Hub screen (#1849).
    """
    metadata = record.get("source_metadata") or {}
    hub = next((metadata[name] for name in HUB_SOURCES if isinstance(metadata.get(name), dict)), {})
    downloads, crawled_at = hub.get("downloads"), str(hub.get("crawled_at") or "")[:10]
    # bool is an int in Python, so a stray true is no count.
    if isinstance(downloads, bool) or not isinstance(downloads, int) or not crawled_at:
        return None
    return {
        "github_stars": None,
        "hf_paper_upvotes": None,
        "hf_dataset_downloads": downloads,
        "github_stars_30d": None,
        "as_of": crawled_at,
        "collected_by": crawled_at,
        "join": "source_metadata",
        "source_record": record["key"],
        "repository": None,
    }


def assign_library_signals(
    records: list[dict[str, Any]], document: dict[str, Any] | None
) -> dict[str, dict[str, Any]]:
    """Map catalog record keys to their observed signals, by exact identity only.

    Records the export does not reach keep their own observation, if any.
    """
    signals = _export_signals(records, document) if document else {}
    for record in records:
        if record["key"] not in signals and (own := source_signals(record)):
            signals[record["key"]] = own
    return signals


def _export_signals(
    records: list[dict[str, Any]], document: dict[str, Any]
) -> dict[str, dict[str, Any]]:
    entries: dict[str, Any] = document["records"]
    observed_on = str((document.get("source") or {}).get("observed_on") or "")
    signals: dict[str, dict[str, Any]] = {}
    for record, stages in candidate_stages(records, entries):
        for join, candidates in stages:
            values = {
                json.dumps(
                    {name: entries[candidate].get(name) for name in SIGNAL_NAMES},
                    sort_keys=True,
                )
                for candidate in candidates
            }
            if len(values) == 1:
                chosen = min(candidates)
                signals[record["key"]] = _signals(entries[chosen], chosen, join, observed_on)
                break
    return signals
