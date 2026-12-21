"""Where established benchmarks rank in one-word domain searches (#1545).

The relevance evaluation (search_evaluation.py) asks whether results match a
query. This asks the ranking question: for a domain search such as "finance",
how far down do the benchmarks a reader expects first actually appear? The gold
list names them; the report gives each one's rank under every sort, so a
ranking change can show its effect before and after.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

from .query import QueryService

# Recent orders by date, where an established benchmark lands low by design, so
# the default report compares the two orders that should surface it.
DEFAULT_SORTS = ("impact", "relevance")


def _name_key(name: str) -> str:
    """Case- and punctuation-blind spelling, so "GSM8k" and "GSM8K" agree."""
    return re.sub(r"[^0-9a-z]+", "", name.casefold())


def load_gold(path: Path) -> dict[str, Any]:
    value = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict) or value.get("schema_version") != 1:
        raise ValueError(f"{path} must be a search gold list with schema_version 1")
    depth = value.get("depth")
    if not isinstance(depth, int) or not 1 <= depth <= 200:
        raise ValueError(f"{path} depth must be an integer from 1 to 200")
    domains = value.get("domains")
    if not isinstance(domains, list) or not domains:
        raise ValueError(f"{path} domains must be a non-empty array")
    ids: set[str] = set()
    for position, domain in enumerate(domains):
        label = f"{path} domain {position}"
        if not isinstance(domain, dict):
            raise ValueError(f"{label} must be an object")
        domain_id = domain.get("id")
        if not isinstance(domain_id, str) or not domain_id.strip() or domain_id in ids:
            raise ValueError(f"{label} id must be a unique non-empty string")
        ids.add(domain_id)
        for field in ("query", "intent"):
            if not isinstance(domain.get(field), str) or not domain[field].strip():
                raise ValueError(f"{label} {field} must be a non-empty string")
        expected = domain.get("expected")
        if not isinstance(expected, list) or not expected:
            raise ValueError(f"{label} expected must be a non-empty array")
        for entry in expected:
            names = entry.get("names") if isinstance(entry, dict) else None
            if (
                not isinstance(entry.get("name"), str)
                or not isinstance(names, list)
                or not names
                or not all(isinstance(name, str) and name.strip() for name in names)
            ):
                raise ValueError(f"{label} each expected entry needs a name and names")
    return value


def _first_rank(results: list[dict[str, Any]], names: set[str]) -> int | None:
    for rank, result in enumerate(results, start=1):
        if _name_key(str(result.get("name") or "")) in names:
            return rank
    return None


def _in_catalog(service: QueryService, names: set[str], spellings: list[str]) -> bool:
    """Whether any record carries one of the names, whatever its domain rank."""
    for spelling in spellings:
        results = service.search(spelling, scope="catalog", limit=20, sort="relevance")
        if _first_rank(results["results"], names) is not None:
            return True
    return False


def rank_report(
    service: QueryService, gold: dict[str, Any], sorts: tuple[str, ...] = DEFAULT_SORTS
) -> dict[str, Any]:
    """Each expected benchmark's rank per sort, or why it has none.

    `status` is `ranked` (found within `depth`), `not_matched` (in the catalog,
    but the query does not match it, so no order can surface it), `beyond_depth`
    (matched, but below the first `depth` results) or `missing` (no record
    carries any of its names). Nothing is dropped from the report.
    """
    depth = gold["depth"]
    domains = []
    for domain in gold["domains"]:
        results = {
            sort: service.search(domain["query"], scope="catalog", limit=depth, sort=sort)[
                "results"
            ]
            for sort in sorts
        }
        rows = []
        for entry in domain["expected"]:
            names = {_name_key(name) for name in entry["names"]}
            ranks = {sort: _first_rank(results[sort], names) for sort in sorts}
            if any(rank is not None for rank in ranks.values()):
                status = "ranked"
            elif not _in_catalog(service, names, entry["names"]):
                status = "missing"
            elif all(len(results[sort]) < depth for sort in sorts):
                status = "not_matched"
            else:
                status = "beyond_depth"
            rows.append({"name": entry["name"], "status": status, "ranks": ranks})
        domains.append({"id": domain["id"], "query": domain["query"], "expected": rows})
    return {"name": gold["name"], "depth": depth, "sorts": list(sorts), "domains": domains}


_LABELS = {"missing": "not in catalog", "not_matched": "not matched"}


def markdown_table(report: dict[str, Any]) -> str:
    """The report as one Markdown table, for a pull request description."""
    sorts = report["sorts"]
    lines = [
        "| Query | Benchmark | " + " | ".join(f"Rank ({sort})" for sort in sorts) + " |",
        "| --- | --- | " + " | ".join("---:" for _ in sorts) + " |",
    ]
    for domain in report["domains"]:
        for row in domain["expected"]:
            if row["status"] in _LABELS:
                cells = [_LABELS[row["status"]]] * len(sorts)
            else:
                cells = [
                    str(row["ranks"][sort])
                    if row["ranks"][sort] is not None
                    else f">{report['depth']}"
                    for sort in sorts
                ]
            lines.append(f"| {domain['query']} | {row['name']} | " + " | ".join(cells) + " |")
    return "\n".join(lines)
