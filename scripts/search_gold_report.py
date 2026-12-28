#!/usr/bin/env python3
"""Print where established benchmarks rank in one-word domain searches (#1545).

Run after `benchmark-radar normalize-catalog`. Prints a Markdown table by
default, or the full report with --json. This is a measurement, not a gate: it
always exits 0, so a pull request that changes ranking can paste the table
before and after.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from benchmark_radar.query import QueryPaths, QueryService
from benchmark_radar.search_gold import load_gold, markdown_table, rank_report

DEFAULT_GOLD = Path("tests/fixtures/search_gold.yml")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gold", type=Path, default=DEFAULT_GOLD)
    parser.add_argument("--index", type=Path, default=Path("site/data/benchmark-index.json"))
    parser.add_argument("--shards", type=Path, default=Path("site/data/benchmarks"))
    parser.add_argument("--snapshots", type=Path, default=Path("data/snapshots"))
    parser.add_argument("--json", action="store_true", help="print the full report as JSON")
    args = parser.parse_args()
    service = QueryService(
        QueryPaths(index=args.index, shards=args.shards, snapshots=args.snapshots)
    )
    report = rank_report(service, load_gold(args.gold))
    print(json.dumps(report, indent=2) if args.json else markdown_table(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
