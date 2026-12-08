"""Refresh data/zenodo_versions.yml from DataCite (#1367).

Collects every Zenodo record ID from the Zenodo and DataCite records in
data/snapshots, asks DataCite which deposit each one is a version of (its
IsVersionOf relation), and writes the verified links, sorted, with no check
dates: rerunning over the same evidence leaves the file unchanged, so its diff
shows only what is new.

Records are asked for 100 at a time through DataCite's search; a record a
search does not return is then looked up on its own, at DataCite and, if
DataCite has no record for it, in Zenodo's own record API. A failed lookup keeps the
link the file already has and is listed at the end as unresolved; rerun to
retry it. Snapshots are only read, never rewritten.

    python scripts/fetch_zenodo_versions.py
    python scripts/fetch_zenodo_versions.py --workers 2 --delay 0.3  # gentler
"""

from __future__ import annotations

import argparse
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from benchmark_radar.http import get_json
from benchmark_radar.snapshots import load_snapshots
from benchmark_radar.zenodo_versions import (
    BATCH_SIZE,
    DATACITE_DOI_URL,
    DATACITE_SEARCH_URL,
    DEFAULT_ZENODO_VERSIONS_PATH,
    ZENODO_RECORD_URL,
    batch_query,
    load_zenodo_versions,
    refresh_versions,
    snapshot_record_ids,
    split_batch,
    write_zenodo_versions,
    zenodo_answer,
)

USER_AGENT = "benchmark-radar/zenodo-versions (+https://github.com/ktwu01/benchmark-radar)"
HEADERS = {"User-Agent": USER_AGENT, "Accept": "application/vnd.api+json"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--snapshots", type=Path, default=Path("data/snapshots"))
    parser.add_argument("--output", type=Path, default=DEFAULT_ZENODO_VERSIONS_PATH)
    parser.add_argument(
        "--delay",
        type=float,
        default=0.1,
        help="seconds each worker waits between requests",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=6,
        help="requests in flight at once; DataCite allows about 3,000 per 5 minutes",
    )
    args = parser.parse_args(argv)

    records = snapshot_record_ids(load_snapshots(args.snapshots))
    existing = load_zenodo_versions(args.output)
    # One search per 100 records answers most of them in a few dozen requests.
    answers: dict[str, object] = {}
    batches = [records[start : start + BATCH_SIZE] for start in range(0, len(records), BATCH_SIZE)]
    for number, batch in enumerate(batches, 1):
        time.sleep(args.delay)
        try:
            reply = get_json(DATACITE_SEARCH_URL, params=batch_query(batch), headers=HEADERS)
            asked = set(batch)
            found = {
                record: answer for record, answer in split_batch(reply).items() if record in asked
            }
        except Exception as error:  # noqa: BLE001 - its records are looked up one by one
            print(f"batch {number}/{len(batches)} failed: {error}", file=sys.stderr)
            continue
        answers.update(found)
        print(
            f"batch {number}/{len(batches)}: {len(found)} of {len(batch)} found",
            file=sys.stderr,
        )

    # A record no search returned is looked up on its own, so a search that
    # misses records never drops or invents a link.
    missing = [record for record in records if record not in answers]
    print(f"{len(missing)} records to look up one at a time", file=sys.stderr)
    done = 0
    lock = threading.Lock()

    def lookup(record: str):
        nonlocal done
        time.sleep(args.delay)
        try:
            answer = get_json(DATACITE_DOI_URL.format(record=record), headers=HEADERS, attempts=3)
        except Exception:  # noqa: BLE001 - Zenodo's own record is asked next
            try:
                payload = get_json(
                    ZENODO_RECORD_URL.format(record=record),
                    headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
                    attempts=3,
                )
                answer = zenodo_answer(payload, record)
            except Exception as error:  # noqa: BLE001 - reported as unresolved below
                answer = error
        with lock:
            done += 1
            if done % 250 == 0:
                print(f"{done}/{len(missing)} looked up", file=sys.stderr)
        return answer

    # Lookups run in parallel; the map is still built in record order, so the
    # output does not depend on which answer arrived first.
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        answers.update(zip(missing, pool.map(lookup, missing), strict=True))

    def fetch(record: str):
        answer = answers[record]
        if isinstance(answer, Exception):
            raise answer
        return answer

    versions, unresolved = refresh_versions(records, existing, fetch)
    write_zenodo_versions(args.output, versions, unresolved)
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
