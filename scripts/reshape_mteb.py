"""Reshape MTEB's exported benchmark registry into the snapshot registry's format.

`scripts/export_mteb_benchmarks.py` commits MTEB's registry (Apache-2.0,
embeddings-benchmark/mteb) as data/leaderboard_snapshots/mteb/benchmarks.json
(#810). This script reads only that file, so the catalog CSV can be rebuilt
and checked without the `mteb` package or the network.

ONE ROW PER MTEB BENCHMARK

Every benchmark MTEB defines becomes one catalog record keyed by MTEB's own
name (`mteb:MTEB(eng, v2)`, `mteb:BEIR`). A benchmark MTEB has superseded
(MTEB(eng, v1) by MTEB(eng, v2)) stays a record of its own and says so in its
metadata: older results were reported on it. A name another source also
records (BRIGHT, MIEB, MTEB) stays a separate record; joining records is a
reviewed identity decision, never a name match.

WHAT EACH COLUMN READS

    name            MTEB's registry name ("MTEB(eng, v2)", "ViDoRe(v3)"); the
                    short label its leaderboard menu shows ("English") is kept
                    as an alias, since alone it does not name a benchmark
    description     MTEB's description, verbatim
    categories      the task types MTEB lists for the benchmark's tasks
                    (Retrieval, Classification, ...)
    modality        the one modality all its tasks share (text, image, audio,
                    video), or multimodal when they mix
    paper_url       MTEB's reference when it is a paper; otherwise the one
                    paper link the citation's url fields give, or failing
                    that the one arXiv paper it names, if exactly one
    repo_url        the reference when it is a GitHub repository
    dataset_url     the reference when it is a Hugging Face dataset
    project_url     any other reference (a project or leaderboard page)
    detail_source_url  the line that defines the benchmark in MTEB's tagged
                    commit, so every field can be checked against the source

MTEB records no release date, so none is published. MTEB's registry carries
no scores, so the snapshot contributes catalog records only.

    python scripts/reshape_mteb.py
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
EXPORT = ROOT / "data/leaderboard_snapshots/mteb/benchmarks.json"
OUTPUT = ROOT / "data/leaderboard_snapshots/mteb_benchmarks_2026-12-19.csv"

PAPER_HOSTS = frozenset(
    {
        "arxiv.org",
        "aclanthology.org",
        "openreview.net",
        "proceedings.mlr.press",
        "doi.org",
        "link.springer.com",
    }
)
CITED_URL = re.compile(r"\burl\s*=\s*\{([^}\s]+)\}", re.IGNORECASE)
CITED_ARXIV = re.compile(
    r"(?:eprint\s*=\s*\{|arXiv:\s*|arxiv\.org/(?:abs|pdf)/)(\d{4}\.\d{4,5})", re.IGNORECASE
)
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


def links(reference: str | None, citation: str | None) -> dict[str, str]:
    """Sort MTEB's reference into the link column it is, plus a cited paper."""
    found = {"paper_url": "", "repo_url": "", "dataset_url": "", "project_url": ""}
    reference = (reference or "").strip()
    if reference:
        parts = urlsplit(reference)
        host = (parts.hostname or "").removeprefix("www.")
        if host in PAPER_HOSTS:
            found["paper_url"] = reference
        elif host == "github.com":
            found["repo_url"] = reference
        elif host == "huggingface.co" and parts.path.startswith("/datasets/"):
            found["dataset_url"] = reference
        else:
            found["project_url"] = reference
    if not found["paper_url"]:
        papers = sorted(
            {
                url
                for url in CITED_URL.findall(citation or "")
                if (urlsplit(url).hostname or "").removeprefix("www.") in PAPER_HOSTS
            }
        )
        if len(papers) == 1:
            found["paper_url"] = papers[0]
    if not found["paper_url"]:
        cited = sorted(set(CITED_ARXIV.findall(citation or "")))
        if len(cited) == 1:
            found["paper_url"] = f"https://arxiv.org/abs/{cited[0]}"
    return found


def modality(modalities: list[str]) -> str:
    """The catalog's one modality value: the tasks' only modality, or multimodal."""
    if not modalities:
        return ""
    return modalities[0] if len(modalities) == 1 else "multimodal"


def row(benchmark: dict, version: str) -> dict[str, str]:
    name = benchmark["name"].strip()
    display = (benchmark.get("display_name") or "").strip()
    aliases = [display] if display and display != name else []
    aliases += [alias for alias in benchmark.get("aliases") or [] if alias not in aliases]
    tasks = benchmark.get("tasks") or []
    task_types = sorted({task["type"] for task in tasks if task.get("type")})
    modalities = sorted({modality for task in tasks for modality in task.get("modalities") or []})
    extra = {
        "mteb_version": version,
        "task_count": len(tasks),
        "task_types": task_types,
        "modalities": modalities,
        "benchmark_version": benchmark.get("version"),
        "superseded_by": benchmark.get("superseded_by"),
    }
    canonical = json.dumps(benchmark, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return {
        "benchmark_id": benchmark["name"],
        "name": name,
        "aliases": json.dumps(aliases, ensure_ascii=False),
        "description": " ".join((benchmark.get("description") or "").split()),
        "categories": json.dumps(task_types),
        "modality": modality(modalities),
        "detail_source_url": benchmark["definition_url"],
        **links(benchmark.get("reference"), benchmark.get("citation")),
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
