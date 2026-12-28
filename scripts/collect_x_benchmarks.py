#!/usr/bin/env python3
"""Run an on-demand X benchmark batch collection (JSONL, CSV, and summary JSON).

Defaults to the zero-cost `free_public` backend (HN Algolia + GitHub Search +
optional Brave Search -> FxTwitter single-post JSON hydration) and also supports
`twitterapi_io`, `socialdata`, `x_api_v2`, `rsshub`, or `brave_fxtwitter`.
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from benchmark_radar.x_posts import collect_x_posts

ROOT = Path(__file__).resolve().parents[1]

EXTENDED_FREE_HN_QUERIES = [
    "x.com benchmark",
    "x.com benchmarks",
    "x.com leaderboard",
    "x.com evals",
    "x.com evaluation",
    "x.com SWE-bench",
    "x.com ARC-AGI",
    "x.com MMLU",
    "x.com GPQA",
    "x.com LiveBench",
    "x.com Arena",
    "x.com lmarena",
    "x.com model card",
    "x.com system card",
    "x.com saturation",
    "x.com contamination",
    "x.com FrontierMath",
    "x.com OSWorld",
    "x.com GAIA",
    "x.com/ArtificialAnlys",
    "x.com/arena",
    "x.com/arcprize",
    "x.com/EpochAIResearch",
    "twitter.com LLM benchmark",
    "twitter.com AI benchmark",
    "twitter.com HumanEval",
    "twitter.com LMSYS",
    "twitter.com chatbot arena",
]

EXTENDED_FREE_GITHUB_QUERIES = [
    '"x.com/" "/status/" benchmark LLM',
    '"x.com/" "/status/" benchmark AI',
    '"x.com/" "/status/" benchmark agent',
    '"x.com/" "/status/" "SWE-bench" OR "ARC-AGI" OR "GPQA"',
    '"x.com/" "/status/" "LiveBench" OR "LMArena" OR "MMLU"',
    '"x.com/" "/status/" "leaderboard" (LLM OR model OR eval)',
    '"x.com/" "/status/" "evals" OR "evaluation suite"',
    '"x.com/" "/status/" "model card" OR "system card"',
    '"x.com/ArtificialAnlys/status/"',
    '"x.com/arena/status/"',
    '"x.com/arcprize/status/"',
    '"x.com/EpochAIResearch/status/"',
]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--config",
        type=Path,
        default=ROOT / "config.yml",
        help="Path to Benchmark Radar config.yml",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        required=True,
        help="Directory where x_benchmarks.jsonl, x_benchmarks.csv, and summary.json are written",
    )
    parser.add_argument(
        "--provider",
        default="auto",
        help=(
            "Provider override: auto, free_public, brave_fxtwitter, "
            "twitterapi_io, socialdata, x_api_v2, rsshub"
        ),
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=1000,
        help="Maximum number of verified X posts to write (default: 1000)",
    )
    parser.add_argument(
        "--lookback-hours",
        type=int,
        default=0,
        help="Lookback window in hours (0 disables the lower date cutoff)",
    )
    parser.add_argument(
        "--cluster",
        action="store_true",
        help="Cluster posts sharing the same exact benchmark artifact URL or long title",
    )
    return parser


def main() -> int:
    args = build_parser().parse_args()
    raw_cfg = yaml.safe_load(args.config.read_text(encoding="utf-8")) or {}
    x_cfg: dict[str, Any] = dict((raw_cfg.get("attention") or {}).get("x") or {})
    x_cfg["provider"] = args.provider
    x_cfg["lookback_hours"] = args.lookback_hours
    if args.lookback_hours <= 0:
        x_cfg.setdefault("hn_pages", 3)
        x_cfg["items_per_query"] = 100
        x_cfg["hn_queries"] = EXTENDED_FREE_HN_QUERIES
        x_cfg["github_queries"] = EXTENDED_FREE_GITHUB_QUERIES

    now = datetime.now(UTC)
    observations, health = collect_x_posts(x_cfg, now, cluster=args.cluster)
    if not health.get("ok"):
        raise SystemExit(f"Collection failed: {health.get('error')}")

    cap = max(1, args.limit) if args.limit > 0 else len(observations)
    selected = observations[:cap]
    overflow = observations[cap:]
    args.output_dir.mkdir(parents=True, exist_ok=True)

    jsonl_path = args.output_dir / "x_benchmarks.jsonl"
    with jsonl_path.open("w", encoding="utf-8") as handle:
        for row in selected:
            safe_line = (
                json.dumps(row, ensure_ascii=False)
                .replace("\u2028", "\\u2028")
                .replace("\u2029", "\\u2029")
            )
            handle.write(safe_line + "\n")

    csv_path = args.output_dir / "x_benchmarks.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "source_id",
                "url",
                "published_at",
                "authors",
                "categories",
                "likes",
                "reposts",
                "replies",
                "primary_artifact_url",
                "title",
                "summary",
            ]
        )
        for row in selected:
            metrics = row.get("metrics") or {}
            writer.writerow(
                [
                    row["source_id"],
                    row["url"],
                    row["published_at"],
                    "; ".join(row.get("authors") or []),
                    ", ".join(row.get("categories") or []),
                    int(metrics.get("likes") or 0),
                    int(metrics.get("reposts") or 0),
                    int(metrics.get("replies") or 0),
                    row.get("primary_artifact_url") or "",
                    row["title"],
                    row["summary"],
                ]
            )

    categories = Counter(cat for row in selected for cat in (row.get("categories") or []))
    summary = {
        "generated_at": now.isoformat(),
        "provider": health.get("provider"),
        "warnings": health.get("error"),
        "total_matched": len(observations),
        "written_count": len(selected),
        "overflow_count": len(overflow),
        "overflow_urls": [row["url"] for row in overflow],
        "with_primary_artifact_url": sum(bool(row.get("primary_artifact_url")) for row in selected),
        "category_counts": dict(categories.most_common()),
    }
    (args.output_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
