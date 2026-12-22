"""Independent audits of any catalog record (#1547).

A researcher who finds a benchmark flawed can publish the finding: a paper, a
blog post, a GitHub issue with reproduction steps. Benchmark Radar does not
grade a benchmark's merit (principle.md), but it does show such cited,
checkable findings beside the record, in the "Independent audits" block that
benchmark pages already render.

Until now an audit could only be recorded on a model-report benchmark in
data/model_cards.yml. This file holds reviewed audits for every other source
record, keyed by its catalog key. Each audit names who made it, when, where it
is published and what it found, so a reader can check it instead of trusting
it. It adds to the record and never changes a score, a date or an identity.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import yaml

from .catalog import CatalogError

DEFAULT_AUDITS_PATH = Path("data/catalog/benchmark_audits.yml")
_FIELDS = {"auditor", "audit_date", "audit_url", "finding", "receipts"}


def _https(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    parts = urlsplit(value)
    return parts.scheme == "https" and bool(parts.netloc)


def load_benchmark_audits(
    records: list[dict[str, Any]], path: Path = DEFAULT_AUDITS_PATH
) -> dict[str, list[dict[str, Any]]]:
    """Validate the reviewed audits against the current source-record population."""
    if not path.exists():
        return {}
    try:
        payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise CatalogError(f"{path}: cannot read benchmark audits: {exc}") from exc
    if not isinstance(payload, dict) or payload.get("schema_version") != 1:
        raise CatalogError(f"{path}: expected benchmark audits schema_version 1")
    entries = payload.get("benchmarks") or {}
    if not isinstance(entries, dict):
        raise CatalogError(f"{path}: benchmarks must be a mapping")
    keys = {row["key"] for row in records}
    validated: dict[str, list[dict[str, Any]]] = {}
    for key, audits in entries.items():
        if key not in keys:
            raise CatalogError(f"{path}: unknown benchmark key {key!r}")
        if not isinstance(audits, list) or not audits:
            raise CatalogError(f"{path}: {key}: expected a non-empty list of audits")
        seen: set[str] = set()
        rows = []
        for index, audit in enumerate(audits):
            label = f"{path}: {key}: audit {index}"
            if not isinstance(audit, dict):
                raise CatalogError(f"{label} must be a mapping")
            unknown = set(audit) - _FIELDS
            if unknown:
                raise CatalogError(f"{label} has unknown fields {sorted(unknown)}")
            for field in ("auditor", "finding"):
                if not isinstance(audit.get(field), str) or not audit[field].strip():
                    raise CatalogError(f"{label} needs a non-empty {field}")
            dated = str(audit.get("audit_date", ""))
            try:
                valid = date.fromisoformat(dated).isoformat() == dated
            except ValueError:
                valid = False
            if not valid:
                raise CatalogError(f"{label} audit_date must be an exact ISO date")
            if not _https(audit.get("audit_url")):
                raise CatalogError(f"{label} needs an HTTPS audit_url where the audit is published")
            if audit["audit_url"] in seen:
                raise CatalogError(f"{label} repeats audit_url {audit['audit_url']}")
            seen.add(audit["audit_url"])
            receipts = audit.get("receipts", [])
            if not isinstance(receipts, list) or not all(_https(item) for item in receipts):
                raise CatalogError(f"{label} receipts must be a list of HTTPS links")
            row = {
                "auditor": audit["auditor"].strip(),
                "audit_date": dated,
                "audit_url": audit["audit_url"],
                "finding": " ".join(audit["finding"].split()),
            }
            if receipts:
                row["receipts"] = list(receipts)
            rows.append(row)
        validated[key] = rows
    return validated


def apply_benchmark_audits(
    records: list[dict[str, Any]], audits: dict[str, list[dict[str, Any]]]
) -> list[dict[str, Any]]:
    """Add each record's reviewed audits after any it already carries.

    A model-report record keeps the audits recorded in data/model_cards.yml;
    an audit already present there (same audit_url) is not added twice.
    """
    enriched = []
    for record in records:
        extra = audits.get(record["key"])
        if not extra:
            enriched.append(record)
            continue
        existing = list(record.get("audits") or [])
        present = {item.get("audit_url") for item in existing if isinstance(item, dict)}
        merged = existing + [audit for audit in extra if audit["audit_url"] not in present]
        enriched.append({**record, "audits": merged})
    return enriched
