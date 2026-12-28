"""Export popular Hugging Face datasets with "bench" in their id (#1806).

The daily Hugging Face connector searches the Hub for `benchmark`,
`evaluation`, `leaderboard` and a few phrases, newest change first, and keeps
only repos changed inside the run's lookback window. The Hub's `search`
parameter matches words of the repo id, so a dataset named `-Bench`
(ChatRAG-Bench, UnsafeBench, CBT-Bench) never matches `benchmark`, and a
popular dataset nobody has edited since Radar started watching is never in a
window. Neither depends on how widely the dataset is used.

The Hub's search matches whole words of the id, so even a search for `bench`
returns ChatRAG-Bench and frames-benchmark but not UnsafeBench or
WebExploitBench-v1.2, whose word is "UnsafeBench". This script therefore does
not search: it walks every public dataset, most liked first, down to
MIN_LIKES, and keeps those whose name contains `bench` anywhere, ignoring
case. It writes only short facts the Hub publishes about each repo, never its
card text:

    id, created_at, last_modified, likes, downloads, gated,
    license, arxiv ids, task categories, modalities

to data/leaderboard_snapshots/huggingface_bench/datasets.json, with the query
and the crawl time. `scripts/reshape_huggingface_bench.py` turns that file into
catalog rows offline. Run it again to refresh the snapshot; the comparison it
prints names the datasets the current catalog does not yet hold, which is the
repeatable check the issue asks for.

    python scripts/export_huggingface_bench_datasets.py

Needs network access to huggingface.co. No token: only public, listed repos
are read.
"""

from __future__ import annotations

import json
import re
import sys
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "data/leaderboard_snapshots/huggingface_bench/datasets.json"
CATALOG = ROOT / "data/catalog"
OWN_RECORDS = "huggingface_bench_source_records.jsonl"

API = "https://huggingface.co/api/datasets"
SEARCH = "bench"
MIN_LIKES = 10
PAGE_SIZE = 1000
NEXT_LINK = re.compile(r'<([^>]+)>;\s*rel="next"')


def tag_values(tags: list[str], prefix: str) -> list[str]:
    return sorted({tag.removeprefix(prefix) for tag in tags if tag.startswith(prefix)})


def keep(row: dict) -> dict:
    """The short facts kept for one dataset. Card text is never copied."""
    tags = [str(tag) for tag in row.get("tags") or []]
    license_tags = tag_values(tags, "license:")
    return {
        "id": row["id"],
        "created_at": row.get("createdAt"),
        "last_modified": row.get("lastModified"),
        "likes": int(row.get("likes") or 0),
        "downloads": int(row.get("downloads") or 0),
        "gated": row.get("gated") or False,
        "license": license_tags,
        "arxiv": tag_values(tags, "arxiv:"),
        "task_categories": tag_values(tags, "task_categories:"),
        "modalities": tag_values(tags, "modality:"),
    }


def fetch(url: str) -> tuple[list[dict], str | None]:
    request = urllib.request.Request(url, headers={"User-Agent": "benchmark-radar/1806"})
    with urllib.request.urlopen(request, timeout=60) as response:
        rows = json.load(response)
        link = response.headers.get("Link") or ""
    if not isinstance(rows, list):
        raise SystemExit(f"{url}: the Hub returned a non-array payload")
    match = NEXT_LINK.search(link)
    return rows, match.group(1) if match else None


def export() -> list[dict]:
    query = {"sort": "likes", "direction": -1, "limit": PAGE_SIZE}
    url: str | None = f"{API}?{urlencode(query)}"
    kept: dict[str, dict] = {}
    pages = 0
    while url:
        rows, url = fetch(url)
        pages += 1
        if rows:
            print(f"page {pages}: down to {rows[-1].get('likes')} likes", file=sys.stderr)
        for row in rows:
            if int(row.get("likes") or 0) < MIN_LIKES:
                url = None
                break
            if row.get("private") or row.get("disabled") or not row.get("id"):
                continue
            # The issue asks about the dataset's own name, not its owner's.
            if SEARCH not in str(row["id"]).split("/", 1)[-1].lower():
                continue
            kept[row["id"]] = keep(row)
    return sorted(kept.values(), key=lambda item: (-item["likes"], item["id"].lower()))


def catalog_dataset_ids() -> set[str] | None:
    """Hugging Face datasets the catalog's other sources link, if a build exists.

    Reads the source records `benchmark-radar normalize-catalog` writes, by
    dataset link and by `hf:` id, and leaves out this source's own records so a
    refresh still shows what the rest of the catalog lacks.
    """
    files = [path for path in CATALOG.glob("*_source_records.jsonl") if path.name != OWN_RECORDS]
    if not files:
        return None
    found: set[str] = set()
    for path in files:
        text = path.read_text(encoding="utf-8").lower()
        found.update(re.findall(r"huggingface\.co/datasets/([\w.-]+/[\w.-]+)", text))
        found.update(re.findall(r'"hf:([\w.-]+/[\w.-]+)"', text))
    return found


def main() -> None:
    datasets = export()
    document = {
        "source": "Hugging Face Hub",
        "query": {
            "endpoint": API,
            "sort": "likes",
            "min_likes": MIN_LIKES,
            "name_contains": SEARCH,
        },
        "crawled_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "dataset_count": len(datasets),
        "datasets": datasets,
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(document, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{OUTPUT.relative_to(ROOT)}: {len(datasets)} datasets with {MIN_LIKES}+ likes")
    known = catalog_dataset_ids()
    if known is None:
        print("no data/catalog source records to compare with", file=sys.stderr)
        return
    missing = [item for item in datasets if item["id"].lower() not in known]
    print(f"{len(missing)} of them have no Hugging Face dataset link in the current catalog")
    for item in missing:
        print(f"  {item['likes']:>6}  {item['id']}")


if __name__ == "__main__":
    main()
