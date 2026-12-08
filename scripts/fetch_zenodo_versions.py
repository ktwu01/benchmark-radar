"""Refresh data/zenodo_versions.yml from DataCite (#1367).

Collects every Zenodo record ID from the Zenodo and DataCite records in
data/snapshots, asks DataCite which deposit each one is a version of (its
IsVersionOf relation), and writes the verified links, sorted, with no check
dates: rerunning over the same evidence leaves the file unchanged, so its diff
shows only what is new.

A failed lookup keeps the link the file already has and is listed at the end
as unresolved; rerun to retry it. Snapshots are only read, never rewritten.

    python scripts/fetch_zenodo_versions.py
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from benchmark_radar.http import get_json
from benchmark_radar.snapshots import load_snapshots
from benchmark_radar.zenodo_versions import (
    DATACITE_DOI_URL,
    DEFAULT_ZENODO_VERSIONS_PATH,
    load_zenodo_versions,
    refresh_versions,
    snapshot_record_ids,
    write_zenodo_versions,
)

USER_AGENT = "benchmark-radar/zenodo-versions (+https://github.com/ktwu01/benchmark-radar)"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--snapshots", type=Path, default=Path("data/snapshots"))
    parser.add_argument("--output", type=Path, default=DEFAULT_ZENODO_VERSIONS_PATH)
    parser.add_argument(
        "--delay",
        type=float,
        default=0.1,
        help="seconds between DataCite requests (it allows about 3,000 per 5 minutes)",
    )
    args = parser.parse_args(argv)

    records = snapshot_record_ids(load_snapshots(args.snapshots))
    existing = load_zenodo_versions(args.output)
    done = 0

    def fetch(record: str):
        nonlocal done
        done += 1
        if done % 250 == 0:
            print(f"{done}/{len(records)} looked up", file=sys.stderr)
        time.sleep(args.delay)
        return get_json(
            DATACITE_DOI_URL.format(record=record),
            headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.api+json"},
            attempts=3,
        )

    versions, unresolved = refresh_versions(records, existing, fetch)
    write_zenodo_versions(args.output, versions)
    print(
        f"{len(records)} Zenodo records; {len(versions)} versions linked to a deposit; "
        f"{len(unresolved)} unresolved",
        file=sys.stderr,
    )
    for record in unresolved:
        kept = " (kept the existing link)" if record in existing else ""
        print(f"unresolved: {record}{kept}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
