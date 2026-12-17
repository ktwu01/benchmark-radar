"""What an author asked to change on a record found by another source (#1465).

An author who reviews their record can point to a published version or a
dataset the source never linked. Those links live in data/record_links.yml and
are joined to the record's sightings when snapshots are loaded for a rebuild,
as ``author_links``. They are kept apart from ``artifact_urls``, which also
decide which records are the same work: an author's link is shown, never used
to merge records. Committed snapshots are not rewritten.

An author can also ask for a new description, when the source still serves the
old one (#1497). It replaces ``summary`` on the same sightings, so every page,
card and export shows one text, and ``summary_issue`` says which request it
came from.
"""

from __future__ import annotations

from copy import deepcopy
from functools import cache
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import yaml

DEFAULT_RECORD_LINKS_PATH = Path("data/record_links.yml")


class RecordLinksError(ValueError):
    pass


def load_record_links(path: Path) -> dict[tuple[str, str], dict[str, Any]]:
    """(source, source_id) -> the fields the author's request sets on the record."""
    if not path.exists():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    requests: dict[tuple[str, str], dict[str, Any]] = {}
    for index, entry in enumerate(data.get("records") or []):
        label = f"{path}: records[{index}]"
        source, source_id = str(entry.get("source") or ""), str(entry.get("source_id") or "")
        if not source or not source_id:
            raise RecordLinksError(f"{label} needs source and source_id")
        if not entry.get("requested_by") or not entry.get("issue"):
            raise RecordLinksError(f"{label} needs requested_by and issue")
        if (source, source_id) in requests:
            raise RecordLinksError(f"{label} repeats {source} {source_id}")
        record_links = []
        for link in entry.get("links") or []:
            url, text = str(link.get("url") or ""), str(link.get("label") or "")
            parsed = urlparse(url)
            if parsed.scheme != "https" or not parsed.netloc or not text:
                raise RecordLinksError(f"{label} has a link without an https url and a label")
            record_links.append({"label": text, "url": url})
        fields: dict[str, Any] = {}
        if record_links:
            fields["author_links"] = record_links
        summary = str(entry.get("summary") or "").strip()
        if summary:
            fields["summary"] = summary
            fields["summary_issue"] = int(entry["issue"])
        if not fields:
            raise RecordLinksError(f"{label} lists no links and no summary")
        requests[(source, source_id)] = fields
    return requests


@cache
def _default_links() -> dict[tuple[str, str], dict[str, Any]]:
    return load_record_links(DEFAULT_RECORD_LINKS_PATH)


def apply_author_request(
    item: dict[str, Any],
    requests: dict[tuple[str, str], dict[str, Any]] | None = None,
) -> None:
    """Set what the author asked for on a sighting, if the file lists its record."""
    found = (requests if requests is not None else _default_links()).get(
        (str(item.get("source") or ""), str(item.get("source_id") or ""))
    )
    if found:
        item.update(deepcopy(found))
