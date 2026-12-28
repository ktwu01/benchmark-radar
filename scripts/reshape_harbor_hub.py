"""Reshape Harbor Hub's exported dataset list into the snapshot registry's format.

`scripts/export_harbor_hub.py` commits Harbor Hub's public dataset list
(https://hub.harborframework.com, #478) as
data/leaderboard_snapshots/harbor_hub/datasets.json. This script reads only
that file, so the catalog CSV can be rebuilt and checked without the network.

ONE ROW PER HUB DATASET

Each dataset the hub lists becomes one catalog record keyed by its hub
reference, `organization/name` (`harbor_hub:terminal-bench/terminal-bench`).
Its published versions are versions of one dataset, so they share the record
and are listed in its metadata with their task counts and hub publication
times. A dataset another source also records (Terminal-Bench, SWE-bench
Verified) stays a separate record; joining records is a reviewed identity
decision, never a name match.

WHAT EACH COLUMN READS

    name               the dataset's hub name ("terminal-bench")
    aliases            its full hub reference ("terminal-bench/terminal-bench")
    description        the current version's description, whitespace collapsed;
                       if it has none, the newest version's that does
    detail_source_url  its page on Harbor Hub, where every field can be checked

The current version is the one the hub tags `latest`, or the newest published
one when no version carries that tag. Hub tags are version labels ("latest",
"4.1.0"), so they stay on each listed version and are not topic categories.

The hub records when a version was published to the hub, which is not when
the benchmark was released, so no release date is published; the hub times
stay in the metadata. The hub lists no scores, so the snapshot contributes
catalog records only. The publisher's user id is left out: it identifies an
account, and the organization name already says who published the dataset.

    python scripts/reshape_harbor_hub.py
"""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
EXPORT = ROOT / "data/leaderboard_snapshots/harbor_hub/datasets.json"
OUTPUT = ROOT / "data/leaderboard_snapshots/harbor_hub_benchmarks_2026-12-21.csv"
HUB = "https://hub.harborframework.com/datasets"

COLUMNS = (
    "benchmark_id",
    "name",
    "aliases",
    "description",
    "detail_source_url",
    "extra_json",
    "record_sha256",
)
# Fields of a dataset version that describe the dataset; the publisher's user
# id is an account identifier and stays out of the catalog.
VERSION_FIELDS = (
    "version",
    "revision",
    "tags",
    "task_count",
    "published_at",
    "content_hash",
    "yanked_at",
)


def _description(versions: list[dict]) -> str:
    for version in versions:
        text = " ".join((version.get("description") or "").split())
        if text:
            return text
    return ""


def row(reference: str, versions: list[dict]) -> dict[str, str]:
    """One catalog row from every published version of one hub dataset."""
    newest_first = sorted(
        versions, key=lambda v: (v["published_at"] or "", v["revision"]), reverse=True
    )
    tagged = [version for version in newest_first if "latest" in (version.get("tags") or [])]
    current = (tagged or newest_first)[0]
    organization, name = current["organization_name"], current["name"]
    listed = [{field: version.get(field) for field in VERSION_FIELDS} for version in newest_first]
    extra = {
        "organization": organization,
        "current_version": current["version"],
        "current_task_count": current["task_count"],
        "first_published_on_hub": min(v["published_at"] for v in versions if v["published_at"]),
        "versions": listed,
    }
    canonical = json.dumps(listed, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return {
        "benchmark_id": reference,
        "name": name,
        "aliases": json.dumps([reference], ensure_ascii=False),
        "description": _description([current, *newest_first]),
        "detail_source_url": f"{HUB}/{quote(organization)}/{quote(name)}",
        "extra_json": json.dumps(extra, ensure_ascii=False, sort_keys=True),
        "record_sha256": hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
    }


def reshape(export: Path = EXPORT) -> list[dict[str, str]]:
    document = json.loads(export.read_text(encoding="utf-8"))
    by_dataset: dict[str, list[dict]] = {}
    for version in document["dataset_versions"]:
        if version.get("type") != "dataset":
            raise SystemExit(f"{export}: {version['id']} is a {version.get('type')}, not a dataset")
        reference = f"{version['organization_name']}/{version['name']}"
        by_dataset.setdefault(reference, []).append(version)
    return [row(reference, by_dataset[reference]) for reference in sorted(by_dataset)]


def main() -> None:
    rows = reshape()
    with OUTPUT.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    digest = hashlib.sha256(OUTPUT.read_bytes()).hexdigest()
    described = sum(1 for item in rows if item["description"])
    print(f"{OUTPUT.relative_to(ROOT)}: {len(rows)} datasets, {described} with a description")
    print(f"benchmark_sha256: {digest}")


if __name__ == "__main__":
    main()
