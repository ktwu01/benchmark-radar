"""Order search results by disclosed impact signals (issue #1545).

A broad query such as "finance" fully matches about 160 catalog records, and
ordering them by lexical score alone put FinQA at 35th, behind internal model
report entries a reader cannot run. Matching still decides which records are
results; among them this module supplies the order.

The score uses only signals Radar already collects, each as a percentile among
the catalog records that disclose it:

- ``github_stars`` and ``hf_paper_upvotes`` and ``hf_dataset_downloads`` from
  the record's attention signals;
- ``scored_models``, the number of models with a reported score;
- ``lab_reports``, the number of model cards and reports that list a
  model-report benchmark (``evidence_summary.report_count``), leaving out the
  benchmark's own leaderboard pages. Other sources have only the one page the
  record was imported from, so it says nothing and is not used.

Coverage is partial, so a missing signal is unknown, not zero: the score is the
mean of the disclosed percentiles, shrunk toward the middle (0.5) by one
pseudo-signal. A record that discloses nothing scores 0.5, and one strong
signal alone cannot outrank a record that is strong on several.

The score is computed once here, for QueryService and for the website's search
file, so the CLI, HTTP and site searches share one order (docs/query-surfaces.md).
"""

from __future__ import annotations

import re
from bisect import bisect_left, bisect_right
from collections.abc import Iterable
from typing import Any

# Read from GitHub and Hugging Face, each on or before the record's ``collected_by``.
ATTENTION_SIGNALS = ("github_stars", "hf_paper_upvotes", "hf_dataset_downloads")
IMPACT_SIGNALS = (
    *ATTENTION_SIGNALS,
    "scored_models",
    "lab_reports",
)
# One pseudo-signal at the middle: shrinks records that disclose little.
PRIOR_WEIGHT = 1
UNKNOWN_IMPACT = 0.5
# How far impact moves a record's retrieval score: x(1 + w(impact - 0.5)),
# so between 0.75x and 1.25x. Full-match retrieval scores sit close together,
# and w = 1 already pushed SAT Math (second-best match for "math reasoning")
# out of the top 20 behind famous general benchmarks; 0.5 is the largest weight
# that keeps every case in tests/fixtures/search_relevance.yml.
IMPACT_WEIGHT = 0.5


# Records whose own name marks them as vendor-internal evaluations that outside
# readers cannot run (#1545).
_INTERNAL_MARKER = re.compile(r"\(\s*internal\s*\)", re.IGNORECASE)


def is_internal_benchmark(record: dict[str, Any]) -> bool:
    """Whether a benchmark's own name marks it as vendor-internal (#1545)."""
    return bool(_INTERNAL_MARKER.search(str(record.get("name") or "")))


def impact_weighted(retrieval_score: float, impact: float) -> float:
    """A retrieval score weighted by impact (site/assets/catalog-search.js too)."""
    return retrieval_score * (1 + IMPACT_WEIGHT * (impact - UNKNOWN_IMPACT))


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def impact_signals(record: dict[str, Any]) -> dict[str, float]:
    """The signals a catalog record discloses, by name; absent ones are left out."""
    attention = record.get("attention_signals") or {}
    evidence = record.get("evidence_summary") or {}
    values = {
        "github_stars": attention.get("github_stars"),
        "hf_paper_upvotes": attention.get("hf_paper_upvotes"),
        "hf_dataset_downloads": attention.get("hf_dataset_downloads"),
        "scored_models": evidence.get("model_count"),
        "lab_reports": (
            evidence.get("report_count") if record.get("source") == "model_reports" else None
        ),
    }
    return {
        name: number for name, value in values.items() if (number := _number(value)) is not None
    }


def impact_counts(record: dict[str, Any]) -> dict[str, int | str]:
    """The counts behind a record's impact score, for search evidence badges (#1545).

    A measured zero lowers the score, so it is kept; a missing signal is unknown
    and is left out. Every GitHub and Hugging Face count was read on or before
    ``collected_by``; HF downloads cover the 30 days before they were read.
    """
    counts: dict[str, int | str] = {
        name: int(round(value)) for name, value in impact_signals(record).items()
    }
    collected_by = (record.get("attention_signals") or {}).get("collected_by")
    if collected_by and not counts.keys().isdisjoint(ATTENTION_SIGNALS):
        counts["collected_by"] = str(collected_by)
    return counts


def primary_direction(record: dict[str, Any]) -> str | None:
    """The record's primary library direction, such as ``finance-legal``."""
    direction = record.get("library_direction") or {}
    primary = direction.get("primary") if isinstance(direction, dict) else None
    return str(primary) if primary else None


def impact_scores(records: Iterable[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Each record's impact score and the percentile of every signal behind it.

    Percentiles are mid-rank (ties share the middle of their run) among the
    records that disclose that signal, so the result does not depend on record
    order.
    """
    signals = {str(record.get("key")): impact_signals(record) for record in records}
    distributions: dict[str, list[float]] = {name: [] for name in IMPACT_SIGNALS}
    for values in signals.values():
        for name, value in values.items():
            distributions[name].append(value)
    for values in distributions.values():
        values.sort()

    scores: dict[str, dict[str, Any]] = {}
    for key, values in signals.items():
        components: dict[str, dict[str, float]] = {}
        for name in IMPACT_SIGNALS:
            if name not in values:
                continue
            column = distributions[name]
            low = bisect_left(column, values[name])
            high = bisect_right(column, values[name])
            components[name] = {
                "value": values[name],
                "percentile": round((low + high) / 2 / len(column), 4),
            }
        total = sum(component["percentile"] for component in components.values())
        score = (total + PRIOR_WEIGHT * UNKNOWN_IMPACT) / (len(components) + PRIOR_WEIGHT)
        scores[key] = {"score": round(score, 6), "signals": components}
    return scores


def search_order_fields(record: dict[str, Any], impact: dict[str, Any] | None) -> dict[str, Any]:
    """The fields a search order reads, added to a catalog record (#1545).

    The website's search file carries ``impact`` and ``primary_direction``
    too, so site/assets/catalog-search.js orders by the same values.
    """
    return {
        "impact": impact["score"] if impact else UNKNOWN_IMPACT,
        "impact_signals": impact["signals"] if impact else {},
        "primary_direction": primary_direction(record),
    }
