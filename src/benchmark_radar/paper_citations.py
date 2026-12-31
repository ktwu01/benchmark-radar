"""Citation counts of benchmark papers, as OpenAlex reports them (#540).

A count is an observation of a paper on a date, not a property of the
benchmark: OpenAlex's `cited_by_count` for the work whose DOI is the paper's
arXiv DOI (10.48550/arXiv.<id>), read on the day in the file. It reaches a
catalog record through that record's first arXiv paper artifact, exactly; a
record without an arXiv paper, or whose paper OpenAlex did not return, has no
count and stays in every list as unknown.

data/catalog/paper_citations.json is written by
scripts/fetch_paper_citations.py and committed, so a build never calls OpenAlex.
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


def record_arxiv_id(record: dict[str, Any]) -> str | None:
    """The record's first arXiv paper, in the order its source lists them."""
    for artifact in record.get("artifacts") or []:
        found = arxiv_id(artifact)
        if found:
            return found
    return None


def load_paper_citations(path: Path = DEFAULT_PAPER_CITATIONS_PATH) -> dict[str, Any] | None:
    if not path.exists():
        return None
    document = json.loads(path.read_text(encoding="utf-8"))
    if document.get("schema_version") != 1:
        raise ValueError(f"{path}: unsupported schema_version")
    return document


def assign_paper_citations(
    records: list[dict[str, Any]], document: dict[str, Any] | None
) -> dict[str, dict[str, Any]]:
    """Map catalog record keys to their paper's dated citation count."""
    if not document:
        return {}
    papers: dict[str, Any] = document.get("papers") or {}
    retrieved_on = str((document.get("source") or {}).get("retrieved_on") or "")
    assigned: dict[str, dict[str, Any]] = {}
    for record in records:
        paper = record_arxiv_id(record)
        entry = papers.get(paper) if paper else None
        count = (entry or {}).get("cited_by_count")
        # bool is an int in Python, so a stray true is no count.
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            continue
        assigned[record["key"]] = {
            "cited_by_count": count,
            "arxiv": paper,
            "openalex": entry.get("openalex"),
            "retrieved_on": retrieved_on,
        }
    return assigned
