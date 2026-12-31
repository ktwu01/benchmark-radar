"""Citation counts of benchmark papers, as Semantic Scholar reports them (#540).

A count is an observation of a paper on a date, not a property of the
benchmark: Semantic Scholar's `citationCount` for the paper it resolves from
the arXiv id, read on the day in the file. Semantic Scholar joins a preprint to
its published version, so a paper later printed at a venue keeps one count.
It reaches a catalog record through that record's first arXiv paper artifact,
exactly; a record without an arXiv paper, or whose paper the source did not
return, has no count and stays in every list as unknown.

data/catalog/paper_citations.json is written by
scripts/fetch_paper_citations.py and committed, so a build never calls the API.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

DEFAULT_PAPER_CITATIONS_PATH = Path("data/catalog/paper_citations.json")

_ARXIV_ID = re.compile(r"(\d{4}\.\d{4,5})(?:v\d+)?")
_ARXIV_URL = re.compile(r"arxiv\.org/(?:abs|pdf)/(\d{4}\.\d{4,5})", re.IGNORECASE)


def arxiv_id(artifact: dict[str, Any]) -> str | None:
    """The versionless arXiv id of a paper artifact, or None."""
    if artifact.get("kind") != "paper":
        return None
    identifier = str(artifact.get("id") or "")
    if identifier.lower().startswith("arxiv:"):
        match = _ARXIV_ID.fullmatch(identifier[6:])
        if match:
            return match.group(1)
    match = _ARXIV_URL.search(str(artifact.get("url") or ""))
    return match.group(1) if match else None


# Sources whose records mark the links their own card declares, apart from
# papers a README only cites (catalog_opencompass._mark_card_declared).
DECLARING_SOURCES = frozenset({"opencompass_hub"})


def record_arxiv_id(record: dict[str, Any]) -> str | None:
    """The record's own arXiv paper, or None when it cannot be told apart.

    Most sources list the benchmark's paper first. An OpenCompass record also
    keeps every arXiv link its README cites, sorted by id, and marks the ones
    its hub card declares: there only a declared arXiv paper counts, or the
    single paper of a record that has one. A card that declares a paper
    elsewhere (CHARM's ACL paper) leaves README citations, so several
    undeclared papers read as unknown rather than as the first by id.
    """
    papers = [
        (artifact, found)
        for artifact in record.get("artifacts") or []
        if (found := arxiv_id(artifact))
    ]
    if record.get("source") not in DECLARING_SOURCES:
        return papers[0][1] if papers else None
    declared = [found for artifact, found in papers if artifact.get("declared")]
    if declared:
        return declared[0]
    all_papers = [a for a in record.get("artifacts") or [] if a.get("kind") == "paper"]
    return papers[0][1] if len(papers) == 1 and len(all_papers) == 1 else None


def load_paper_citations(path: Path = DEFAULT_PAPER_CITATIONS_PATH) -> dict[str, Any] | None:
    if not path.exists():
        return None
    document = json.loads(path.read_text(encoding="utf-8"))
    if document.get("schema_version") != 1:
        raise ValueError(f"{path}: unsupported schema_version")
    return document


def paper_citations_source(document: dict[str, Any] | None) -> dict[str, Any] | None:
    """Who counted and on what day: one value for every count in the file, so
    the index states it once instead of on each record."""
    if not document:
        return None
    source = document.get("source") or {}
    return {
        "name": source.get("name"),
        "field": source.get("field"),
        "retrieved_on": source.get("retrieved_on"),
    }


def assign_paper_citations(
    records: list[dict[str, Any]], document: dict[str, Any] | None
) -> dict[str, int]:
    """Map catalog record keys to their paper's citation count."""
    if not document:
        return {}
    papers: dict[str, Any] = document.get("papers") or {}
    assigned: dict[str, int] = {}
    for record in records:
        paper = record_arxiv_id(record)
        entry = papers.get(paper) if paper else None
        count = (entry or {}).get("cited_by_count")
        # bool is an int in Python, so a stray true is no count.
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            continue
        assigned[record["key"]] = count
    return assigned
