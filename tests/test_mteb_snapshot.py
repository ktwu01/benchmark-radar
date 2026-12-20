"""MTEB's benchmark registry enters the catalog as committed (#810).

The committed CSV must be exactly what scripts/reshape_mteb.py makes from the
committed export, so no row is edited by hand; the registry entry must pin it;
and each record must keep MTEB's own name, description and source line.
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
EXPORT = ROOT / "data/leaderboard_snapshots/mteb/benchmarks.json"
CSV = ROOT / "data/leaderboard_snapshots/mteb_benchmarks_2026-12-19.csv"
SNAPSHOT_ID = "mteb_2026-12-19"


def _reshape_module():
    spec = importlib.util.spec_from_file_location("reshape_mteb", ROOT / "scripts/reshape_mteb.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _entry() -> dict:
    registry = yaml.safe_load((ROOT / "data/leaderboard_snapshots.yml").read_text())
    (entry,) = [item for item in registry["snapshots"] if item["id"] == SNAPSHOT_ID]
    return entry


def test_the_csv_is_exactly_the_reshape_of_the_committed_export():
    with CSV.open(encoding="utf-8", newline="") as handle:
        committed = list(csv.DictReader(handle))
    assert committed == _reshape_module().reshape(EXPORT)


def test_the_registry_pins_the_csv_and_its_count():
    entry = _entry()
    assert entry["benchmark_sha256"] == hashlib.sha256(CSV.read_bytes()).hexdigest()
    export = json.loads(EXPORT.read_text(encoding="utf-8"))
    assert entry["benchmark_count"] == export["benchmark_count"] == len(export["benchmarks"])
    # MTEB's licence travels with the export it covers.
    assert "Apache License" in (EXPORT.parent / "LICENSE.txt").read_text(encoding="utf-8")


def test_every_benchmark_links_the_line_that_defines_it_at_the_pinned_commit():
    export = json.loads(EXPORT.read_text(encoding="utf-8"))
    prefix = f"https://github.com/embeddings-benchmark/mteb/blob/{export['tag_commit']}/"
    for benchmark in export["benchmarks"]:
        assert benchmark["definition_url"].startswith(prefix), benchmark["name"]
        assert "#L" in benchmark["definition_url"], benchmark["name"]


def test_each_record_keeps_mtebs_name_description_and_source():
    (snapshot,) = [
        item
        for item in load_snapshots(ROOT / "data/leaderboard_snapshots.yml")["snapshots"]
        if item["id"] == SNAPSHOT_ID
    ]
    records = {
        record["source_benchmark_id"]: record
        for record in normalize_snapshot(snapshot)["source_records"]
    }
    export = {item["name"]: item for item in json.loads(EXPORT.read_text())["benchmarks"]}
    assert set(records) == set(export)
    beir = records["BEIR"]
    assert beir["key"] == "mteb:BEIR"
    assert beir["source"] == "mteb"
    assert beir["description"]["en"] == " ".join(export["BEIR"]["description"].split())
    assert beir["provenance"]["source_url"] == export["BEIR"]["definition_url"]
    assert {"kind": "paper", "url": "https://arxiv.org/abs/2104.08663"} in [
        {key: artifact[key] for key in ("kind", "url")} for artifact in beir["artifacts"]
    ]
    # The registry name names the record; the leaderboard's menu label, which
    # alone does not name a benchmark, stays searchable as an alias.
    english = records["MTEB(eng, v2)"]
    assert english["name"] == "MTEB(eng, v2)"
    assert export["MTEB(eng, v2)"]["display_name"] in english["aliases"]


def test_a_superseded_benchmark_stays_a_record_and_says_so():
    (snapshot,) = [
        item
        for item in load_snapshots(ROOT / "data/leaderboard_snapshots.yml")["snapshots"]
        if item["id"] == SNAPSHOT_ID
    ]
    records = {
        record["source_benchmark_id"]: record
        for record in normalize_snapshot(snapshot)["source_records"]
    }
    metadata = records["MTEB(eng, v1)"]["source_metadata"]["mteb"]
    assert metadata["superseded_by"] == ["MTEB(eng, v2)"]
    assert records["MTEB(eng, v2)"]["source_metadata"]["mteb"]["superseded_by"] is None


def test_the_reference_goes_to_the_link_it_is():
    links = _reshape_module().links
    assert links("https://aclanthology.org/2024.emnlp-main.47/", "")["paper_url"]
    assert links("https://github.com/CoIR-team/coir", "")["repo_url"]
    assert links("https://huggingface.co/datasets/org/set", "")["dataset_url"]
    assert links("https://brightbenchmark.github.io/", "")["project_url"]
    # With no paper reference, the one paper link the citation's url fields
    # give is used, before any arXiv id...
    cited = "url = {https://aclanthology.org/2025.acl-long.1072/},\n eprint = {2407.02883}"
    assert links("https://github.com/CoIR-team/coir", cited)["paper_url"] == (
        "https://aclanthology.org/2025.acl-long.1072/"
    )
    # ...then the one arXiv paper a citation names...
    assert links("", "eprint = {2502.13595},")["paper_url"] == "https://arxiv.org/abs/2502.13595"
    # ...but a citation naming two papers picks neither.
    assert links("", "arXiv:2412.00532 and arXiv:2508.01643")["paper_url"] == ""


def test_each_record_takes_the_modality_its_tasks_share():
    modality = _reshape_module().modality
    assert modality(["text"]) == "text"
    assert modality(["image", "text"]) == "multimodal"
    assert modality([]) == ""
    rows = {row["benchmark_id"]: row for row in _reshape_module().reshape(EXPORT)}
    assert rows["MAEB(v1, audio-only)"]["modality"] == "audio"
    assert rows["MIEB(Img)"]["modality"] == "image"
    assert rows["BEIR"]["modality"] == "text"
