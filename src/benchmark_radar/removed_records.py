"""Records removed from the radar at their authors' request.

`data/removed_records.yml` lists each one by the URL of its page. The pipeline
drops a fetched record whose own page is listed before deduplication, so a
later crawl cannot publish it again and a merge cannot hide it inside another
record (issue #1438). It also strips listed pages from the links of records it
keeps, so no published record points at a removed page.

Pages are compared by the same exact artifact identity deduplication uses
(`corpus.exact_artifact_keys`): a Hugging Face dataset and a Space that share
an `owner/name` stay distinct, an OpenReview forum keeps its `?id=`, and a page
with no recognised identifier is compared by its canonical URL, which drops
tracking parameters, the fragment and a trailing slash. A record that only
mentions a removed page in its text is not affected.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import yaml

from .corpus import exact_artifact_keys

DEFAULT_REMOVED_RECORDS_PATH = Path("data/removed_records.yml")


class RemovedRecordsError(ValueError):
    """The removal list is malformed."""


def _canonical(url: str) -> str:
    # Imported here because the pipeline imports this module.
    from .pipeline import canonical_url

    return canonical_url(url)


def page_identity(
    url: str | None, source: str | None = None, source_id: str | None = None
) -> frozenset[str]:
    """The exact identities of a record's own page, never of the pages it links."""
    if not url and not source_id:
        return frozenset()
    record = {
        "url": _canonical(url).casefold() if url else "",
        "source": source or "",
        "source_id": source_id or "",
    }
    # A removed Zenodo version names that version alone, not every version
    # of its deposit (#1367).
    return frozenset(exact_artifact_keys(record, versions=False))


def load_removed_records(path: Path = DEFAULT_REMOVED_RECORDS_PATH) -> list[dict[str, Any]]:
    # The pipeline runs from the repository root, like the other data files'
    # readers. A missing list would silently publish removed records again, so
    # its absence is an error rather than an empty list.
    if not path.exists():
        raise RemovedRecordsError(f"{path}: removal list not found")
    document = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    records = document.get("records") or []
    if not isinstance(records, list):
        raise RemovedRecordsError(f"{path}: `records` must be a list")
    for index, record in enumerate(records):
        url = record.get("url") if isinstance(record, dict) else None
        if not isinstance(url, str) or not urlsplit(url).netloc:
            raise RemovedRecordsError(f"{path}: record {index} needs a page `url`")
        if not record.get("issue"):
            raise RemovedRecordsError(f"{path}: record {index} needs the `issue` of the request")
    return records


def removal_keys(records: list[dict[str, Any]]) -> frozenset[str]:
    keys: set[str] = set()
    for record in records:
        keys |= page_identity(str(record["url"]))
    return frozenset(keys)


@lru_cache(maxsize=1)
def _default_keys() -> frozenset[str]:
    return removal_keys(load_removed_records())


def is_removed_on_request(
    url: str | None,
    source: str | None = None,
    source_id: str | None = None,
    *,
    keys: frozenset[str] | None = None,
) -> bool:
    """Whether a record's own page is one removed at its author's request."""
    removed = keys if keys is not None else _default_keys()
    return bool(page_identity(url, source, source_id) & removed)
