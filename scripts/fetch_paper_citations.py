#!/usr/bin/env python3
"""Fetch OpenAlex citation counts for the catalog's arXiv papers (#540).

Reads the normalized source records (run `benchmark-radar normalize-catalog`
first), collects each record's first arXiv paper, asks OpenAlex for the works
whose DOI is that paper's arXiv DOI in batches of 50, and writes
data/catalog/paper_citations.json with the day it was read. A paper OpenAlex
does not return is left out, so its records read as unknown, never as zero.

Needs OPENALEX_API_KEY (free at openalex.org), the same key the daily OpenAlex
connector uses.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from benchmark_radar.http import get_json
from benchmark_radar.paper_citations import DEFAULT_PAPER_CITATIONS_PATH, record_arxiv_id

CATALOG_DIR = Path("data/catalog")
BATCH = 50


def catalog_arxiv_ids(catalog_dir: Path = CATALOG_DIR) -> list[str]:
    ids: set[str] = set()
    for path in sorted(catalog_dir.glob("*_source_records.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip() and (paper := record_arxiv_id(json.loads(line))):
                ids.add(paper)
    return sorted(ids)


def arxiv_doi(paper: str) -> str:
    return f"10.48550/arxiv.{paper}"


def papers_from_works(works: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """OpenAlex works keyed by arXiv id, read from their arXiv DOI."""
    prefix = "https://doi.org/10.48550/arxiv."
    papers: dict[str, dict[str, Any]] = {}
    for work in works:
        doi = str(work.get("doi") or "").lower()
        count = work.get("cited_by_count")
        if not doi.startswith(prefix) or isinstance(count, bool) or not isinstance(count, int):
            continue
        papers[doi[len(prefix) :]] = {
            "cited_by_count": count,
            "openalex": str(work.get("id") or "").rsplit("/", 1)[-1] or None,
        }
    return papers


def fetch(ids: list[str], api_key: str, delay: float = 0.2) -> dict[str, dict[str, Any]]:
    papers: dict[str, dict[str, Any]] = {}
    for start in range(0, len(ids), BATCH):
        batch = ids[start : start + BATCH]
        payload = get_json(
            "https://api.openalex.org/works",
            params={
                "api_key": api_key,
                "filter": "doi:" + "|".join(arxiv_doi(paper) for paper in batch),
                "select": "id,doi,cited_by_count",
                "per_page": BATCH,
            },
        )
        papers.update(papers_from_works(payload.get("results") or []))
        print(f"{min(start + BATCH, len(ids))}/{len(ids)} papers asked, {len(papers)} found")
        time.sleep(delay)
    return papers


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_PAPER_CITATIONS_PATH)
    args = parser.parse_args()
    api_key = os.getenv("OPENALEX_API_KEY", "").strip()
    if not api_key:
        print("OPENALEX_API_KEY is not set", file=sys.stderr)
        return 1
    ids = catalog_arxiv_ids()
    if not ids:
        print(
            "No arXiv papers found; run `benchmark-radar normalize-catalog` first", file=sys.stderr
        )
        return 1
    papers = fetch(ids, api_key)
    document = {
        "schema_version": 1,
        "source": {
            "name": "OpenAlex",
            "field": "cited_by_count",
            "retrieved_on": datetime.now(UTC).date().isoformat(),
            "papers_asked": len(ids),
        },
        "papers": dict(sorted(papers.items())),
    }
    args.output.write_text(
        json.dumps(document, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(f"Wrote {len(papers)} of {len(ids)} papers to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
