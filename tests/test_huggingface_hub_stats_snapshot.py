"""Hub datasets tagged as benchmarks enter the catalog as committed (#1849).

The committed CSV must be exactly what scripts/reshape_huggingface_hub_stats.py
makes from the committed screen, so no row is edited by hand; the registry
entry must pin it; the screen keeps every candidate with its evidence, not only
the imported ones; and a record keeps only the Hub's short facts, never card
text. The screening rules are checked on names the issue's data showed.
"""

from __future__ import annotations

import csv
import hashlib
import importlib.util
import json
from pathlib import Path

import pytest
import yaml

from benchmark_radar.catalog import normalize_snapshot
from benchmark_radar.leaderboard_snapshots import load_snapshots

ROOT = Path(__file__).resolve().parents[1]
EXPORT = ROOT / "data/leaderboard_snapshots/huggingface_hub_stats/datasets.json"
CSV = ROOT / "data/leaderboard_snapshots/huggingface_hub_stats_datasets_2026-12-29.csv"
SNAPSHOT_ID = "huggingface_hub_stats_2026-12-29"
REVISION = "6fb8ff20e2ebf3a96fc291f88c7e9b00de1d3c38"


def _module(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / f"scripts/{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _export() -> dict:
    return json.loads(EXPORT.read_text(encoding="utf-8"))


def _entry() -> dict:
    (entry,) = [
        item
        for item in yaml.safe_load(
            (ROOT / "data/leaderboard_snapshots.yml").read_text(encoding="utf-8")
        )["snapshots"]
        if item["id"] == SNAPSHOT_ID
    ]
    return entry


def test_the_csv_is_exactly_the_reshape_of_the_committed_screen():
    reshape = _module("reshape_huggingface_hub_stats")
    crawled_at, rows, already = reshape.reshape(EXPORT)
    with CSV.open(encoding="utf-8", newline="") as handle:
        assert list(csv.DictReader(handle)) == rows
    assert reshape.output_path(crawled_at) == CSV
    tagged = [
        item for item in _export()["datasets"] if item["evidence"] in reshape.IMPORTED_EVIDENCE
    ]
    # Every tagged candidate is a record here or already one from #1806.
    assert len(rows) + already == len(tagged)


def test_the_registry_pins_the_csv_and_the_hub_stats_commit():
    entry = _entry()
    assert entry["benchmark_sha256"] == hashlib.sha256(CSV.read_bytes()).hexdigest()
    with CSV.open(encoding="utf-8", newline="") as handle:
        assert entry["benchmark_count"] == sum(1 for _ in csv.DictReader(handle))
    assert REVISION in entry["source_url"]
    export = _export()
    assert export["base_table"]["revision"] == REVISION
    assert export["dataset_count"] == len(export["datasets"])


def test_the_screen_keeps_every_candidate_with_its_evidence():
    export = _export()
    exporter = _module("export_huggingface_hub_stats")
    kinds = {item["evidence"] for item in export["datasets"]}
    assert kinds <= set(exporter.EVIDENCE)
    # Candidates the catalog does not import yet stay inspectable here.
    assert {"name", "card_statement", "suite", "run_output"} <= kinds
    assert set(export["evidence"]) == set(exporter.EVIDENCE)


def test_no_record_carries_card_text_or_a_paper_link():
    (snapshot,) = [
        item
        for item in load_snapshots(ROOT / "data/leaderboard_snapshots.yml")["snapshots"]
        if item["id"] == SNAPSHOT_ID
    ]
    kept = {
        "id",
        "created_at",
        "likes",
        "downloads",
        "gated",
        "license",
        "arxiv",
        "task_categories",
        "modalities",
        "evidence",
    }
    assert all(set(item) <= kept for item in _export()["datasets"])
    records = normalize_snapshot(snapshot)["source_records"]
    assert len(records) == _entry()["benchmark_count"]
    for record in records[:200]:
        assert not record.get("description") or not any(record["description"].values())
        assert "arxiv.org" not in json.dumps(record.get("links") or {})


@pytest.mark.parametrize(
    ("dataset_id", "tags", "description", "expected"),
    [
        ("SWE-bench/SWE-bench_Multimodal", ["benchmark:official"], "", "official"),
        ("Formian/ocra-v2.1", ["benchmark:eval-yaml"], "", "eval_yaml"),
        ("a/anything", ["benchmark"], "", "benchmark_tag"),
        ("RepoNeedle/RepoNeedle-Bench", ["evaluation-dataset"], "", "evaluation_tag"),
        ("mteb/arguana-pl", [], "", "suite"),
        ("epfl-dlab/JSONSchemaBench", [], "", "name"),
        ("a/flood-set", [], "This dataset is a benchmark for flood mapping.", "card_statement"),
        ("a/my-workbench", [], "", None),
        ("a/cats", [], "Pictures of cats.", None),
        # One model's run on a benchmark is kept, flagged, not dropped.
        (
            "DCAgent2/swebench_verified_random_100_folders_Qwen3_32B_20260501_175857",
            [],
            "",
            "run_output",
        ),
        ("Ayush-Singh/RM-Bench-chat-Meta-Llama-3-8B-Instruct-yesno", [], "", "run_output"),
        (
            "DCAgent2/DCAgent2_swebench-verified-random-100-folders_nl2bash_Q0bd72d6c",
            [],
            "",
            "run_output",
        ),
        ("a/SomeBench-results", [], "", "run_output"),
        # Without a sign of a benchmark, a run is not a candidate at all.
        ("a/MMLU-results", [], "", None),
        ("a/x", ["eval-run"], "", None),
        # Generation benchmarks are benchmarks (Codex on #1871).
        ("Rapidata/Face_Generation_Benchmark", [], "", "name"),
        ("Rapidata/Face_Generation_Benchmark", ["evaluation-dataset"], "", "evaluation_tag"),
        (
            "a/judged",
            [],
            "Human responses for evaluating 12 image-generation models. A benchmark for faces.",
            "card_statement",
        ),
        # A benchmark tag is the authors' own word and outranks a run-like name.
        ("a/livecodebench-qwen2-7b", ["benchmark"], "", "benchmark_tag"),
    ],
)
def test_screening_evidence(dataset_id, tags, description, expected):
    exporter = _module("export_huggingface_hub_stats")
    assert exporter.evidence(dataset_id, tags, description) == expected


def test_the_screen_file_is_one_dataset_per_line_and_round_trips():
    exporter = _module("export_huggingface_hub_stats")
    text = EXPORT.read_text(encoding="utf-8")
    assert exporter.dump(json.loads(text)) == text
