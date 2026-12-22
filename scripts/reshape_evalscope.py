"""Reshape EvalScope's exported benchmark registry into the snapshot registry's format.

`scripts/export_evalscope_benchmarks.py` commits EvalScope's registry
(Apache-2.0, modelscope/evalscope) as
data/leaderboard_snapshots/evalscope/benchmarks.json (#360). This script reads
only that file, so the catalog CSV can be rebuilt and checked without
EvalScope or the network.

ONE ROW PER EVALSCOPE BENCHMARK

Every benchmark EvalScope defines becomes one catalog record keyed by its
EvalScope name (`evalscope:logic_vista`). A name another source also records
(MMLU, GSM8K, ScreenSpot-Pro) stays a separate record; joining records is a
reviewed identity decision, never a name match.

Every entry is a record. Those EvalScope itself tags `Custom` (General-MCQ,
General-QA, General-VQA and the rest) are adapters that run a user's own data;
they stay in the catalog as the evaluation tools they are, and say so in their
metadata (`custom_adapter`), so a reader can tell them from a fixed benchmark
without any record being left out.

WHAT EACH COLUMN READS

    name            EvalScope's display name ("LogicVista", "CC-OCR-V2"); its
                    registry key ("logic_vista") is kept as an alias
    description     the Overview section of EvalScope's description, verbatim
                    with whitespace collapsed, or its opening text without one
    categories      EvalScope's tags (Reasoning, MultiModal, Knowledge, ...)
    modality        audio for an Audio-tagged benchmark, image for a text-to-
                    image (aigc) one, multimodal for a vision-language one,
                    otherwise text
    paper_url       EvalScope's paper link when it is a paper: a paper host,
                    or a link straight to a PDF on any host
    repo_url        a GitHub link from the paper or dataset field
    dataset_url     the dataset: a ModelScope id ("evalscope/LogicVista") as
                    its modelscope.cn page, or a Hugging Face dataset URL
    project_url     any other link from those fields
    detail_source_url  the benchmark's metadata file at the tagged commit, so
                    every field can be checked against the source

EvalScope records no release dates and no scores, so the snapshot contributes
catalog records only.

    python scripts/reshape_evalscope.py
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
EXPORT = ROOT / "data/leaderboard_snapshots/evalscope/benchmarks.json"
OUTPUT = ROOT / "data/leaderboard_snapshots/evalscope_benchmarks_2026-12-21.csv"

CUSTOM_TAG = "Custom"
PAPER_HOSTS = frozenset(
    {
        "arxiv.org",
        "aclanthology.org",
        "openreview.net",
        "proceedings.mlr.press",
        "proceedings.neurips.cc",
        "ojs.aaai.org",
        "doi.org",
        "link.springer.com",
    }
)
MODELSCOPE_ID = re.compile(r"[\w.-]+/[\w.-]+")
OVERVIEW = re.compile(r"##\s*Overview\s*\n(.*?)(?=\n##\s|\Z)", re.DOTALL | re.IGNORECASE)
COLUMNS = (
    "benchmark_id",
    "name",
    "aliases",
    "description",
    "categories",
    "modality",
    "detail_source_url",
    "paper_url",
    "repo_url",
    "dataset_url",
    "project_url",
    "extra_json",
    "record_sha256",
)


def links(paper_url: str | None, dataset_id: str | None) -> dict[str, str]:
    """Sort EvalScope's paper link and dataset id into the link columns they are."""
    found = {"paper_url": "", "repo_url": "", "dataset_url": "", "project_url": ""}

    def place(url: str) -> None:
        parts = urlsplit(url)
        host = (parts.hostname or "").removeprefix("www.")
        if host in PAPER_HOSTS or parts.path.lower().endswith(".pdf"):
            found["paper_url"] = found["paper_url"] or url
        elif host == "github.com":
            found["repo_url"] = found["repo_url"] or url
        elif host in ("huggingface.co", "hf.co") and parts.path.startswith("/datasets/"):
            found["dataset_url"] = found["dataset_url"] or url
        else:
            found["project_url"] = found["project_url"] or url

    paper_url = (paper_url or "").strip()
    if paper_url.startswith(("http://", "https://")):
        place(paper_url)
    dataset_id = (dataset_id or "").strip()
    if dataset_id.startswith(("http://", "https://")):
        place(dataset_id)
    elif MODELSCOPE_ID.fullmatch(dataset_id) and not found["dataset_url"]:
        found["dataset_url"] = f"https://modelscope.cn/datasets/{dataset_id}"
    return found


def overview(description: str | None) -> str:
    """The Overview section, or the opening text when there is none."""
    text = description or ""
    match = OVERVIEW.search(text)
    body = match.group(1) if match else re.sub(r"^#+.*$", "", text, flags=re.MULTILINE)
    return " ".join(body.split())


def modality(category: str | None, tags: list[str]) -> str:
    if "Audio" in tags:
        return "audio"
    if category == "aigc":
        return "image"
    if category == "vlm" or "MultiModal" in tags:
        return "multimodal"
    return "text"


def row(benchmark: dict, version: str) -> dict[str, str]:
    key = benchmark["name"]
    name = (benchmark.get("pretty_name") or key).strip()
    tags = list(benchmark.get("tags") or [])
    extra = {
        "evalscope_version": version,
        "evalscope_name": key,
        "category": benchmark.get("category"),
        "metrics": benchmark.get("metrics") or [],
        "subset_count": len(benchmark.get("subset_list") or []),
        "dataset_id": benchmark.get("dataset_id"),
        "custom_adapter": CUSTOM_TAG in tags,
    }
    canonical = json.dumps(benchmark, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return {
        "benchmark_id": key,
        "name": name,
        "aliases": json.dumps([key] if key != name else [], ensure_ascii=False),
        "description": overview(benchmark.get("description")),
        "categories": json.dumps(tags, ensure_ascii=False),
        "modality": modality(benchmark.get("category"), tags),
        "detail_source_url": benchmark["source_url"],
        **links(benchmark.get("paper_url"), benchmark.get("dataset_id")),
        "extra_json": json.dumps(extra, ensure_ascii=False, sort_keys=True),
        "record_sha256": hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
    }


def reshape(export: Path = EXPORT) -> list[dict[str, str]]:
    document = json.loads(export.read_text(encoding="utf-8"))
    benchmarks = document["benchmarks"]
    if len(benchmarks) != document["benchmark_count"]:
        raise SystemExit(f"{export}: {len(benchmarks)} benchmarks, header says otherwise")
    return [row(benchmark, document["version"]) for benchmark in benchmarks]


def main() -> None:
    rows = reshape()
    with OUTPUT.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    digest = hashlib.sha256(OUTPUT.read_bytes()).hexdigest()
    papers = sum(1 for item in rows if item["paper_url"])
    print(f"{OUTPUT.relative_to(ROOT)}: {len(rows)} benchmarks, {papers} with a paper")
    print(f"benchmark_sha256: {digest}")


if __name__ == "__main__":
    main()
