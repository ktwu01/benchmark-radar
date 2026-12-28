"""Popular Hugging Face "bench" datasets enter the catalog as committed (#1806).

The committed CSV must be exactly what scripts/reshape_huggingface_bench.py
makes from the committed export, so no row is edited by hand; the registry
entry must pin it; every dataset the issue names must be a record; and a record
keeps only the Hub's short facts, never card text, with no arXiv tag turned
into a paper link.
"""

from __future__ import annotations

import csv
import hashlib
import importlib.util
import json
from pathlib import Path

import yaml

from benchmark_radar.benchmark_axes import (
    assign_benchmark_axes,
    load_axis_lexicon,
)
from benchmark_radar.catalog import normalize_snapshot
from benchmark_radar.leaderboard_snapshots import load_snapshots
from benchmark_radar.query import QueryService

ROOT = Path(__file__).resolve().parents[1]
# No reviewed entries, so the labels alone decide.
REVIEW_SECTIONS = (
    "axes",
    "subject",
    "skill",
    "modality",
    "interaction",
    "same_name",
    "agentic",
    "not_agentic",
)
EXPORT = ROOT / "data/leaderboard_snapshots/huggingface_bench/datasets.json"
CSV = ROOT / "data/leaderboard_snapshots/huggingface_bench_datasets_2026-12-26.csv"
SNAPSHOT_ID = "huggingface_bench_2026-12-26"
ISSUE_DATASETS = (
    "AgentCyberRange/WebExploitBench-v1.2",
    "AgentCyberRange/PostExploitBench",
    "nvidia/ChatRAG-Bench",
    "google/liveav-bench",
    "facebook/collaborative_agent_bench",
    "Psychotherapy-LLM/CBT-Bench",
    "yiting/UnsafeBench",
    "nebius/SWE-bench-extra",
)


def _module(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / f"scripts/{name}.py")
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
    reshape = _module("reshape_huggingface_bench")
    crawled_at, rows = reshape.reshape(EXPORT)
    assert reshape.output_path(crawled_at) == CSV
    with CSV.open(encoding="utf-8", newline="") as handle:
        assert list(csv.DictReader(handle)) == rows


def test_the_registry_pins_the_csv_and_its_count():
    registry = yaml.safe_load((ROOT / "data/leaderboard_snapshots.yml").read_text())
    (entry,) = [item for item in registry["snapshots"] if item["id"] == SNAPSHOT_ID]
    assert entry["benchmark_file"] == f"leaderboard_snapshots/{CSV.name}"
    assert entry["benchmark_sha256"] == hashlib.sha256(CSV.read_bytes()).hexdigest()
    assert entry["benchmark_count"] == _export()["dataset_count"]
    assert entry["crawled_at"] == _export()["crawled_at"]


def test_the_export_holds_what_its_query_says():
    document = _export()
    query = document["query"]
    datasets = document["datasets"]
    assert len(datasets) == document["dataset_count"]
    assert len({item["id"] for item in datasets}) == len(datasets)
    for item in datasets:
        assert item["likes"] >= query["min_likes"]
        assert query["name_contains"] in item["id"].split("/", 1)[1].lower()
    likes = [item["likes"] for item in datasets]
    assert likes == sorted(likes, reverse=True)


def test_every_dataset_the_issue_names_is_a_record():
    records = _records()
    for dataset_id in ISSUE_DATASETS:
        record = records[dataset_id]
        url = f"https://huggingface.co/datasets/{dataset_id}"
        assert record["provenance"]["source_url"] == url
        artifact = {"kind": "dataset", "url": url, "id": f"hf:{dataset_id.lower()}"}
        assert artifact in record["artifacts"]


def test_one_word_names_no_hub_search_returns_are_records():
    # The Hub's search matches words of the id; "bench" is not a word of these.
    records = _records()
    for dataset_id in ("yiting/UnsafeBench", "AgentCyberRange/WebExploitBench-v1.2"):
        assert records[dataset_id]["name"] == dataset_id.split("/", 1)[1]


def test_records_keep_short_facts_and_no_card_text_or_paper_link():
    with CSV.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert "paper_url" not in rows[0]
    assert all(row["description"] == "" for row in rows)
    longbench = next(row for row in rows if row["benchmark_id"] == "zai-org/LongBench")
    extra = json.loads(longbench["extra_json"])
    assert len(extra["arxiv_tags"]) == 11
    assert extra["likes"] == 193
    # Repository creation is not first publication (a repository can be made
    # public later), so it is kept as a fact and no release date is set.
    assert "released" not in longbench
    assert extra["hub_created_at"] == "2023-07-29T14:33:21.000Z"


def test_a_record_with_no_release_date_is_still_found():
    record = _records()["zai-org/LongBench"]
    assert not record.get("released")
    assert record["name"] == "LongBench"
    index = ROOT / "site/data/benchmark-index.json"
    if index.exists():
        found = QueryService().search("LongBench", scope="catalog", limit=50)
        keys = [item["key"] for item in found["results"]]
        assert record["key"] in keys


def test_a_generation_task_takes_its_modality_from_what_the_model_reads():
    # Modality is the input (hf_dataset.py: "what the model reads"), so a
    # text-to-video benchmark reads text and an image-to-video one an image.
    records = _records()
    picked = [records["tencent/Hy-Nomas-Bench"], records["HiDream-ai/ReCo-Bench"]]
    assert "text-to-video" in picked[0]["categories"]
    assert "image-to-video" in picked[1]["categories"]
    reviews = {name: {} for name in REVIEW_SECTIONS}
    assigned, _ = assign_benchmark_axes(picked, load_axis_lexicon(), reviews)
    assert assigned[picked[0]["key"]]["axes"]["modality"] == "text"
    assert assigned[picked[1]["key"]]["axes"]["modality"] == "image"


def test_modality_follows_the_hub_tags():
    modality = _module("reshape_huggingface_bench").modality
    assert modality(["text"]) == "text"
    assert modality(["image", "text"]) == "multimodal"
    assert modality([]) == ""


def test_the_export_walks_by_likes_and_keeps_names_containing_bench():
    exporter = _module("export_huggingface_bench_datasets")
    pages = {
        "first": (
            [
                {"id": "AgentCyberRange/WebExploitBench-v1.2", "likes": 305},
                {"id": "bench-org/notes", "likes": 200},
                {"id": "x/Private-Bench", "likes": 150, "private": True},
            ],
            "second",
        ),
        "second": (
            [{"id": "yiting/UnsafeBench", "likes": 48}, {"id": "a/tiny-bench", "likes": 9}],
            "third",
        ),
        "third": ([{"id": "never/fetched-bench", "likes": 100}], None),
    }
    fetched = []

    def fetch(url: str):
        key = "first" if url.startswith(exporter.API) else url
        fetched.append(key)
        return pages[key]

    exporter.fetch = fetch
    kept = [item["id"] for item in exporter.export()]
    assert kept == ["AgentCyberRange/WebExploitBench-v1.2", "yiting/UnsafeBench"]
    # The walk stops at the first dataset under the like threshold.
    assert fetched == ["first", "second"]
