"""Links an author asked to add to a record found by another source (#1465).

An author who reviews their record can point to a published version or a
dataset the source never linked. Those links live in data/record_links.yml and
are joined to the record's sightings when snapshots are loaded for a rebuild,
as ``author_links``. They are kept apart from ``artifact_urls``, which also
decide which records are the same work: an author's link is shown, never used
to merge records. Committed snapshots are not rewritten.
"""

from __future__ import annotations

from functools import cache
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import yaml

DEFAULT_RECORD_LINKS_PATH = Path("data/record_links.yml")


class RecordLinksError(ValueError):
    pass


def load_record_links(path: Path) -> dict[tuple[str, str], list[dict[str, str]]]:
    """(source, source_id) -> the record's author links, in file order."""
    if not path.exists():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    links: dict[tuple[str, str], list[dict[str, str]]] = {}
    for index, entry in enumerate(data.get("records") or []):
        label = f"{path}: records[{index}]"
        source, source_id = str(entry.get("source") or ""), str(entry.get("source_id") or "")
        if not source or not source_id:
            raise RecordLinksError(f"{label} needs source and source_id")
        if not entry.get("requested_by") or not entry.get("issue"):
            raise RecordLinksError(f"{label} needs requested_by and issue")
        if (source, source_id) in links:
            raise RecordLinksError(f"{label} repeats {source} {source_id}")
        record_links = []
        for link in entry.get("links") or []:
            url, text = str(link.get("url") or ""), str(link.get("label") or "")
            parsed = urlparse(url)
            if parsed.scheme != "https" or not parsed.netloc or not text:
                raise RecordLinksError(f"{label} has a link without an https url and a label")
            record_links.append({"label": text, "url": url})
        if not record_links:
            raise RecordLinksError(f"{label} lists no links")
        links[(source, source_id)] = record_links
    return links


@cache
def _default_links() -> dict[tuple[str, str], list[dict[str, str]]]:
    return load_record_links(DEFAULT_RECORD_LINKS_PATH)


def add_author_links(
    item: dict[str, Any],
    links: dict[tuple[str, str], list[dict[str, str]]] | None = None,
) -> None:
    """Join a sighting's author links, if the file lists its record."""
    found = (links if links is not None else _default_links()).get(
        (str(item.get("source") or ""), str(item.get("source_id") or ""))
    )
    if found:
        item["author_links"] = [dict(link) for link in found]
