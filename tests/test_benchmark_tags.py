"""Coverage checks for build-time tags across the historical snapshot corpus."""

from __future__ import annotations

import json
from pathlib import Path

from benchmark_radar.benchmark_tags import export_tags, write_tags

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT_DIR = ROOT / "data/snapshots"


def test_every_deduplicated_snapshot_record_has_tags(tmp_path):
    expected = export_tags(SNAPSHOT_DIR)
    output = tmp_path / "benchmark-tags.json"
    result = write_tags(SNAPSHOT_DIR, output)

    assert result == expected
    assert result["schema_version"] == 1
    assert result["deduplication_key"] == ["source", "source_id"]
    assert result["record_count"] >= 30_000
    keys = {(row["source"], row["source_id"]) for row in result["records"]}
    assert len(keys) == result["record_count"]
    assert all(row["tags"] for row in result["records"])
    assert json.loads(output.read_text(encoding="utf-8")) == expected
