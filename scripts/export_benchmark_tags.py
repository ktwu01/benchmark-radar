#!/usr/bin/env python3
"""Export taxonomy tags for every deduplicated historical benchmark record."""

from __future__ import annotations

import argparse
from pathlib import Path

from benchmark_radar.benchmark_tags import export_tags, write_tags

# Keep the function importable for lightweight tests and maintainer scripts.
__all__ = ["export_tags", "write_tags"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot-dir", type=Path, default=Path("data/snapshots"))
    parser.add_argument("--output", type=Path, default=Path("site/data/benchmark-tags.json"))
    args = parser.parse_args()
    result = write_tags(args.snapshot_dir, args.output)
    print(f"exported {result['record_count']} deduplicated records to {args.output}")


if __name__ == "__main__":
    main()
