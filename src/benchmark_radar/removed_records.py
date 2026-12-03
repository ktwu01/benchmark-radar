"""Records removed from the radar at their authors' request.

`data/removed_records.yml` lists each one by the URL of its page. The pipeline
suppresses a fetched record that names one of those pages before selection, so
a later crawl cannot publish it again (issue #1438). Matching is on the exact
page, compared without scheme, `www.`, case or a trailing slash: a record
that only mentions the removed page in its text is not affected.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import yaml

DEFAULT_REMOVED_RECORDS_PATH = Path("data/removed_records.yml")

# The suppression reason recorded on a removed record. Counted apart from the
# low-value rules, because a removal is the author's decision, not a taxonomy
# judgement.
REMOVED_ON_REQUEST_LABEL = "removed at the author's request"


class RemovedRecordsError(ValueError):
    """The removal list is malformed."""


def page_key(url: str) -> str:
    """The comparable form of a page URL: host and path, lowercased."""
    parts = urlsplit(url.strip())
    host = parts.netloc.lower().removeprefix("www.")
    path = parts.path.rstrip("/").lower()
    return f"{host}{path}"


def _host(url: str) -> str:
    return urlsplit(url.strip()).netloc.lower().removeprefix("www.")


def _source_key(url: str) -> tuple[str, str] | None:
    """The host and `owner/name` id a Hugging Face or GitHub record carries."""
    host = _host(url)
    segments = [segment for segment in urlsplit(url.strip()).path.split("/") if segment]
    if host == "huggingface.co" and segments[:1] in (["datasets"], ["spaces"]):
        segments = segments[1:]
    if host in {"huggingface.co", "github.com"} and len(segments) >= 2:
        return host, "/".join(segments[:2]).lower()
    return None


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


@lru_cache(maxsize=1)
def _default_keys() -> tuple[frozenset[str], frozenset[tuple[str, str]]]:
    return removal_keys(load_removed_records())


def removal_keys(
    records: list[dict[str, Any]],
) -> tuple[frozenset[str], frozenset[tuple[str, str]]]:
    pages = frozenset(page_key(str(record["url"])) for record in records)
    sources = frozenset(
        key for key in (_source_key(str(record["url"])) for record in records) if key
    )
    return pages, sources


def is_removed_on_request(
    url: str | None,
    source_id: str | None = None,
    *,
    keys: tuple[frozenset[str], frozenset[tuple[str, str]]] | None = None,
) -> bool:
    """Whether a record names a removed page, by its URL or by its source id.

    The id is compared together with the host of the record's own URL, so a
    GitHub repository that shares an `owner/name` with a removed Hugging Face
    dataset is not affected.
    """
    pages, sources = keys if keys is not None else _default_keys()
    if not url:
        return False
    if page_key(url) in pages:
        return True
    return bool(source_id) and (_host(url), str(source_id).strip().lower()) in sources
