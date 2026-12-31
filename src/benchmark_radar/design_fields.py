"""Six benchmark design fields beside the five axes (#1859).

The axes (benchmark_axes.py) say what a benchmark tests; these say how it is
built: its harness, score type, verifier setup, task provenance, temporal
validity and human scaffolding. data/catalog/design_fields.yml defines each
field and its allowed values, and holds the reviewed values.

Every record takes every field, and `unknown` unless a review sets it. A
review names the page it read (`source`) and what that page says (`basis`),
so no value is inferred from a benchmark's name or labels.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from .catalog import CatalogError

DEFAULT_PATH = Path("data/catalog/design_fields.yml")

UNKNOWN = "unknown"


def _read(path: Path) -> dict[str, Any]:
    payload = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if payload.get("schema_version") != 1:
        raise CatalogError(f"{path}: schema_version must be 1")
    return payload


def _allowed(
    path: Path, name: str, spec: dict[str, Any]
) -> dict[str, tuple[str, ...]] | tuple[str, ...]:
    """A field's allowed values, or one tuple per part, each ending in `unknown`."""
    if not str(spec.get("definition") or "").strip():
        raise CatalogError(f"{path}: {name}: needs a definition")
    if ("values" in spec) == ("parts" in spec):
        raise CatalogError(f"{path}: {name}: needs either values or parts")
    if "values" in spec:
        values = tuple(spec["values"] or ())
        if not values or UNKNOWN in values:
            raise CatalogError(f"{path}: {name}: list its values; unknown is implied")
        return (*values, UNKNOWN)
    parts: dict[str, tuple[str, ...]] = {}
    for part, values in (spec["parts"] or {}).items():
        values = tuple(values or ())
        if not values or UNKNOWN in values:
            raise CatalogError(f"{path}: {name}.{part}: list its values; unknown is implied")
        parts[part] = (*values, UNKNOWN)
    if not parts:
        raise CatalogError(f"{path}: {name}: parts is empty")
    return parts


def load_design_fields(records: list[dict[str, Any]], path: Path = DEFAULT_PATH) -> dict[str, Any]:
    """The field definitions and reviews, checked against the current records."""
    payload = _read(path)
    fields = {
        name: _allowed(path, name, spec) for name, spec in (payload.get("fields") or {}).items()
    }
    if not fields:
        raise CatalogError(f"{path}: fields is empty")
    keys = {row["key"] for row in records}
    reviews = payload.get("reviews") or {}
    missing = sorted(set(reviews) - keys)
    if missing:
        raise CatalogError(f"{path}: reviews: unknown benchmark keys {missing[:5]}")
    for key, entry in reviews.items():
        entry = entry or {}
        if not str(entry.get("source") or "").startswith(("https://", "http://")):
            raise CatalogError(f"{path}: {key}: needs the source page it was read from")
        if not str(entry.get("basis") or "").strip():
            raise CatalogError(f"{path}: {key}: needs a basis")
        values = {name: value for name, value in entry.items() if name not in {"source", "basis"}}
        if not values:
            raise CatalogError(f"{path}: {key}: sets no field")
        for name, value in values.items():
            allowed = fields.get(name)
            if allowed is None:
                raise CatalogError(f"{path}: {key}: {name!r} is not a design field")
            if isinstance(allowed, dict):
                if not isinstance(value, dict) or not value:
                    raise CatalogError(f"{path}: {key}: {name} takes a value per part")
                for part, part_value in value.items():
                    if part_value not in allowed.get(part, ()):
                        raise CatalogError(
                            f"{path}: {key}: {name}.{part}: {part_value!r} is not allowed"
                        )
            elif value not in allowed:
                raise CatalogError(f"{path}: {key}: {name}: {value!r} is not allowed")
    return {"fields": fields, "reviews": reviews}


def design_fields_for(key: str, loaded: dict[str, Any]) -> dict[str, Any]:
    """One record's design fields: reviewed values, `unknown` everywhere else.

    `design_source` and `design_basis` carry the review's citation, or None.
    """
    review = loaded["reviews"].get(key) or {}
    result: dict[str, Any] = {}
    for name, allowed in loaded["fields"].items():
        value = review.get(name)
        if isinstance(allowed, dict):
            value = value or {}
            result[name] = {part: value.get(part, UNKNOWN) for part in allowed}
        else:
            result[name] = value or UNKNOWN
    result["design_source"] = review.get("source")
    result["design_basis"] = review.get("basis")
    return result
