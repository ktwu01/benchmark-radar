"""Build-time taxonomy tags for the complete discovery snapshot population."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def export_tags(snapshot_dir: Path) -> dict[str, Any]:
    """Keep the newest snapshot row for each exact ``(source, source_id)``."""
    records: dict[tuple[str, str], dict[str, Any]] = {}
    snapshot_paths = sorted(snapshot_dir.glob("*.json"))
    for path in snapshot_paths:
        payload = json.loads(path.read_text(encoding="utf-8"))
        for row in payload.get("evidence_items", []):
            source = str(row.get("source") or "").strip()
            source_id = str(row.get("source_id") or "").strip()
            if source and source_id:
                records[(source, source_id)] = row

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


def write_tags(snapshot_dir: Path, output: Path) -> dict[str, Any]:
    """Write the current full-corpus tags to a generated build output."""
    result = export_tags(snapshot_dir)
    output.parent.mkdir(parents=True, exist_ok=True)
    metadata = {key: value for key, value in result.items() if key != "records"}
    header = json.dumps(metadata, ensure_ascii=False, indent=2)[:-1].rstrip()
    lines = [header + ',\n  "records": [']
    lines.extend(
        "    "
        + json.dumps(record, ensure_ascii=False, separators=(",", ":"))
        + ("," if index < len(result["records"]) - 1 else "")
        for index, record in enumerate(result["records"])
    )
    lines.append("  ]\n}\n")
    output.write_text("\n".join(lines), encoding="utf-8")
    return result
