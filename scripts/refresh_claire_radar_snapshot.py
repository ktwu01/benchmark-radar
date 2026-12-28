#!/usr/bin/env python3
"""Refresh the registered Claire Radar snapshot from a newer upstream export (#1661).

Exports Claire1217/benchmark-radar's ``data/benchmarks.json`` at one upstream
commit with ``--carry-forward`` against the registered CSV, so a record the
upstream rolling window no longer lists stays in the catalog byte for byte.
Then it rewrites that snapshot's entry in ``data/leaderboard_snapshots.yml``:
id, crawl time, description, file, hash, count and carried-forward cohorts.
Every other line of the registry is left as it was, and the rewritten file is
parsed back and compared field by field before anything is written.

When the export matches the registered file byte for byte and no record moves
between carried-forward cohorts, nothing is written.

    python scripts/refresh_claire_radar_snapshot.py benchmarks.json \\
        --commit <upstream sha> --crawled-at <upstream commit time>

Run ``python scripts/sync_benchmark_slugs.py`` afterwards to freeze slugs for
new records.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import sys
import textwrap
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import export_claire_radar_snapshot as exporter  # noqa: E402

REGISTRY = Path("data/leaderboard_snapshots.yml")
ADAPTER = "claire_radar_v1"
UPSTREAM = "Claire1217/benchmark-radar"
_COMMIT = re.compile(r"[0-9a-f]{40}")
_CRAWLED_AT = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")


def _read_rows(path: Path) -> list[dict[str, str]]:
    csv.field_size_limit(1 << 30)
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _csv_bytes(rows: list[dict[str, str]]) -> bytes:
    """The bytes export_claire_radar_snapshot.py writes for these rows."""
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=exporter.FIELDS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8")


def _description(commit: str, upstream_count: int, carried_count: int) -> str:
    return (
        f"Immutable export of the complete {UPSTREAM} corpus at upstream "
        f"commit {commit} (data/benchmarks.json, {upstream_count:,} records), plus the "
        f"{carried_count:,} records of earlier exports that the upstream rolling window "
        "no longer lists, carried forward byte for byte by "
        "scripts/export_claire_radar_snapshot.py --carry-forward. The original object "
        "is embedded and hashed in each row. Review and display states remain "
        "record-level provenance: accepted, deferred, excluded and unreviewed records "
        "all remain inspectable. Exact source ids are retained; similar names are not "
        "merged."
    )


def _block_end(lines: list[str], start: int, indent: int) -> int:
    """The first line after ``start`` that is not blank and not indented past ``indent``."""
    end = start + 1
    while end < len(lines):
        line = lines[end]
        if line.strip() and len(line) - len(line.lstrip(" ")) <= indent:
            break
        end += 1
    # Blank lines before the next key belong to the gap, not to this value.
    while end > start + 1 and not lines[end - 1].strip():
        end -= 1
    return end


def _key_line(lines: list[str], key: str, indent: int) -> int:
    prefix = " " * indent + key + ":"
    found = [index for index, line in enumerate(lines) if line.startswith(prefix)]
    if len(found) != 1:
        raise ValueError(f"expected one {key!r} line in the Claire Radar entry, found {len(found)}")
    return found[0]


def _rewrite_entry(text: str, old_id: str, values: dict[str, Any]) -> str:
    """Rewrite the Claire Radar entry's refreshed fields, keeping every other line."""
    lines = text.split("\n")
    start = lines.index(f"  - id: {old_id}")
    end = _block_end(lines, start, 2)
    entry = lines[start:end]

    entry[0] = f"  - id: {values['id']}"
    for key in ("crawled_at", "benchmark_file", "benchmark_sha256", "benchmark_count"):
        index = _key_line(entry, key, 4)
        value = values[key]
        entry[index] = f"    {key}: " + (json.dumps(value) if key == "crawled_at" else str(value))

    index = _key_line(entry, "description", 4)
    folded = textwrap.wrap(values["description"], width=74)
    entry[index : _block_end(entry, index, 4)] = ["    description: >-"] + [
        f"      {line}" for line in folded
    ]

    index = _key_line(entry, "carried_forward", 6)
    # Once every carried record is listed upstream again, the list is empty;
    # a bare key would read back as null.
    cohorts = [
        "      carried_forward:" if values["carried_forward"] else "      carried_forward: []"
    ]
    for cohort in values["carried_forward"]:
        cohorts += [
            f"        - from_snapshot: {cohort['from_snapshot']}",
            f"          crawled_at: {json.dumps(cohort['crawled_at'])}",
            "          benchmark_ids:",
            *(f"            - {json.dumps(source_id)}" for source_id in cohort["benchmark_ids"]),
        ]
    entry[index : _block_end(entry, index, 6)] = cohorts

    return "\n".join(lines[:start] + entry + lines[end:])


def refresh(
    document: dict[str, Any],
    *,
    commit: str,
    crawled_at: str,
    registry: Path = REGISTRY,
) -> dict[str, Any] | None:
    """Write the refreshed snapshot and registry entry; None when nothing changed."""
    if not _COMMIT.fullmatch(commit):
        raise ValueError(f"--commit must be a full 40-character sha, got {commit!r}")
    if not _CRAWLED_AT.fullmatch(crawled_at):
        raise ValueError(f"--crawled-at must look like 2026-12-20T16:09:55Z, got {crawled_at!r}")
    datetime.fromisoformat(crawled_at.replace("Z", "+00:00"))

    text = registry.read_text(encoding="utf-8")
    snapshots = yaml.safe_load(text)["snapshots"]
    entries = [entry for entry in snapshots if entry.get("catalog_adapter") == ADAPTER]
    if len(entries) != 1:
        raise ValueError(f"expected one {ADAPTER} snapshot in {registry}, found {len(entries)}")
    entry = entries[0]
    if crawled_at < entry["crawled_at"]:
        raise ValueError(
            f"upstream commit time {crawled_at} is older than the registered "
            f"crawl {entry['crawled_at']}"
        )

    data_dir = registry.parent
    old_file = data_dir / entry["benchmark_file"]
    # Carry-forward copies rows from this file, so it must be the file the
    # registry certifies; a truncated copy would otherwise lose records.
    if hashlib.sha256(old_file.read_bytes()).hexdigest() != entry["benchmark_sha256"]:
        raise ValueError(f"{old_file} does not match its registered benchmark_sha256")
    previous = _read_rows(old_file)
    if len(previous) != entry["benchmark_count"]:
        raise ValueError(
            f"{old_file} has {len(previous)} rows; the registry declares {entry['benchmark_count']}"
        )
    exported = exporter.export_rows(document)
    upstream_ids = {row["benchmark_id"] for row in exported}
    rows = exporter.carry_forward(exported, previous)
    payload = _csv_bytes(rows)
    digest = hashlib.sha256(payload).hexdigest()

    carried_ids = {row["benchmark_id"] for row in rows} - upstream_ids
    options = entry.get("adapter_options") or {}
    registered_cohorts = options.get("carried_forward") or []
    already_carried = {
        source_id for cohort in registered_cohorts for source_id in cohort["benchmark_ids"]
    }
    cohorts = exporter.update_cohorts(
        registered_cohorts,
        upstream_ids,
        carried_ids,
        from_snapshot=entry["id"],
        crawled_at=entry["crawled_at"],
    )
    # A record that only drops out of upstream, or only comes back, leaves
    # every row byte for byte the same, yet its crawl time changes.
    if digest == entry["benchmark_sha256"] and cohorts == registered_cohorts:
        return None
    day = crawled_at[:10]
    values = {
        "id": f"claire_radar_{day}",
        "crawled_at": crawled_at,
        "description": _description(commit, len(upstream_ids), len(carried_ids)),
        "benchmark_file": f"leaderboard_snapshots/claire_radar_benchmarks_{day}.csv",
        "benchmark_sha256": digest,
        "benchmark_count": len(rows),
        "carried_forward": cohorts,
    }
    new_text = _rewrite_entry(text, entry["id"], values)

    # The text edit must change exactly the refreshed fields and nothing else.
    expected = [
        {
            **item,
            **{key: value for key, value in values.items() if key != "carried_forward"},
            "adapter_options": {**options, "carried_forward": cohorts},
        }
        if item is entry
        else item
        for item in snapshots
    ]
    if yaml.safe_load(new_text)["snapshots"] != expected:
        raise ValueError(f"rewriting {registry} would change more than the Claire Radar entry")

    new_file = data_dir / values["benchmark_file"]
    new_file.write_bytes(payload)
    if new_file.resolve() != old_file.resolve():
        old_file.unlink()
    registry.write_text(new_text, encoding="utf-8", newline="\n")

    before = {row["benchmark_id"]: row for row in previous}
    changed = [
        (before[row["benchmark_id"]], row)
        for row in exported
        if row["benchmark_id"] in before and before[row["benchmark_id"]] != row
    ]
    # Which exported columns moved, so a reviewer can tell a renamed or
    # re-reviewed record from one whose upstream object changed only inside.
    columns = Counter(
        column
        for old, new in changed
        for column in exporter.FIELDS
        if column not in {"extra_json", "record_sha256"} and old[column] != new[column]
    )
    # And which fields of the embedded upstream record moved.
    embedded = Counter(
        key
        for old, new in changed
        for old_record, new_record in [
            (json.loads(old["extra_json"]), json.loads(new["extra_json"]))
        ]
        for key in sorted(set(old_record) | set(new_record))
        if old_record.get(key) != new_record.get(key)
    )
    return {
        "id": values["id"],
        "previous_id": entry["id"],
        "commit": commit,
        "crawled_at": crawled_at,
        "upstream": len(upstream_ids),
        "added": sorted(upstream_ids - set(before)),
        "updated": len(changed),
        "changed_columns": dict(columns.most_common()),
        "changed_fields": dict(embedded.most_common()),
        "newly_carried": sorted(carried_ids - already_carried),
        "returned": sorted(already_carried & upstream_ids),
        "carried": len(carried_ids),
        "total": len(rows),
        "previous_total": len(previous),
    }


def summary_markdown(result: dict[str, Any]) -> str:
    upstream_url = f"https://github.com/{UPSTREAM}/tree/{result['commit']}"
    lines = [
        f"Refreshes the Claire Radar snapshot from `{result['previous_id']}` to "
        f"`{result['id']}`: upstream [{UPSTREAM}@{result['commit'][:7]}]({upstream_url}), "
        f"committed {result['crawled_at']}.",
        "",
        "| | Records |",
        "| --- | ---: |",
        f"| Upstream lists | {result['upstream']:,} |",
        f"| New since the last snapshot | {len(result['added']):,} |",
        f"| Changed upstream | {result['updated']:,} |",
        f"| Listed again after being kept for an earlier crawl | {len(result['returned']):,} |",
        f"| Kept although upstream no longer lists them | {result['carried']:,} |",
        f"| Snapshot total (was {result['previous_total']:,}) | {result['total']:,} |",
    ]
    if result["updated"]:
        moved = ", ".join(
            f"`{name}` {count:,}" for name, count in result["changed_columns"].items()
        )
        fields = ", ".join(
            f"`{name}` {count:,}" for name, count in result["changed_fields"].items()
        )
        lines += [
            "",
            "Exported columns that changed: " + (moved or "none") + ".",
            "",
            "Top-level fields that changed inside the upstream record each row embeds "
            "(`extra_json`): " + (fields or "none") + ".",
        ]
    if result["newly_carried"]:
        lines += [
            "",
            f"Upstream stopped listing {len(result['newly_carried']):,} records this time. "
            "They stay in the catalog with the crawl time they were last seen in.",
        ]
    if result["returned"]:
        lines += [
            "",
            f"Upstream lists {len(result['returned']):,} kept records again. They were "
            "already in the catalog; their crawl time moves to this crawl.",
        ]
    return "\n".join(lines) + "\n"


def _what_changed(result: dict[str, Any]) -> str:
    parts = [
        (len(result["added"]), "new record", "new records"),
        (result["updated"], "record changed upstream", "records changed upstream"),
        (len(result["returned"]), "kept record listed again", "kept records listed again"),
        (
            len(result["newly_carried"]),
            "record upstream stopped listing",
            "records upstream stopped listing",
        ),
    ]
    said = [f"{count:,} {one if count == 1 else many}" for count, one, many in parts if count]
    if not said:
        return "no record changes, but the exported file differs"
    return ", ".join(said[:-1]) + (" and " if len(said) > 1 else "") + said[-1]


def pr_body_markdown(result: dict[str, Any], run_url: str) -> str:
    """The refresh pull request's description, in the repository's PR template."""
    carried = f"Done: {result['carried']:,} records upstream no longer lists stay in the snapshot"
    if result["newly_carried"]:
        carried += f", {len(result['newly_carried']):,} of them newly carried in this refresh"
    return "\n".join(
        [
            "Related to #1661",
            "",
            "## Why / 为什么",
            "",
            f"The weekly import of [{UPSTREAM}](https://github.com/{UPSTREAM}) found "
            f"{_what_changed(result)}. Merging brings the catalog up to date with upstream; "
            "no record is removed.",
            "",
            "## What the issue asks, and what this PR does / issue 的要求与本 PR 的完成情况",
            "",
            "| The issue asks for / issue 要求 | Done in this PR / 本 PR 是否完成 |",
            "| --- | --- |",
            "| 1. Export with carry-forward, so no record is lost | " + carried + ". |",
            "| 2. Keep primary-source keys and exact-id alignment | Unchanged: each record "
            "keeps its arXiv, GitHub or Hugging Face key, and CI checks every key against "
            "the record's own link. Nothing is merged by name. |",
            "| 3. Update the snapshot entry, run the checks, open a pull request | Done: "
            "file, count, hash, crawl time and carried-forward cohorts in "
            "`data/leaderboard_snapshots.yml`; URL slugs for new records frozen in "
            "`data/catalog/benchmark_slugs.yml` (#1537); CI runs the checks on this pull "
            "request. |",
            "| 4. Name records after their primary source | Unchanged: each new record is "
            f"labelled arXiv, GitHub or Hugging Face, and {UPSTREAM} stays in the snapshot "
            "entry as provenance. |",
            "",
            "## Before and after / 改前改后",
            "",
            summary_markdown(result).rstrip("\n"),
            "",
            "## Review / 审阅",
            "",
            "- A test that expects a search to find no benchmark can fail when a new "
            "record fills that gap. Check the record before changing the expectation.",
            "- While this pull request is open, the weekly run leaves it alone. Commits "
            "pushed to this branch are kept.",
            "",
            "## Four questions (human contributors only) / 四个问题（仅限人类贡献者）",
            "",
            f"Not applicable: [a workflow run]({run_url}) of "
            "`.github/workflows/claire-radar-refresh.yml` opened this pull request.",
            "",
        ]
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("source", type=Path, help="upstream data/benchmarks.json")
    parser.add_argument("--commit", required=True, help="upstream commit the file was read at")
    parser.add_argument("--crawled-at", required=True, help="that commit's time, UTC")
    parser.add_argument("--registry", type=Path, default=REGISTRY)
    parser.add_argument("--pr-body", type=Path, help="write the pull request description here")
    parser.add_argument("--run-url", default="", help="the workflow run, for --pr-body")
    args = parser.parse_args()

    document = json.loads(args.source.read_text(encoding="utf-8"))
    result = refresh(
        document, commit=args.commit, crawled_at=args.crawled_at, registry=args.registry
    )
    if result is None:
        print("Claire Radar snapshot unchanged; nothing written")
        return
    if args.pr_body:
        args.pr_body.write_text(pr_body_markdown(result, args.run_url), encoding="utf-8")
    print(summary_markdown(result))


if __name__ == "__main__":
    main()
