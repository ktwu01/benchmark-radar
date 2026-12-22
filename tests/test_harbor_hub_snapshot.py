"""Harbor Hub's public dataset list enters the catalog as committed (#478).

The committed CSV must be exactly what scripts/reshape_harbor_hub.py makes from
the committed export, so no row is edited by hand; the registry entry must pin
it; and each record must keep the hub's name, description and page link.
"""

from __future__ import annotations

import csv
import hashlib
import importlib.util
import json
from pathlib import Path

import yaml

from benchmark_radar.catalog import normalize_snapshot
from benchmark_radar.leaderboard_snapshots import load_snapshots

ROOT = Path(__file__).resolve().parents[1]
EXPORT = ROOT / "data/leaderboard_snapshots/harbor_hub/datasets.json"
CSV = ROOT / "data/leaderboard_snapshots/harbor_hub_benchmarks_2026-12-21.csv"
SNAPSHOT_ID = "harbor_hub_2026-12-21"


def _reshape_module():
    spec = importlib.util.spec_from_file_location(
        "reshape_harbor_hub", ROOT / "scripts/reshape_harbor_hub.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _export() -> dict:
    return json.loads(EXPORT.read_text(encoding="utf-8"))


def _records() -> dict[str, dict]:
    (snapshot,) = [
        item
        for item in load_snapshots(ROOT / "data/leaderboard_snapshots.yml")["snapshots"]
        if item["id"] == SNAPSHOT_ID
    ]
    return {
        record["source_benchmark_id"]: record
        for record in normalize_snapshot(snapshot)["source_records"]
    }


def test_the_csv_is_exactly_the_reshape_of_the_committed_export():
    with CSV.open(encoding="utf-8", newline="") as handle:
        committed = list(csv.DictReader(handle))
    assert committed == _reshape_module().reshape(EXPORT)


def test_the_registry_pins_the_csv_and_one_record_per_hub_dataset():
    registry = yaml.safe_load((ROOT / "data/leaderboard_snapshots.yml").read_text())
    (entry,) = [item for item in registry["snapshots"] if item["id"] == SNAPSHOT_ID]
    assert entry["benchmark_sha256"] == hashlib.sha256(CSV.read_bytes()).hexdigest()
    datasets = {(v["organization_name"], v["name"]) for v in _export()["dataset_versions"]}
    assert entry["benchmark_count"] == len(datasets)


def test_every_hub_dataset_is_a_record_with_its_name_and_page():
    records = _records()
    versions = _export()["dataset_versions"]
    assert set(records) == {f"{v['organization_name']}/{v['name']}" for v in versions}
    terminal = records["terminal-bench/terminal-bench"]
    assert terminal["key"] == "harbor-hub:terminal-bench/terminal-bench"
    assert terminal["source"] == "harbor_hub"
    # The catalog's name normalizer gives the familiar capitalization; the
    # hub's own reference stays searchable as an alias.
    assert terminal["name"].casefold() == "terminal-bench"
    assert "terminal-bench/terminal-bench" in terminal["aliases"]
    assert terminal["provenance"]["source_url"] == (
        "https://hub.harborframework.com/datasets/terminal-bench/terminal-bench"
    )


def test_a_datasets_versions_share_its_record_and_the_hub_latest_tag_is_current():
    metadata = _records()["terminal-bench/terminal-bench"]["source_metadata"]["harbor_hub"]
    published = [
        v
        for v in _export()["dataset_versions"]
        if v["organization_name"] == "terminal-bench" and v["name"] == "terminal-bench"
    ]
    assert len(metadata["versions"]) == len(published)
    (latest,) = [v for v in published if "latest" in v["tags"]]
    assert metadata["current_version"] == latest["version"]
    assert metadata["current_task_count"] == latest["task_count"]


def test_no_account_identifier_or_hub_time_becomes_a_published_fact():
    # The publisher's user id identifies an account, and a hub publication
    # time is not a release date.
    with CSV.open(encoding="utf-8", newline="") as handle:
        text = handle.read()
    for version in _export()["dataset_versions"]:
        if version.get("published_by"):
            assert version["published_by"] not in text
    assert not any(record.get("released") for record in _records().values())


def test_a_dataset_without_a_current_description_takes_its_newest_one():
    module = _reshape_module()
    base = {"organization_name": "o", "name": "d", "content_hash": "h", "yanked_at": None}
    versions = [
        {
            **base,
            "version": "2",
            "revision": 2,
            "tags": ["latest"],
            "task_count": 3,
            "published_at": "2026-12-02T00:00:00Z",
            "description": "",
        },
        {
            **base,
            "version": "1",
            "revision": 1,
            "tags": [],
            "task_count": 2,
            "published_at": "2026-12-01T00:00:00Z",
            "description": "First  release.",
        },
    ]
    row = module.row("o/d", versions)
    assert row["description"] == "First release."
    assert json.loads(row["extra_json"])["current_version"] == "2"
