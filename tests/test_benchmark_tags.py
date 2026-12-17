"""Coverage checks for the full historical deduplicated benchmark tag map."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.export_benchmark_tags import export_tags  # noqa: E402

TAG_PATH = ROOT / "data/catalog/benchmark_tags.json"
SNAPSHOT_DIR = ROOT / "data/snapshots"


def test_every_deduplicated_snapshot_record_has_tags():
    exported = json.loads(TAG_PATH.read_text(encoding="utf-8"))
    expected = export_tags(SNAPSHOT_DIR)

    assert exported["schema_version"] == 1
    assert exported["deduplication_key"] == ["source", "source_id"]
    assert exported["record_count"] == len(expected["records"])
    assert exported["records"] == expected["records"]

    keys = {(row["source"], row["source_id"]) for row in exported["records"]}
    assert len(keys) == exported["record_count"]
    assert exported["record_count"] >= 30_000
    assert all(row["tags"] for row in exported["records"])
    assert all(all(isinstance(tag, str) and tag for tag in row["tags"]) for row in exported["records"])


def test_uncategorized_records_are_explicitly_retained():
    exported = json.loads(TAG_PATH.read_text(encoding="utf-8"))
    uncategorized = [row for row in exported["records"] if row["tags"] == ["uncategorized"]]

    assert uncategorized
    assert len(uncategorized) == 10
