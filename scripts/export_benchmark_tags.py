#!/usr/bin/env python3
"""Export taxonomy tags for every deduplicated historical benchmark record."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def export_tags(snapshot_dir: Path) -> dict[str, Any]:
    """Keep the newest snapshot row for each exact (source, source_id) identity."""
    records: dict[tuple[str, str], dict[str, Any]] = {}
    snapshot_paths = sorted(snapshot_dir.glob("*.json"))
    for path in snapshot_paths:
        payload = json.loads(path.read_text(encoding="utf-8"))
        for row in payload.get("evidence_items", []):
            source = str(row.get("source") or "").strip()
            source_id = str(row.get("source_id") or "").strip()
            if not source or not source_id:
                continue
            key = (source, source_id)
            records[key] = row

    exported = []
    for (source, source_id), row in sorted(records.items()):
        categories = sorted({str(value) for value in row.get("categories") or [] if str(value)})
        exported.append(
            {
                "source": source,
                "source_id": source_id,
                "tags": categories or ["uncategorized"],
            }
        )

    return {
        "schema_version": 1,
        "generated_from": "data/snapshots/*.json",
        "deduplication_key": ["source", "source_id"],
        "tag_basis": "the committed taxonomy categories assigned by the radar pipeline",
        "generated_at": snapshot_paths[-1].stem if snapshot_paths else None,
        "record_count": len(exported),
        "records": exported,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot-dir", type=Path, default=Path("data/snapshots"))
    parser.add_argument("--output", type=Path, default=Path("data/catalog/benchmark_tags.json"))
    args = parser.parse_args()
    result = export_tags(args.snapshot_dir)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    metadata = {key: value for key, value in result.items() if key != "records"}
    lines = [json.dumps(metadata, ensure_ascii=False, indent=2)[:-1] + ',\n  "records": [']
    lines.extend(
        "    " + json.dumps(record, ensure_ascii=False, separators=(",", ":")) + ("," if index < len(result["records"]) - 1 else "")
        for index, record in enumerate(result["records"])
    )
    lines.append("  ]\n}\n")
    args.output.write_text("\n".join(lines), encoding="utf-8")
    print(f"exported {result['record_count']} deduplicated records to {args.output}")


if __name__ == "__main__":
    main()
