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
    """Case- and spacing-blind spelling, so "GSM8k" and "GSM8K" agree.

    Punctuation is kept: "MBPP+" and "HumanEval+" are other benchmarks than
    "MBPP" and "HumanEval", so a gold entry matches only the spellings it lists.
    """
    return re.sub(r"\s+", " ", name.casefold()).strip()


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
            if not isinstance(entry, dict) or not isinstance(entry.get("name"), str):
                raise ValueError(f"{label} each expected entry needs a name")
            selectors = [entry.get(field) for field in ("keys", "names") if field in entry]
            if not selectors or not all(
                isinstance(values, list)
                and values
                and all(isinstance(value, str) and value.strip() for value in values)
                for values in selectors
            ):
                raise ValueError(
                    f"{label} expected entry {entry['name']!r} needs keys or names, "
                    "each a non-empty list of strings"
                )
    return value


def _selects(entry: dict[str, Any]):
    """A test for whether a record is this gold entry.

    `keys` names the exact catalog records, so two benchmarks that share a name
    (the tool-use tau-bench and a video benchmark also called TAU-Bench) are
    never confused. `names` is only for a benchmark with no catalog record yet,
    so the report can say it is missing until someone adds it and its keys.
    """
    if "keys" in entry:
        keys = set(entry["keys"])
        return lambda record: str(record.get("key") or "") in keys
    names = {_name_key(name) for name in entry["names"]}
    return lambda record: _name_key(str(record.get("name") or "")) in names


def _first_rank(results: list[dict[str, Any]], selects) -> int | None:
    for rank, result in enumerate(results, start=1):
        if selects(result):
            return rank
    return None


def catalog_records(service: QueryService) -> list[dict[str, Any]]:
    """Every catalog record's key and name, read from the whole index with no cutoff."""
    return [
        {"key": record.get("key"), "name": record.get("name")}
        for record in service._load_index()["benchmarks"]
    ]


def rank_report(
    service: QueryService,
    gold: dict[str, Any],
    sorts: tuple[str, ...] = DEFAULT_SORTS,
    catalog: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Each expected benchmark's rank per sort, or why it has none.

    `status` is one of:

    - `ranked`: found within the first `depth` results;
    - `not_matched`: in the catalog, and every sort returned fewer than `depth`
      results, so the full result list is known and the query does not match it;
    - `outside_window`: in the catalog but not in the first `depth` results of a
      full window, so whether the query matches it is not determined;
    - `missing`: no catalog record carries any of its names.

    Nothing is dropped from the report.
    """
    depth = gold["depth"]
    if catalog is None:
        catalog = catalog_records(service)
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
            selects = _selects(entry)
            ranks = {sort: _first_rank(results[sort], selects) for sort in sorts}
            if any(rank is not None for rank in ranks.values()):
                status = "ranked"
            elif not any(selects(record) for record in catalog):
                status = "missing"
            elif all(len(results[sort]) < depth for sort in sorts):
                status = "not_matched"
            else:
                status = "outside_window"
            rows.append({"name": entry["name"], "status": status, "ranks": ranks})
        domains.append({"id": domain["id"], "query": domain["query"], "expected": rows})
    return {"name": gold["name"], "depth": depth, "sorts": list(sorts), "domains": domains}


_LABELS = {"missing": "not in catalog", "not_matched": "not matched"}
# An outside-window row is labelled per sort, since one sort may still rank it.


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
                    else f"not in first {report['depth']}"
                    for sort in sorts
                ]
            lines.append(f"| {domain['query']} | {row['name']} | " + " | ".join(cells) + " |")
    return "\n".join(lines)
