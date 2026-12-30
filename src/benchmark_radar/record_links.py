"""Corrections an author asked for on a record found by another source.

An author who reviews their record can point to a published version or a
dataset the source never linked (#1465), correct the description the source
gave (#1464), retitle it (#1843), or say which licence covers which file
(#1464). These live in
data/record_links.yml and are joined to the record's sightings when snapshots
are loaded for a rebuild. Committed snapshots are not rewritten.

Links become ``author_links``. They are kept apart from ``artifact_urls``,
which also decide which records are the same work: an author's link is shown,
never used to merge records.

A corrected description replaces ``summary`` only while the sighting still
carries the text the author corrected (``summary_was``). If the source later
publishes a new description, the correction stops applying instead of hiding
it. A corrected sighting is marked ``summary_corrected``; the source's wording
stays in the committed snapshot. A corrected title works the same way, with
``title_was`` and ``title_corrected``, and so do corrected authors, with
``authors_was`` (empty when the source named none) and ``authors_corrected``
(#1880).

Licences become ``author_licenses``, one entry per file or subset, with the
pinned document they come from as ``author_licenses_source``.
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


def _https(url: str) -> bool:
    parsed = urlparse(url)
    return parsed.scheme == "https" and bool(parsed.netloc)


def _words(text: Any) -> str:
    return " ".join(str(text or "").split())


def load_record_corrections(path: Path) -> dict[tuple[str, str], dict[str, Any]]:
    """(source, source_id) -> the corrections the record's author asked for.

    Each value holds ``links`` (possibly empty) and, when the entry gives
    them, ``title``/``title_was``, ``authors``/``authors_was``,
    ``summary``/``summary_was`` and
    ``licenses``/``licenses_source``.
    """
    if not path.exists():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    corrections: dict[tuple[str, str], dict[str, Any]] = {}
    for index, entry in enumerate(data.get("records") or []):
        label = f"{path}: records[{index}]"
        source, source_id = str(entry.get("source") or ""), str(entry.get("source_id") or "")
        if not source or not source_id:
            raise RecordLinksError(f"{label} needs source and source_id")
        if not entry.get("requested_by") or not entry.get("issue"):
            raise RecordLinksError(f"{label} needs requested_by and issue")
        if (source, source_id) in corrections:
            raise RecordLinksError(f"{label} repeats {source} {source_id}")
        record: dict[str, Any] = {"links": []}
        for link in entry.get("links") or []:
            url, text = str(link.get("url") or ""), str(link.get("label") or "")
            if not _https(url) or not text:
                raise RecordLinksError(f"{label} has a link without an https url and a label")
            record["links"].append({"label": text, "url": url})
        title, title_was = _words(entry.get("title")), _words(entry.get("title_was"))
        if bool(title) != bool(title_was):
            raise RecordLinksError(f"{label} needs both title and title_was")
        if title:
            record["title"], record["title_was"] = title, title_was
        if "authors" in entry or "authors_was" in entry:
            authors = [_words(name) for name in entry.get("authors") or []]
            if not authors or not all(authors) or "authors_was" not in entry:
                raise RecordLinksError(f"{label} needs authors and authors_was")
            record["authors"] = authors
            record["authors_was"] = [_words(name) for name in entry.get("authors_was") or []]
        summary, summary_was = _words(entry.get("summary")), _words(entry.get("summary_was"))
        if bool(summary) != bool(summary_was):
            raise RecordLinksError(f"{label} needs both summary and summary_was")
        if summary:
            record["summary"], record["summary_was"] = summary, summary_was
        licenses = []
        for licence in entry.get("licenses") or []:
            applies_to, name = _words(licence.get("applies_to")), _words(licence.get("license"))
            if not applies_to or not name:
                raise RecordLinksError(f"{label} has a licence without applies_to and license")
            licenses.append(
                {"applies_to": applies_to, "license": name}
                | ({"note": _words(licence["note"])} if licence.get("note") else {})
            )
        source_url = str(entry.get("licenses_source") or "")
        if licenses and not _https(source_url):
            raise RecordLinksError(f"{label} needs an https licenses_source for its licences")
        if licenses:
            record["licenses"], record["licenses_source"] = licenses, source_url
        if not record["links"] and not {"title", "authors", "summary", "licenses"} & set(record):
            raise RecordLinksError(f"{label} lists no links, title, authors, summary or licences")
        corrections[(source, source_id)] = record
    return corrections


def load_record_links(path: Path) -> dict[tuple[str, str], list[dict[str, str]]]:
    """(source, source_id) -> the record's author links, in file order."""
    return {
        key: record["links"]
        for key, record in load_record_corrections(path).items()
        if record["links"]
    }


@cache
def _default_corrections() -> dict[tuple[str, str], dict[str, Any]]:
    return load_record_corrections(DEFAULT_RECORD_LINKS_PATH)


def _key(item: dict[str, Any]) -> tuple[str, str]:
    return (str(item.get("source") or ""), str(item.get("source_id") or ""))


def add_author_links(
    item: dict[str, Any],
    links: dict[tuple[str, str], list[dict[str, str]]] | None = None,
) -> None:
    """Join a sighting's author links, if the file lists its record."""
    if links is None:
        found = (_default_corrections().get(_key(item)) or {}).get("links")
    else:
        found = links.get(_key(item))
    if found:
        item["author_links"] = [dict(link) for link in found]


def apply_author_corrections(
    item: dict[str, Any],
    corrections: dict[tuple[str, str], dict[str, Any]] | None = None,
) -> None:
    """Join a sighting's author links, corrected title, authors and description, and licences."""
    record = (corrections if corrections is not None else _default_corrections()).get(_key(item))
    if not record:
        return
    if record["links"]:
        item["author_links"] = [dict(link) for link in record["links"]]
    if "title" in record and _words(item.get("title")) == record["title_was"]:
        item["title"] = record["title"]
        item["title_corrected"] = True
    if (
        "authors" in record
        and [_words(name) for name in item.get("authors") or []] == record["authors_was"]
    ):
        item["authors"] = list(record["authors"])
        item["authors_corrected"] = True
    if "summary" in record and _words(item.get("summary")) == record["summary_was"]:
        item["summary"] = record["summary"]
        item["summary_corrected"] = True
    if "licenses" in record:
        item["author_licenses"] = [dict(licence) for licence in record["licenses"]]
        item["author_licenses_source"] = record["licenses_source"]
