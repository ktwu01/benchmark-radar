"""Reshape the Hugging Face "bench" dataset export into catalog rows (#1806).

`scripts/export_huggingface_bench_datasets.py` writes
data/leaderboard_snapshots/huggingface_bench/datasets.json: every public
dataset whose name contains "bench", with at least 10 likes, and only short
facts the Hub publishes about it. This script reads only that file, so the
catalog CSV can be rebuilt and checked without the network.

ONE ROW PER DATASET

Every exported dataset becomes one catalog record keyed by its Hub id
(`huggingface-bench:nvidia/ChatRAG-Bench`). A dataset another source also
records stays a separate record; joining records is a reviewed identity
decision, never a name match.

WHAT EACH COLUMN READS

    name            the repo name; the full Hub id is kept as an alias
    description     empty: card text is not copied, and none is written for it
    categories      the Hub's task_categories tags
    modality        the Hub's modality tag when there is one, multimodal when
                    there are several, empty when there is none
    released        not set: the Hub records when a repository was created,
                    and a repository can be created private and made public
                    later, so creation is no evidence of first publication.
                    The creation time stays in extra_json as hub_created_at.
    dataset_url     the dataset's Hub page, also the detail source link

NO PAPER LINK

The Hub's arxiv tags list every paper a card cites, not the dataset's own
paper: zai-org/LongBench carries eleven, the first of them a 2017 paper, and
upstage/dp-bench's only tag is an earlier dataset's. A paper link would join
the record to that paper's catalog record, so no tag becomes one. The tags
stay in extra_json as `arxiv_tags`, for a reviewed join to read.

    python scripts/reshape_huggingface_bench.py
"""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXPORT = ROOT / "data/leaderboard_snapshots/huggingface_bench/datasets.json"
OUTPUT_DIR = ROOT / "data/leaderboard_snapshots"
COLUMNS = (
    "benchmark_id",
    "name",
    "aliases",
    "description",
    "categories",
    "modality",
    "detail_source_url",
    "dataset_url",
    "extra_json",
    "record_sha256",
)


def modality(modalities: list[str]) -> str:
    if len(modalities) == 1:
        return modalities[0]
    return "multimodal" if modalities else ""


def row(dataset: dict, crawled_at: str) -> dict[str, str]:
    dataset_id = dataset["id"]
    repo_name = dataset_id.split("/", 1)[-1]
    name = repo_name
    url = f"https://huggingface.co/datasets/{dataset_id}"
    arxiv = list(dataset.get("arxiv") or [])
    extra = {
        "hub_id": dataset_id,
        "likes": dataset["likes"],
        "downloads": dataset["downloads"],
        "gated": dataset.get("gated") or False,
        "license": dataset.get("license") or [],
        "arxiv_tags": arxiv,
        "hub_created_at": dataset.get("created_at"),
        "crawled_at": crawled_at,
    }
    canonical = json.dumps(dataset, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return {
        "benchmark_id": dataset_id,
        "name": name,
        "aliases": json.dumps([dataset_id], ensure_ascii=False),
        "description": "",
        "categories": json.dumps(list(dataset.get("task_categories") or []), ensure_ascii=False),
        "modality": modality(list(dataset.get("modalities") or [])),
        "detail_source_url": url,
        "dataset_url": url,
        "extra_json": json.dumps(extra, ensure_ascii=False, sort_keys=True),
        "record_sha256": hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
    }


def reshape(export: Path = EXPORT) -> tuple[str, list[dict[str, str]]]:
    document = json.loads(export.read_text(encoding="utf-8"))
    datasets = document["datasets"]
    if len(datasets) != document["dataset_count"]:
        raise SystemExit(f"{export}: {len(datasets)} datasets, header says otherwise")
    crawled_at = document["crawled_at"]
    return crawled_at, [row(dataset, crawled_at) for dataset in datasets]


def output_path(crawled_at: str) -> Path:
    return OUTPUT_DIR / f"huggingface_bench_datasets_{crawled_at[:10]}.csv"


def main() -> None:
    crawled_at, rows = reshape()
    output = output_path(crawled_at)
    with output.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    digest = hashlib.sha256(output.read_bytes()).hexdigest()
    tagged = sum(1 for item in rows if json.loads(item["extra_json"])["arxiv_tags"])
    print(f"{output.relative_to(ROOT)}: {len(rows)} datasets, {tagged} with arXiv tags")
    print(f"benchmark_sha256: {digest}")


if __name__ == "__main__":
    main()
