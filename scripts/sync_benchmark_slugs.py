"""Freeze immutable URL slugs for any newly added catalog benchmarks (#1537).

Reads the current catalog inputs, preserves every existing entry in
``data/catalog/benchmark_slugs.yml`` unchanged (including retired keys so their
slugs stay reserved), assigns deterministic title-based slugs to any keys not
yet in the registry, and writes the updated YAML.

Run from the repository root after adding benchmarks:

    python scripts/sync_benchmark_slugs.py
"""

from __future__ import annotations

from pathlib import Path

from benchmark_radar.benchmark_scores import DEFAULT_SCORES_PATH, load_scores
from benchmark_radar.catalog import normalize_snapshot, snapshot_source
from benchmark_radar.catalog_dates import apply_benchmark_dates, load_benchmark_dates
from benchmark_radar.catalog_opencompass import normalize_opencompass
from benchmark_radar.catalog_overrides import (
    apply_llm_stats_identity_overrides,
    load_llm_stats_identity_overrides,
)
from benchmark_radar.catalog_reports import normalize_reports
from benchmark_radar.catalog_slugs import (
    DEFAULT_SLUGS_PATH,
    load_benchmark_slugs,
    load_legacy_benchmark_slugs,
    resolve_benchmark_slugs,
    write_benchmark_slugs,
)
from benchmark_radar.leaderboard_snapshots import DEFAULT_SNAPSHOTS_PATH, load_snapshots
from benchmark_radar.model_cards import DEFAULT_REGISTRY_PATH, load_registry


def main() -> None:
    crawled = load_snapshots(DEFAULT_SNAPSHOTS_PATH)
    normalized = [
        normalize_snapshot(snapshot)
        for snapshot in crawled["snapshots"]
        if snapshot_source(snapshot["id"]) is not None
    ]
    normalized.append(
        normalize_reports(
            load_registry(DEFAULT_REGISTRY_PATH),
            load_scores(DEFAULT_SCORES_PATH),
        )
    )
    opencompass_snapshot = next(
        (item for item in crawled["snapshots"] if item["id"] == "opencompass_hub_2026-08-17"),
        None,
    )
    if opencompass_snapshot is None:
        raise ValueError("OpenCompass catalog snapshot is missing from the registry")
    opencompass = normalize_opencompass(catalog_snapshot=opencompass_snapshot)

    raw_records = [
        item for result in normalized for item in result["source_records"]
    ] + opencompass["source_records"]
    date_facts = load_benchmark_dates(raw_records)
    overrides = load_llm_stats_identity_overrides(raw_records)

    enriched_records = []
    for result in normalized:
        rows = result["source_records"]
        if result["validation"]["source"] == "llm_stats":
            rows = apply_llm_stats_identity_overrides(rows, overrides)
        rows = apply_benchmark_dates(rows, date_facts)
        enriched_records.extend(rows)
    enriched_records.extend(apply_benchmark_dates(opencompass["source_records"], date_facts))

    persisted = load_benchmark_slugs(DEFAULT_SLUGS_PATH, allow_missing=True)
    # Old addresses that forward to a record stay theirs (#1871).
    reserved = load_legacy_benchmark_slugs().values()
    resolved = resolve_benchmark_slugs(enriched_records, persisted, reserved)
    # Keep every prior key (including retired ones) so its slug remains reserved.
    merged = {**persisted, **resolved}
    added = len(merged) - len(persisted)
    write_benchmark_slugs(merged, DEFAULT_SLUGS_PATH)
    print(
        f"{Path(DEFAULT_SLUGS_PATH)}: {len(persisted)} preserved, "
        f"{added} added, {len(merged)} total"
    )


if __name__ == "__main__":
    main()
