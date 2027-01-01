#!/usr/bin/env python3
"""Fetch citation counts for the catalog's arXiv papers from Semantic Scholar (#540).

Reads the normalized source records (run `benchmark-radar normalize-catalog`
first), collects each record's first arXiv paper, and asks Semantic Scholar's
paper batch endpoint for `ARXIV:<id>` in batches of 100. The answer lists one
entry per id asked, in order, and null for a paper it does not know, so each
count is tied to the id that was asked. Writes
data/catalog/paper_citations.json with the day it was read. A paper the source
does not return is left out, so its records read as unknown, never as zero.

SEMANTIC_SCHOLAR_API_KEY is optional, as for the daily Semantic Scholar
connector; without it the requests are spaced out to stay inside the shared
rate limit.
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

from benchmark_radar.http import post_json
from benchmark_radar.paper_citations import DEFAULT_PAPER_CITATIONS_PATH, record_arxiv_id

CATALOG_DIR = Path("data/catalog")
BATCH = 100
URL = "https://api.semanticscholar.org/graph/v1/paper/batch?fields=citationCount"


def catalog_arxiv_ids(catalog_dir: Path = CATALOG_DIR) -> list[str]:
    ids: set[str] = set()
    for path in sorted(catalog_dir.glob("*_source_records.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip() and (paper := record_arxiv_id(json.loads(line))):
                ids.add(paper)
    return sorted(ids)


def papers_from_batch(asked: list[str], answer: list[Any]) -> dict[str, dict[str, Any]]:
    """Counts keyed by the arXiv id asked; the answer is aligned with the ids."""
    if not isinstance(answer, list) or len(answer) != len(asked):
        raise ValueError("Semantic Scholar's batch answer does not match the ids asked")
    papers: dict[str, dict[str, Any]] = {}
    for paper, entry in zip(asked, answer, strict=True):
        count = (entry or {}).get("citationCount")
        # bool is an int in Python, so a stray true is no count.
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            continue
        papers[paper] = {"cited_by_count": count, "source_id": (entry or {}).get("paperId")}
    return papers


def fetch(ids: list[str], api_key: str) -> dict[str, dict[str, Any]]:
    headers = {"x-api-key": api_key} if api_key else {}
    delay = 1.1 if api_key else 3.0
    papers: dict[str, dict[str, Any]] = {}
    for start in range(0, len(ids), BATCH):
        batch = ids[start : start + BATCH]
        answer = post_json(
            URL,
            {"ids": [f"ARXIV:{paper}" for paper in batch]},
            headers=headers,
            attempts=4,
            timeout=60,
        )
        papers.update(papers_from_batch(batch, answer))
        print(f"{min(start + BATCH, len(ids))}/{len(ids)} papers asked, {len(papers)} found")
        time.sleep(delay)
    return papers


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_PAPER_CITATIONS_PATH)
    args = parser.parse_args()
    ids = catalog_arxiv_ids()
    if not ids:
        print(
            "No arXiv papers found; run `benchmark-radar normalize-catalog` first", file=sys.stderr
        )
        return 1
    papers = fetch(ids, os.getenv("SEMANTIC_SCHOLAR_API_KEY", "").strip())
    document = {
        "schema_version": 1,
        "source": {
            "name": "Semantic Scholar",
            "field": "citationCount",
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
