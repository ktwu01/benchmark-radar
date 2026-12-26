"""EvalScope's benchmark registry enters the catalog as committed (#360).

The committed CSV must be exactly what scripts/reshape_evalscope.py makes from
the committed export, so no row is edited by hand; the registry entry must pin
it; each record must keep EvalScope's own name, description and source file;
and every entry is a record, the adapters EvalScope tags Custom flagged as such.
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
EXPORT = ROOT / "data/leaderboard_snapshots/evalscope/benchmarks.json"
CSV = ROOT / "data/leaderboard_snapshots/evalscope_benchmarks_2026-12-21.csv"
SNAPSHOT_ID = "evalscope_2026-12-21"


def _reshape_module():
    spec = importlib.util.spec_from_file_location(
        "reshape_evalscope", ROOT / "scripts/reshape_evalscope.py"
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


def test_the_registry_pins_the_csv_and_its_count():
    registry = yaml.safe_load((ROOT / "data/leaderboard_snapshots.yml").read_text())
    (entry,) = [item for item in registry["snapshots"] if item["id"] == SNAPSHOT_ID]
    assert entry["benchmark_sha256"] == hashlib.sha256(CSV.read_bytes()).hexdigest()
    export = _export()
    assert entry["benchmark_count"] == export["benchmark_count"] == len(export["benchmarks"])
    # EvalScope's licence travels with the export it covers.
    assert "Apache License" in (EXPORT.parent / "LICENSE.txt").read_text(encoding="utf-8")


def test_every_entry_is_a_record_and_custom_adapters_say_so():
    # principle.md: an evaluation tool is never filtered out. EvalScope's
    # Custom adapters run a user's own data, so they are flagged, not dropped.
    export = _export()["benchmarks"]
    records = _records()
    assert set(records) == {b["name"] for b in export}
    custom = {b["name"] for b in export if "Custom" in (b.get("tags") or [])}
    assert custom  # the flag is exercised, not vacuous
    for name, record in records.items():
        assert record["source_metadata"]["evalscope"]["custom_adapter"] is (name in custom)


def test_every_benchmark_links_its_metadata_file_at_the_pinned_commit():
    export = _export()
    prefix = (
        f"https://github.com/modelscope/evalscope/blob/{export['tag_commit']}/"
        "evalscope/benchmarks/_meta/"
    )
    for benchmark in export["benchmarks"]:
        assert benchmark["source_url"] == f"{prefix}{benchmark['name']}.json"


def test_each_record_keeps_evalscopes_name_description_and_source():
    export = {item["name"]: item for item in _export()["benchmarks"]}
    vista = _records()["logic_vista"]
    assert vista["key"] == "evalscope:logic_vista"
    assert vista["source"] == "evalscope"
    assert vista["name"] == export["logic_vista"]["pretty_name"]
    assert "logic_vista" in vista["aliases"]
    assert vista["description"]["en"] == _reshape_module().overview(
        export["logic_vista"]["description"]
    )
    assert vista["provenance"]["source_url"] == export["logic_vista"]["source_url"]
    artifacts = [{k: a[k] for k in ("kind", "url")} for a in vista["artifacts"]]
    assert {"kind": "paper", "url": export["logic_vista"]["paper_url"]} in artifacts
    assert {
        "kind": "dataset",
        "url": f"https://modelscope.cn/datasets/{export['logic_vista']['dataset_id']}",
    } in artifacts


def test_every_benchmark_the_issue_names_is_a_record():
    # The v1.11.0 notes quoted in #360, by EvalScope's own display names.
    named = {
        "PerceptionBench", "ScreenSpot-Pro", "PMC-VQA", "LogicVista", "CC-OCR-V2",
        "SLAKE", "olmOCR-Bench", "CountQA", "HiPhO", "PhyX-MC", "PhyX-OE", "PLawBench",
        "MILU", "ARC-Challenge-Indic", "GSM8K-Indic", "BoolQ-Indic", "TriviaQA-Indic-MCQ",
        "IndicParam", "Sanskriti", "HellaSwag-Hindi",
    }  # fmt: skip
    names = {record["name"] for record in _records().values()}
    assert named <= names
    assert any(name.startswith("BhashaBench-V1") for name in names)
    assert any(name.startswith("BhashaBench-Multi") for name in names)


def test_links_go_to_the_column_they_are():
    links = _reshape_module().links
    assert links("https://arxiv.org/abs/2407.04973", "evalscope/LogicVista") == {
        "paper_url": "https://arxiv.org/abs/2407.04973",
        "repo_url": "",
        "dataset_url": "https://modelscope.cn/datasets/evalscope/LogicVista",
        "project_url": "",
    }
    assert links("", "https://github.com/hkust-nlp/Toolathlon")["repo_url"]
    assert links("", "https://huggingface.co/datasets/org/set")["dataset_url"].startswith(
        "https://huggingface.co/"
    )
    assert links("", "https://hub.harborframework.com/datasets/x/y/latest")["project_url"]
    # A link straight to a PDF is a paper on any host.
    pdf = "https://storage.googleapis.com/deepmind-media/x/paper.pdf"
    assert links(pdf, "google/deepsearchqa")["paper_url"] == pdf
    assert links("https://www.2077ai.com/kina", "")["project_url"]
    # A bare name that is no ModelScope owner/name id is not a dataset link.
    assert links("", "skillsbench")["dataset_url"] == ""


def test_modality_follows_evalscopes_category_and_tags():
    modality = _reshape_module().modality
    assert modality("llm", ["Knowledge"]) == "text"
    assert modality("vlm", ["MCQ"]) == "multimodal"
    assert modality("llm", ["MultiModal"]) == "multimodal"
    assert modality("aigc", ["TextToImage"]) == "image"
    assert modality("llm", ["Audio", "QA"]) == "audio"


def test_the_overview_section_is_the_description():
    overview = _reshape_module().overview
    text = "\n## Overview\n\nFirst  line.\nSecond line.\n\n## Task Description\n\n- x"
    assert overview(text) == "First line. Second line."
    assert overview("No sections, just text.") == "No sections, just text."
