"""Reshape the Hugging Face Hub screen into catalog rows (#1849).

`scripts/export_huggingface_hub_stats.py` screens every public dataset on the
Hub and writes data/leaderboard_snapshots/huggingface_hub_stats/datasets.json:
each candidate evaluation set, with the evidence that selected it and only
short facts the Hub publishes. This script reads only that file, so the
catalog CSV can be rebuilt and checked without the network.

WHICH CANDIDATES BECOME RECORDS

IMPORTED_EVIDENCE names the evidence kinds the catalog takes: a dataset its
authors tagged as a benchmark or evaluation set (the Hub's benchmark:official
tag, an eval.yaml file, a benchmark tag, or an evaluation-set tag). The other
candidates (MTEB and BEIR repositories, names that say bench, and cards that
call themselves a benchmark) stay in the screen file with their evidence, so
they can be inspected and imported by adding their kind here. Which kinds to
import is the maintainer's choice on #1849.

A dataset the #1806 export (huggingface_bench) already holds is not written
again: it is already a catalog record from the same Hub facts, and a second
copy would show twice in search. The count is printed.

ONE ROW PER DATASET

Every imported dataset becomes one catalog record keyed by its Hub id
(`huggingface-hub-stats:SWE-bench/SWE-bench_Multimodal`). A dataset another
source also records stays a separate record; joining records is a reviewed
identity decision, never a name match. The columns read as in
scripts/reshape_huggingface_bench.py: the repo name as the name, no card text,
no release date (the Hub records when a repository was created, not when it
was published), and no paper link (the Hub's arXiv tags name every paper a
card cites). The evidence and the creation time stay in extra_json.

    python scripts/reshape_huggingface_hub_stats.py
"""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXPORT = ROOT / "data/leaderboard_snapshots/huggingface_hub_stats/datasets.json"
EARLIER_EXPORT = ROOT / "data/leaderboard_snapshots/huggingface_bench/datasets.json"
OUTPUT_DIR = ROOT / "data/leaderboard_snapshots"
IMPORTED_EVIDENCE = ("official", "eval_yaml", "benchmark_tag", "evaluation_tag")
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
    url = f"https://huggingface.co/datasets/{dataset_id}"
    extra = {
        "hub_id": dataset_id,
        "evidence": dataset["evidence"],
        "likes": dataset["likes"],
        "downloads": dataset["downloads"],
        "gated": dataset.get("gated") or False,
        "license": dataset.get("license") or [],
        "arxiv_tags": list(dataset.get("arxiv") or []),
        "hub_created_at": dataset.get("created_at"),
        "crawled_at": crawled_at,
    }
    canonical = json.dumps(dataset, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return {
        "benchmark_id": dataset_id,
        "name": dataset_id.split("/", 1)[-1],
        "aliases": json.dumps([dataset_id], ensure_ascii=False),
        "description": "",
        "categories": json.dumps(list(dataset.get("task_categories") or []), ensure_ascii=False),
        "modality": modality(list(dataset.get("modalities") or [])),
        "detail_source_url": url,
        "dataset_url": url,
        "extra_json": json.dumps(extra, ensure_ascii=False, sort_keys=True),
        "record_sha256": hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
    }


def earlier_ids(path: Path = EARLIER_EXPORT) -> set[str]:
    """Hub ids the #1806 export already makes catalog records of."""
    document = json.loads(path.read_text(encoding="utf-8"))
    return {item["id"].lower() for item in document["datasets"]}


def reshape(
    export: Path = EXPORT, earlier: Path = EARLIER_EXPORT
) -> tuple[str, list[dict[str, str]], int]:
    """The crawl time, the catalog rows, and how many were already held."""
    document = json.loads(export.read_text(encoding="utf-8"))
    datasets = document["datasets"]
    if len(datasets) != document["dataset_count"]:
        raise SystemExit(f"{export}: {len(datasets)} datasets, header says otherwise")
    held = earlier_ids(earlier)
    crawled_at = document["crawled_at"]
    chosen = [item for item in datasets if item["evidence"] in IMPORTED_EVIDENCE]
    rows = [row(item, crawled_at) for item in chosen if item["id"].lower() not in held]
    return crawled_at, rows, len(chosen) - len(rows)


def output_path(crawled_at: str) -> Path:
    return OUTPUT_DIR / f"huggingface_hub_stats_datasets_{crawled_at[:10]}.csv"


def main() -> None:
    crawled_at, rows, already = reshape()
    output = output_path(crawled_at)
    with output.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    digest = hashlib.sha256(output.read_bytes()).hexdigest()
    print(f"{output.relative_to(ROOT)}: {len(rows)} datasets")
    print(f"  {already} more are already catalog records from huggingface_bench (#1806)")
    print(f"benchmark_sha256: {digest}")


if __name__ == "__main__":
    main()
