from __future__ import annotations

import math
import os
import re
import time
import xml.etree.ElementTree as ET
from collections import defaultdict
from collections.abc import Iterable
from datetime import UTC, date, datetime, timedelta
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlsplit

import yaml

from .describe import (
    clean_card_text,
    github_summary,
    huggingface_summary,
    inherited_short_descriptions,
    strip_title_echo,
)
from .http import get_json, get_text
from .models import REVIEWED_BACKFILL_PARSER, RadarItem, digest_evidence_version
from .priority_organizations import load_priority_github_organizations
from .requested_repositories import load_requested_github_repositories


class ConnectorPayloadError(ValueError):
    """Raised when a source returns a successful but incompatible payload."""


FUTURE_TIMESTAMP_TOLERANCE = timedelta(minutes=5)
# A record is quarantined as future-dated only when it is more than a day ahead
# of the collection clock. Civil time zones run up to UTC+14, so a record that
# carries its uploader's local date or wall-clock time (a Beijing upload read
# as UTC, a date-only field) can sit many hours ahead of a UTC runner while
# being current. The five-minute query bound above discarded such records
# (#907); only values a full day ahead are treated as malformed.
FUTURE_QUARANTINE_TOLERANCE = timedelta(days=1)
GITHUB_RELEASE_PARSER_VERSION = "github-releases/4"


def _reported_metrics(payload: dict[str, Any], **fields: str) -> dict[str, float]:
    """Emit reported counters; absent/null/blank values are not measurements."""
    metrics = {}
    for metric, field in fields.items():
        value = payload.get(field)
        if value is None or (isinstance(value, str) and not value.strip()):
            continue
        metrics[metric] = float(value)
    return metrics


def _release_download_metrics(
    row: dict[str, Any], assets: list[dict[str, Any]]
) -> dict[str, float]:
    # A reported empty asset list measures zero downloads. Missing assets or
    # any unreported asset counter leave the total unknown, not a partial sum.
    if row.get("assets") is None:
        return {}
    counts = [_reported_metrics(asset, downloads="download_count") for asset in assets]
    if any("downloads" not in count for count in counts):
        return {}
    return {"downloads": sum(count["downloads"] for count in counts)}


def _xml_local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _feed_child(element: ET.Element, name: str) -> ET.Element | None:
    return next((child for child in element if _xml_local_name(child.tag) == name), None)


def _feed_text(element: ET.Element, *names: str) -> str:
    for name in names:
        child = _feed_child(element, name)
        if child is not None:
            text = " ".join("".join(child.itertext()).split())
            if text:
                return text
    return ""


def _feed_date(value: str) -> datetime | None:
    if not value:
        return None
    parsed = _optional_date(value)
    if parsed is not None:
        return parsed
    try:
        return parsedate_to_datetime(value).astimezone(UTC)
    except (TypeError, ValueError, OverflowError):
        return None


def _feed_link(entry: ET.Element) -> str:
    # RSS puts the URL in the node text; Atom uses an href attribute and may
    # include alternate, self, and enclosure links.
    for child in entry:
        if _xml_local_name(child.tag) != "link":
            continue
        href = str(child.get("href") or child.text or "").strip()
        if href and child.get("rel", "alternate") == "alternate":
            return href
    return ""


def fetch_first_party_feeds(config: dict[str, Any], since: datetime, limit: int) -> list[RadarItem]:
    """Collect relevant announcements from an explicit first-party RSS/Atom allowlist."""
    keywords = [
        str(value).casefold()
        for value in config.get(
            "keywords",
            [
                "benchmark",
                "evaluation",
                "evals",
                "leaderboard",
                "dataset",
                "test set",
                "data contamination",
            ],
        )
        if str(value).strip()
    ]
    feeds = config.get("feeds") or []
    if not isinstance(feeds, list):
        raise ConnectorPayloadError("First-party feeds must be an array")
    validated_feeds: list[dict[str, Any]] = []
    for feed in feeds:
        if not isinstance(feed, dict) or not feed.get("name") or not feed.get("url"):
            raise ConnectorPayloadError("First-party feed is missing name or url")
        validated_feeds.append(feed)

    found: dict[str, RadarItem] = {}
    failures: list[Exception] = []
    healthy_feeds = 0
    for feed in validated_feeds:
        name = str(feed["name"]).strip()
        feed_url = str(feed["url"]).strip()
        # Broad publisher feeds carry unrelated engineering posts that still hit a
        # generic term like "benchmark". `require_any` narrows those feeds to the
        # AI domain without loosening the shared keyword gate for everything else.
        require_any = [
            str(value).casefold() for value in (feed.get("require_any") or []) if str(value).strip()
        ]
        feed_found: dict[str, RadarItem] = {}
        try:
            root = ET.fromstring(get_text(feed_url, **_request_options(config)))
            root_name = _xml_local_name(root.tag)
            if root_name == "rss":
                channel = _feed_child(root, "channel")
                entries = (
                    []
                    if channel is None
                    else [child for child in channel if _xml_local_name(child.tag) == "item"]
                )
            elif root_name == "feed":
                entries = [child for child in root if _xml_local_name(child.tag) == "entry"]
            else:
                raise ConnectorPayloadError(f"{name} returned an incompatible feed document")
            for entry in entries:
                title = _feed_text(entry, "title")
                summary = clean_card_text(_feed_text(entry, "description", "summary", "content"))
                haystack = f"{title} {summary}".casefold()
                if not title or (keywords and not any(keyword in haystack for keyword in keywords)):
                    continue
                if require_any and not any(keyword in haystack for keyword in require_any):
                    continue
                # Some first-party feeds publish site-relative entry links.
                # Resolving them against the feed URL keeps the item URL
                # absolute, which the snapshot and corpus schemas both require.
                # An absent link stays empty so the missing-field check below
                # still catches it, which urljoin would otherwise mask by
                # returning the feed's own URL.
                link = _feed_link(entry)
                url = urljoin(feed_url, link) if link else ""
                source_id = _feed_text(entry, "id", "guid") or url
                published = _feed_date(_feed_text(entry, "published", "pubDate", "date"))
                updated = _feed_date(_feed_text(entry, "updated")) or published
                activity = updated or published
                if not url or not source_id or published is None or activity is None:
                    raise ConnectorPayloadError(f"{name} feed item is missing required fields")
                identity = f"{name}:{source_id}"
                if activity < since or _reject_future(config, identity, published, updated):
                    continue
                feed_found[identity] = RadarItem(
                    source="First-party feed",
                    source_id=identity,
                    title=title,
                    url=url,
                    published_at=published,
                    updated_at=updated,
                    summary=summary,
                    event_kind="updated" if updated > published else "released",
                    organizations=[name],
                    raw={"xml": ET.tostring(entry, encoding="unicode")},
                    parser_version="first-party-rss-atom/1",
                )
        except Exception as error:
            warnings = config.setdefault("_source_warnings", [])
            warnings.append(f"{name}: {type(error).__name__}: {error}")
            failures.append(error)
            continue
        healthy_feeds += 1
        found.update(feed_found)
    if validated_feeds and healthy_feeds == 0:
        raise failures[0]
    return sorted(
        found.values(),
        key=lambda item: (item.updated_at or item.published_at, item.source_id),
        reverse=True,
    )[:limit]


class _AgentStudiesLinkParser(HTMLParser):
    """Collect study links from Agent Studies' public index page."""

    def __init__(self) -> None:
        super().__init__()
        self.links: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "a":
            return
        href = dict(attrs).get("href") or ""
        match = re.fullmatch(r"/studies/([^/]+)/", href)
        if match and match.group(1) not in self.links:
            self.links.append(match.group(1))


def _agent_studies_date(value: Any) -> datetime | None:
    """Parse Agent Studies' ISO dates, including its year-month result dates."""
    text = str(value or "").strip()
    if re.fullmatch(r"\d{4}-\d{2}", text):
        text += "-01"
    return _optional_date(text)


def fetch_agent_studies(
    config: dict[str, Any],
    since: datetime,
    limit: int,
) -> list[RadarItem]:
    """Import benchmark records from every benchmark study on Agent Studies."""
    index_url = str(config.get("index_url") or "https://agentstudies.org/").strip()
    study_terms = [
        str(term).casefold()
        for term in config.get("study_title_keywords", ["benchmark"])
        if str(term).strip()
    ]
    html = get_text(index_url, **_request_options(config))
    parser = _AgentStudiesLinkParser()
    parser.feed(html)
    if not parser.links:
        raise ConnectorPayloadError("Agent Studies index contains no study links")

    found: dict[str, RadarItem] = {}
    for slug in parser.links:
        study_url = urljoin(index_url, f"/studies/{slug}/")
        payload = _payload_dict(
            get_json(f"{study_url.rstrip('/')}.json", **_request_options(config)),
            "Agent Studies",
        )
        title = str(payload.get("title") or "").strip()
        if not title or (study_terms and not any(term in title.casefold() for term in study_terms)):
            continue
        records = payload.get("records")
        if not isinstance(records, list) or not all(isinstance(row, dict) for row in records):
            continue
        for row in records:
            record_id = str(row.get("id") or "").strip()
            name = str(row.get("name") or "").strip()
            if not record_id or not name:
                continue
            latest = row.get("latestResults")
            latest = latest if isinstance(latest, dict) else {}
            published = _agent_studies_date(row.get("publishDate"))
            activity = max(
                (
                    value
                    for value in (
                        _agent_studies_date(row.get("updated")),
                        _agent_studies_date(row.get("added")),
                        _agent_studies_date(latest.get("date")),
                        published,
                    )
                    if value is not None
                ),
                default=None,
            )
            published_basis = published_value = None
            if published is None:
                published, published_basis = activity, "activity"
            elif re.fullmatch(r"\d{4}-\d{2}", str(row["publishDate"]).strip()):
                published_basis, published_value = "month", str(row["publishDate"]).strip()
            if published is None or activity is None:
                continue
            source_id = f"{slug}:{record_id}"
            if activity < since or _reject_future(config, source_id, published, activity):
                continue
            sources = row.get("sources") or []
            if not isinstance(sources, list) or not all(isinstance(item, dict) for item in sources):
                raise ConnectorPayloadError(f"Agent Studies record {source_id} has invalid sources")
            source_urls = [
                str(source.get("url") or "").strip()
                for source in sources
                if str(source.get("url") or "").startswith(("https://", "http://"))
            ]
            authors = [
                str(author.get("name") or "").strip()
                for author in row.get("authors") or []
                if isinstance(author, dict) and str(author.get("name") or "").strip()
            ]
            organizations = list(
                dict.fromkeys(
                    str(affiliation).strip()
                    for author in row.get("authors") or []
                    if isinstance(author, dict)
                    for affiliation in author.get("affiliations") or []
                    if str(affiliation).strip()
                )
            )
            study_meta = {k: v for k, v in payload.items() if k != "records"}
            primary_url = source_urls[0] if source_urls else f"{study_url}?record={record_id}"
            # Keep secondary entries from row["sources"] in raw["record"]["sources"]
            # rather than artifact_urls: studies list downstream evaluation papers
            # and system cards alongside primary links (e.g. KernelBench citing
            # AutoTuneBench), and copying them into artifact_urls would cause
            # pipeline.deduplicate() to merge unrelated benchmarks.
            found[source_id] = RadarItem(
                source="Agent Studies",
                source_id=source_id,
                title=name,
                url=primary_url,
                published_at=published,
                updated_at=activity,
                published_basis=published_basis,
                published_source_value=published_value,
                summary=clean_card_text(str(row.get("summary") or "")),
                # A release has a publication date, as for GitHub and Hugging Face.
                event_kind=(
                    "updated"
                    if published_basis == "activity" or activity > published
                    else "released"
                ),
                authors=authors,
                organizations=organizations,
                artifact_urls=[],
                source_tags=[f"agent-studies:{slug}"],
                raw={"study": study_meta, "record": row, "study_url": study_url},
                parser_version="agent-studies-json/1",
            )
    return sorted(
        found.values(),
        key=lambda item: (item.updated_at or item.published_at, item.source_id),
        reverse=True,
    )


def _collection_clock(config: dict[str, Any]) -> datetime:
    collection_now = config.get("_collection_now")
    if not isinstance(collection_now, datetime):
        collection_now = datetime.now(UTC)
    return collection_now.astimezone(UTC)


def _latest_allowed(config: dict[str, Any]) -> datetime:
    return _collection_clock(config) + FUTURE_TIMESTAMP_TOLERANCE


def _reject_future(
    config: dict[str, Any],
    identity: str,
    *timestamps: datetime | None,
) -> bool:
    latest = _collection_clock(config) + FUTURE_QUARANTINE_TOLERANCE
    if not any(value is not None and value > latest for value in timestamps):
        return False
    identities = config.setdefault("_future_rejection_ids", set())
    identities.add(identity)
    config["_future_rejections"] = len(identities)
    return True


def _payload_dict(payload: Any, source: str) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ConnectorPayloadError(f"{source} returned a non-object payload")
    return payload


def _payload_rows(payload: Any, key: str, source: str) -> list[dict[str, Any]]:
    parsed = _payload_dict(payload, source)
    if key not in parsed:
        raise ConnectorPayloadError(f"{source} response is missing {key}")
    value = parsed[key]
    if not isinstance(value, list) or not all(isinstance(row, dict) for row in value):
        raise ConnectorPayloadError(f"{source} returned invalid {key}")
    return value


def _request_options(config: dict[str, Any]) -> dict[str, Any]:
    return {
        "attempts": int(config.get("attempts", 3)),
        "timeout": float(config.get("timeout_seconds", 30)),
    }


def _openreview_value(content: dict[str, Any], key: str, default: Any = None) -> Any:
    value = content.get(key, default)
    if isinstance(value, dict) and "value" in value:
        return value["value"]
    return value


def _openreview_content(content: dict[str, Any], key: str, default: Any = None) -> Any:
    value = content.get(key)
    if isinstance(value, dict):
        return _openreview_value(value, "value", default)
    return value or default


def _milliseconds(value: Any) -> datetime | None:
    if value in (None, ""):
        return None
    try:
        return datetime.fromtimestamp(float(value) / 1000, tz=UTC)
    except (TypeError, ValueError, OSError):
        return None


def _optional_date(value: str | None) -> datetime | None:
    """Parse a timestamp, or report its absence rather than inventing one."""
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        # Date-only API values are naive. Calling astimezone() on one otherwise
        # interprets it in the runner's local timezone, so the same record moves
        # by several hours between a laptop and GitHub's UTC runner.
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=UTC)
        return parsed.astimezone(UTC)
    except (TypeError, ValueError):
        return None


def _arxiv_source_id(value: str) -> str:
    identifier = value.rsplit("/", 1)[-1].replace("oai:arXiv.org:", "")
    return re.sub(r"v\d+$", "", identifier)


_ARXIV_NEW_STYLE_ID = re.compile(r"\d{4}\.\d{4,5}")
_BACKFILL_FIELDS = frozenset(
    {"id", "url", "title", "published_at", "updated_at", "abstract_excerpt", "requested_in"}
)


def _backfill_time(value: Any) -> datetime | None:
    """A reviewed row's date: a YAML date, or an ISO date or UTC timestamp string."""
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day, tzinfo=UTC)
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _backfill_row_error(row: Any, *, seen: set[str], now: datetime) -> str | None:
    if not isinstance(row, dict):
        return "is not a mapping"
    unknown = sorted(set(row) - _BACKFILL_FIELDS)
    if unknown:
        return f"has unknown field(s) {', '.join(unknown)}"
    if not isinstance(row.get("id"), str):
        # An unquoted 2602.16763 loads as a float, and 2602.10000 as 2602.1.
        return 'id must be a quoted string, e.g. "2602.16763"'
    identifier = row["id"].strip()
    if not _ARXIV_NEW_STYLE_ID.fullmatch(identifier):
        return f"id {identifier!r} is not a bare arXiv id such as 2602.16763"
    if identifier in seen:
        return f"repeats id {identifier}"
    if row.get("url") != f"https://arxiv.org/abs/{identifier}":
        return f"url must be https://arxiv.org/abs/{identifier}"
    for name in ("title", "abstract_excerpt", "requested_in"):
        if not isinstance(row.get(name), str) or not row[name].strip():
            return f"has no {name}"
    published = _backfill_time(row.get("published_at"))
    updated = _backfill_time(row.get("updated_at"))
    if published is None or updated is None:
        return "needs published_at and updated_at as dates"
    if updated < published:
        return "has updated_at before published_at"
    if updated > now + FUTURE_TIMESTAMP_TOLERANCE:
        return "is dated in the future"
    return None


def load_reviewed_arxiv_backfill(path: Path, *, now: datetime) -> tuple[list[RadarItem], list[str]]:
    """Hand-reviewed arXiv papers the forward-only feed can never deliver (#585).

    The category feed only announces new submissions, so a paper posted before
    collection began never enters the corpus. Each row here is checked against
    its arXiv abstract page and names the request that asked for it.

    The arXiv source is required, so nothing in this file may fail the daily
    run: an unreadable file or a bad row becomes a warning on arXiv's health and
    the rest still load. tests/test_arxiv_backfill.py fails CI on the committed
    file instead.

    Rows carry event_kind "discovered": the paper was found today, not released
    today, so Latest releases, the radar-score share cards and the released-only
    trend counts leave it out. The model briefing and the cards drawn from it
    skip it by its parser_version (models.is_reviewed_backfill).
    """
    try:
        payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as error:
        return [], [f"Reviewed backfill skipped: cannot read {path.name} ({error})"]
    if not isinstance(payload, dict) or not isinstance(payload.get("records"), list):
        return [], [f"Reviewed backfill skipped: {path.name} has no records list"]
    items: list[RadarItem] = []
    warnings: list[str] = []
    seen: set[str] = set()
    for position, row in enumerate(payload["records"], start=1):
        problem = _backfill_row_error(row, seen=seen, now=now)
        if problem:
            warnings.append(f"Reviewed backfill row {position} skipped: {problem}")
            continue
        identifier = row["id"].strip()
        seen.add(identifier)
        items.append(
            RadarItem(
                source="arXiv",
                source_id=identifier,
                title=" ".join(row["title"].split()),
                url=row["url"],
                published_at=_backfill_time(row["published_at"]),
                updated_at=_backfill_time(row["updated_at"]),
                summary=" ".join(row["abstract_excerpt"].split()),
                event_kind="discovered",
                raw={"reviewed_backfill": {**row, "id": identifier}},
                parser_version=REVIEWED_BACKFILL_PARSER,
            )
        )
    return items, warnings


def _fetch_arxiv_rss(
    config: dict[str, Any],
    *,
    overlap_since: datetime,
    limit: int,
) -> list[RadarItem]:
    namespaces = {
        "arxiv": "http://arxiv.org/schemas/atom",
        "dc": "http://purl.org/dc/elements/1.1/",
    }
    keywords = [
        str(keyword).casefold()
        for keyword in config.get(
            "rss_keywords",
            [
                "benchmark",
                "evaluation",
                "leaderboard",
                "dataset",
                "test set",
                "data contamination",
                "benchmark leakage",
                "data quality",
            ],
        )
    ]
    found: dict[str, RadarItem] = {}
    for category in config.get("rss_categories", ["cs.AI", "cs.CL", "cs.CV"]):
        root = ET.fromstring(get_text(f"https://rss.arxiv.org/rss/{category}"))
        channel = root.find("channel") if root.tag == "rss" else None
        if channel is None:
            raise ConnectorPayloadError("arXiv RSS returned an incompatible document")
        for entry in channel.findall("item"):
            title = " ".join((entry.findtext("title") or "").split())
            description = " ".join((entry.findtext("description") or "").split())
            published_text = entry.findtext("pubDate")
            url = (entry.findtext("link") or "").replace("http:", "https:")
            guid = entry.findtext("guid") or url
            source_id = _arxiv_source_id(guid)
            if not title or not description or not published_text or not url or not source_id:
                raise ConnectorPayloadError("arXiv RSS item is missing required fields")
            if keywords and not any(
                keyword in f"{title} {description}".casefold() for keyword in keywords
            ):
                continue
            published = parsedate_to_datetime(published_text).astimezone(UTC)
            if published < overlap_since or _reject_future(config, source_id, published):
                continue
            announce_type = (
                entry.findtext("arxiv:announce_type", namespaces=namespaces) or ""
            ).casefold()
            summary = (
                description.split("Abstract:", 1)[-1].strip()
                if "Abstract:" in description
                else description
            )
            creators = entry.findtext("dc:creator", namespaces=namespaces) or ""
            found[source_id] = RadarItem(
                source="arXiv",
                source_id=source_id,
                title=title,
                url=url,
                published_at=published,
                updated_at=published,
                summary=summary,
                event_kind="updated" if announce_type == "replace" else "released",
                authors=[author.strip() for author in creators.split(",") if author.strip()],
                raw={"xml": ET.tostring(entry, encoding="unicode")},
                parser_version="arxiv-rss/1",
            )
    return sorted(
        found.values(),
        key=lambda item: (item.updated_at or item.published_at, item.source_id),
        reverse=True,
    )[:limit]


def fetch_arxiv(config: dict[str, Any], since: datetime, limit: int) -> list[RadarItem]:
    namespace = {"atom": "http://www.w3.org/2005/Atom"}
    found: dict[str, RadarItem] = {}
    # arXiv's Atom `published` timestamp is the v1 submission time, not the
    # announcement time. A strict 48-hour cutoff misses papers submitted before
    # a weekend and announced afterward, so fetch an explicit overlap and use
    # durable discovery state in the pipeline to suppress repeats.
    overlap_since = since - timedelta(hours=int(config.get("overlap_hours", 120)))
    queries = config.get("queries", [])
    request_delay = float(config.get("request_delay_seconds", 3))
    atom_error: Exception | None = None
    if config.get("atom_enabled", True):
        try:
            for query_index, query in enumerate(queries):
                if query_index and request_delay > 0:
                    time.sleep(request_delay)
                xml = get_text(
                    "https://export.arxiv.org/api/query",
                    params={
                        "search_query": (
                            f"({query}) AND lastUpdatedDate:"
                            f"[{overlap_since:%Y%m%d%H%M} TO "
                            f"{_latest_allowed(config):%Y%m%d%H%M}]"
                        ),
                        "start": 0,
                        "max_results": limit,
                        "sortBy": "lastUpdatedDate",
                        "sortOrder": "descending",
                    },
                )
                root = ET.fromstring(xml)
                for entry in root.findall("atom:entry", namespace):
                    url = (entry.findtext("atom:id", namespaces=namespace) or "").replace(
                        "http:", "https:"
                    )
                    source_id = _arxiv_source_id(url)
                    title = " ".join(
                        (entry.findtext("atom:title", namespaces=namespace) or "").split()
                    )
                    published = _optional_date(
                        entry.findtext("atom:published", namespaces=namespace)
                    )
                    updated = _optional_date(entry.findtext("atom:updated", namespaces=namespace))
                    if (
                        not url
                        or not source_id
                        or not title
                        or published is None
                        or updated is None
                    ):
                        raise ConnectorPayloadError("arXiv Atom item is missing required fields")
                    if max(published, updated) < overlap_since or _reject_future(
                        config, source_id, published, updated
                    ):
                        continue
                    summary = " ".join(
                        (entry.findtext("atom:summary", namespaces=namespace) or "").split()
                    )
                    authors = [
                        name.text or ""
                        for name in entry.findall("atom:author/atom:name", namespace)
                        if name.text
                    ]
                    found[source_id] = RadarItem(
                        source="arXiv",
                        source_id=source_id,
                        title=title,
                        url=url,
                        published_at=published,
                        updated_at=updated,
                        summary=summary,
                        event_kind="updated" if updated > published else "released",
                        authors=authors,
                        raw={"xml": ET.tostring(entry, encoding="unicode")},
                        parser_version="arxiv-atom/1",
                    )
        except Exception as error:
            atom_error = error

    atom_ids = set(found)
    if atom_error or not found:
        try:
            rss_items = _fetch_arxiv_rss(
                config,
                overlap_since=overlap_since,
                limit=limit,
            )
        except Exception as error:
            if not found:
                raise
            config.setdefault("_source_warnings", []).append(
                f"arXiv RSS fallback: {type(error).__name__}: {error}"
            )
            rss_items = []
        # A later query failing does not invalidate evidence already returned
        # by earlier queries. RSS covers only recent announcements, so replacing
        # the Atom results with it loses older papers updated in the overlap.
        for item in rss_items:
            found.setdefault(item.source_id, item)
        if atom_error:
            if not found:
                raise atom_error
            config.setdefault("_source_warnings", []).append(
                f"arXiv Atom: {type(atom_error).__name__}: {atom_error}"
            )
    # RSS supplements successful queries; the source cap must not let newer
    # announcements evict the Atom evidence the fallback is meant to preserve.
    return sorted(
        found.values(),
        key=lambda item: (
            item.source_id in atom_ids,
            item.updated_at or item.published_at,
            item.source_id,
        ),
        reverse=True,
    )[:limit]


def fetch_huggingface(config: dict[str, Any], since: datetime, limit: int) -> list[RadarItem]:
    found: dict[tuple[str, str], RadarItem] = {}
    for kind in config.get("kinds", ["datasets"]):
        for search in config.get("searches", []):
            rows = get_json(
                f"https://huggingface.co/api/{kind}",
                params={
                    "search": search,
                    "sort": "lastModified",
                    "direction": -1,
                    # The Hub API has no upper-date filter. Fetch extra rows so
                    # malformed future timestamps cannot consume the local cap
                    # before they are rejected below.
                    "limit": min(1000, max(limit * 2, limit + 50)),
                    "full": "true",
                },
            )
            if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
                raise ConnectorPayloadError("Hugging Face Hub returned a non-array payload")
            for row in rows:
                item_id = row.get("id") or row.get("modelId")
                if not item_id:
                    continue
                # An undated repo is skipped rather than dated "now": the
                # substitution both invented freshness and slipped past the
                # `since` check below, which is what it was meant to enforce.
                created = _optional_date(row.get("createdAt"))
                changed = _optional_date(row.get("lastModified")) or created
                if (
                    changed is None
                    or changed < since
                    or _reject_future(config, str(item_id), created, changed)
                ):
                    continue
                found[(kind, item_id)] = RadarItem(
                    source="Hugging Face",
                    source_id=item_id,
                    title=item_id,
                    url=f"https://huggingface.co/{kind}/{item_id}",
                    published_at=created or changed,
                    updated_at=changed,
                    published_basis=None if created else "activity",
                    # Never synthesize prose here: `score_item` reads `summary`,
                    # so a template would let the pipeline score itself on its
                    # own words. "" means the repo shipped no card.
                    summary=huggingface_summary(row, item_id),
                    event_kind=(
                        "released" if created is not None and created >= since else "updated"
                    ),
                    metrics=_reported_metrics(row, downloads="downloads", likes="likes"),
                    raw=row,
                    parser_version="huggingface-hub/2",
                )
    _clear_inherited_short_descriptions(found.values())
    # `limit` is applied per request, and this fetcher issues one per kind per
    # search, so the union could reach kinds x searches x limit. Trimming to the
    # most recently changed keeps the source's reported count comparable with
    # every other connector's.
    return sorted(
        found.values(), key=lambda item: item.updated_at or item.published_at, reverse=True
    )[:limit]


def _clear_inherited_short_descriptions(items: Iterable[RadarItem]) -> None:
    """Blank a one-line card that an earlier owner's repo published first.

    Only summaries that fell back to `cardData.short_description` are eligible:
    a repo whose card has real prose described itself, while a Space duplicated
    from a popular parent inherits the parent's line and would otherwise publish
    it as its own. Blanking leaves "" for "no description available", which is
    what a repo that shipped no card of its own already reports.
    """
    candidates = [item for item in items if item.summary and not _has_card_prose(item)]
    inherited = inherited_short_descriptions(
        (item.source_id, _short_description(item), _created_at(item)) for item in candidates
    )
    for item in candidates:
        if item.source_id in inherited:
            item.summary = ""


def _has_card_prose(item: RadarItem) -> bool:
    """True when the card body survives the same reduction `huggingface_summary` applies.

    A body that is only the repo's own name reduces to nothing there and the
    summary falls back to the one-line card, so reading the raw field alone
    would exempt those repos from the check they need.
    """
    row = item.raw or {}
    return bool(strip_title_echo(clean_card_text(row.get("description")), item.source_id))


def _short_description(item: RadarItem) -> str:
    """The one-line card as the Hub published it, before any local rendering."""
    card_data = (item.raw or {}).get("cardData")
    if not isinstance(card_data, dict):
        return ""
    return str(card_data.get("short_description") or "")


def _created_at(item: RadarItem) -> datetime | None:
    """The row's own creation date. `published_at` falls back to the update time."""
    return _optional_date((item.raw or {}).get("createdAt"))


def fetch_github(config: dict[str, Any], since: datetime, limit: int) -> list[RadarItem]:
    token = os.getenv("GITHUB_TOKEN")
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    found: dict[str, RadarItem] = {}
    date_filter = since.date().isoformat()
    # The search API returns at most 100 rows per request, so a bare
    # `per_page=limit` silently truncates any query that matches more. Page
    # until the query is exhausted or the per-source limit is reached.
    page_size = 100
    max_pages = max(1, -(-limit // page_size))
    # Search is rate-limited to 10 requests/minute unauthenticated and 30
    # authenticated. Paging every query to exhaustion can exceed that and
    # trip a 403, which fails a required source and aborts the whole run, so
    # bound the total requests and space them out when running tokenless.
    queries = list(config.get("queries", []))
    budget = int(config.get("max_requests", 30 if token else max(8, len(queries))))
    delay = float(config.get("request_delay_seconds", 0 if token else 6.5))
    requests_made = 0
    # Page round-robin rather than query-by-query. Draining the first query to
    # the source limit would spend the whole budget on it and never issue the
    # evaluation, dataset and contamination searches at all, quietly dropping
    # entire topics from the scan.
    exhausted: set[int] = set()
    for page in range(1, max_pages + 1):
        if len(exhausted) == len(queries):
            break
        for index, query in enumerate(queries):
            if index in exhausted or requests_made >= budget:
                continue
            if requests_made and delay > 0:
                time.sleep(delay)
            requests_made += 1
            payload = get_json(
                "https://api.github.com/search/repositories",
                params={
                    "q": (
                        f"{query} pushed:{date_filter}.."
                        f"{_latest_allowed(config).date().isoformat()}"
                    ),
                    "sort": "updated",
                    "order": "desc",
                    "per_page": min(limit, page_size),
                    "page": page,
                },
                headers=headers,
            )
            rows = _payload_rows(payload, "items", "GitHub Search")
            for row in rows:
                full_name = row["full_name"]
                created = _optional_date(row.get("created_at"))
                changed = _optional_date(row.get("pushed_at")) or _optional_date(
                    row.get("updated_at")
                )
                if (
                    changed is None
                    or changed < since
                    or _reject_future(config, full_name, created, changed)
                ):
                    continue
                found[full_name] = RadarItem(
                    source="GitHub",
                    source_id=full_name,
                    title=full_name,
                    url=row["html_url"],
                    published_at=created or changed,
                    updated_at=changed,
                    published_basis=None if created else "activity",
                    summary=github_summary(row),
                    event_kind=(
                        "released" if created is not None and created >= since else "updated"
                    ),
                    metrics=_reported_metrics(row, stars="stargazers_count", forks="forks_count"),
                    raw=row,
                    parser_version="github-search/2",
                )
            if len(rows) < min(limit, page_size):
                exhausted.add(index)
        if requests_made >= budget:
            break
    # Round-robin can overshoot the per-source cap on its final sweep, since
    # every query contributes before the total is known. Trim to the most
    # recently active repositories so `max_items_per_source` stays honest.
    return sorted(
        found.values(), key=lambda item: item.updated_at or item.published_at, reverse=True
    )[:limit]


GITHUB_ORGANIZATIONS_PARSER_VERSION = "github-organizations/2"
GITHUB_REQUESTED_PARSER_VERSION = "github-requested/1"
KAGGLE_DATASETS_PARSER_VERSION = "kaggle-datasets/2"
HUGGINGFACE_PAPERS_PARSER_VERSION = "huggingface-papers/2"


def _github_headers() -> dict[str, str]:
    token = os.getenv("GITHUB_TOKEN")
    return {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        **({"Authorization": f"Bearer {token}"} if token else {}),
    }


def fetch_github_organizations(
    config: dict[str, Any],
    since: datetime,
    limit: int,
) -> list[RadarItem]:
    """Discover newly created repositories from a reviewed organization registry.

    Organization membership only adds an explicit discovery surface. It never
    grants relevance or evidence credit: every repository still flows through
    the same taxonomy, suppression, scoring, and cross-source deduplication as
    a generic GitHub result.
    """
    registry_path = Path(str(config.get("registry_path", "data/priority_github_organizations.yml")))
    organizations = load_priority_github_organizations(registry_path)
    tiers = {str(value).casefold() for value in config.get("tiers", []) if str(value).strip()}
    if tiers:
        organizations = [entry for entry in organizations if entry["tier"] in tiers]
    max_organizations = max(1, int(config.get("max_organizations", len(organizations) or 1)))
    organizations = organizations[:max_organizations]
    page_size = min(100, max(1, int(config.get("page_size", 30))))
    max_pages = max(1, int(config.get("max_pages_per_organization", 1)))
    budget = max(1, int(config.get("max_requests", len(organizations) or 1)))
    headers = _github_headers()
    found: dict[str, RadarItem] = {}
    failures: list[Exception] = []
    healthy_organizations = 0
    requests_made = 0

    for organization in organizations:
        if requests_made >= budget or len(found) >= limit:
            break
        login = organization["login"]
        organization_found: dict[str, RadarItem] = {}
        try:
            for page in range(1, max_pages + 1):
                if requests_made >= budget or len(found) + len(organization_found) >= limit:
                    break
                payload = get_json(
                    f"https://api.github.com/orgs/{login}/repos",
                    params={
                        "type": "public",
                        "sort": "created",
                        "direction": "desc",
                        "per_page": page_size,
                        "page": page,
                    },
                    headers=headers,
                    **_request_options(config),
                )
                requests_made += 1
                if not isinstance(payload, list) or not all(
                    isinstance(row, dict) for row in payload
                ):
                    raise ConnectorPayloadError(
                        "GitHub organization repositories returned a non-array payload"
                    )
                if not payload:
                    break
                reached_history = False
                for row in payload:
                    full_name = str(row.get("full_name") or "").strip()
                    url = str(row.get("html_url") or "").strip()
                    created = _optional_date(row.get("created_at"))
                    changed = _optional_date(row.get("pushed_at")) or _optional_date(
                        row.get("updated_at")
                    )
                    if not full_name or not url or created is None:
                        continue
                    # The endpoint is newest-first by created date, so a past-window
                    # row proves that all later rows and pages are in history.
                    if created < since:
                        reached_history = True
                        break
                    if _reject_future(config, full_name, created, changed):
                        continue
                    if row.get("fork") or row.get("archived") or row.get("disabled"):
                        continue
                    organization_found[full_name] = RadarItem(
                        source="GitHub Organization",
                        source_id=full_name,
                        title=full_name,
                        url=url,
                        published_at=created,
                        updated_at=changed or created,
                        summary=github_summary(row),
                        event_kind="released",
                        organizations=[organization["display_name"]],
                        metrics=_reported_metrics(
                            row, stars="stargazers_count", forks="forks_count"
                        ),
                        raw={"repository": row, "organization_tier": organization["tier"]},
                        parser_version=GITHUB_ORGANIZATIONS_PARSER_VERSION,
                    )
                if reached_history or len(payload) < page_size:
                    break
        except Exception as error:
            config.setdefault("_source_warnings", []).append(
                f"{login}: {type(error).__name__}: {error}"
            )
            failures.append(error)
            continue
        healthy_organizations += 1
        found.update(organization_found)

    if organizations and healthy_organizations == 0 and failures:
        raise failures[0]
    return sorted(
        found.values(),
        key=lambda item: (item.updated_at or item.published_at, item.source_id),
        reverse=True,
    )[:limit]


def fetch_github_requested_repositories(
    config: dict[str, Any],
    since: datetime,
    limit: int,
) -> list[RadarItem]:
    """Fetch reader-requested repositories by owner/name, outside any time window.

    Search and organization discovery only see repositories pushed or created
    inside the run's window, so a repository they dropped cannot come back
    (issue #555). A reviewed request fetches it directly, once. A row stays
    pending until a run gets an answer for it, so a row merged late or a fetch
    that failed is picked up by the next run. The pipeline records each
    answered row (`_requested_resolved`) in the snapshot's `discovery_state`,
    passed back in as `_seen_state`, so the record is not repeated.

    A request grants discovery only. The record is a plain GitHub record, so it
    is summarised, scored, suppressed and deduplicated exactly like a search
    hit, and a blank upstream description stays blank.
    """
    registry_path = Path(str(config.get("registry_path", "data/requested_github_repositories.yml")))
    resolved = {str(name).casefold() for name in config.get("_seen_state") or {}}
    due = [
        entry
        for entry in load_requested_github_repositories(registry_path)
        if entry["full_name"].casefold() not in resolved
    ]
    # Every pending row is fetched; the registry is reviewed by hand, so its
    # size is the bound.
    answered: list[str] = config.setdefault("_requested_resolved", [])
    headers = _github_headers()
    found: dict[str, RadarItem] = {}
    failures: list[Exception] = []
    for entry in due:
        full_name = entry["full_name"]
        try:
            row = _payload_dict(
                get_json(
                    f"https://api.github.com/repos/{full_name}",
                    headers=headers,
                    **_request_options(config),
                ),
                "GitHub repository",
            )
            url = str(row.get("html_url") or "").strip()
            created = _optional_date(row.get("created_at"))
            changed = _optional_date(row.get("pushed_at")) or _optional_date(row.get("updated_at"))
            if not url or created is None:
                raise ConnectorPayloadError(f"GitHub repository {full_name} has no URL or date")
        except Exception as error:
            config.setdefault("_source_warnings", []).append(
                f"{full_name}: {type(error).__name__}: {error}"
            )
            failures.append(error)
            continue
        # The API answers for the canonical name, so a renamed or transferred
        # repository is recorded under the name GitHub reports today. The
        # watchlist still matches the requested name kept in `raw["request"]`.
        canonical = str(row.get("full_name") or full_name).strip()
        if canonical.casefold() != full_name.casefold():
            config.setdefault("_source_warnings", []).append(
                f"{full_name}: GitHub now names it {canonical}"
            )
        # A future-dated answer is quarantined and stays pending, so a later run
        # can publish it once its timestamps are valid.
        if _reject_future(config, canonical, created, changed):
            continue
        # GitHub answered, so the request is resolved whether or not the
        # repository becomes a record below. A renamed repository is resolved
        # under both names, so editing the row to the new name does not fetch
        # and publish it a second time.
        answered.append(full_name)
        if canonical.casefold() != full_name.casefold():
            answered.append(canonical)
        # The reader asked for this exact repository, so neither archiving (a
        # finished benchmark often is) nor fork status drops it. GitHub serves
        # nothing for a disabled repository, so say why it published nothing.
        if row.get("disabled"):
            config.setdefault("_source_warnings", []).append(
                f"{full_name}: GitHub reports the repository disabled; nothing published"
            )
            continue
        found[canonical] = RadarItem(
            source="GitHub",
            source_id=canonical,
            title=canonical,
            url=url,
            published_at=created,
            updated_at=changed or created,
            summary=github_summary(row),
            event_kind="released" if created >= since else "updated",
            metrics=_reported_metrics(row, stars="stargazers_count", forks="forks_count"),
            raw={
                "repository": row,
                "request": {
                    "full_name": full_name,
                    "issue": entry["issue"],
                    "requested_at": entry["requested_at"].isoformat(),
                },
            },
            parser_version=GITHUB_REQUESTED_PARSER_VERSION,
        )
    if due and not answered and failures:
        raise failures[0]
    return list(found.values())


def _kaggle_summary(row: dict[str, Any]) -> str:
    """Keep only source-provided prose and tag labels; never fabricate a card."""
    tags = row.get("tags") or []
    tag_names = [
        str(tag.get("name") or "").strip()
        for tag in tags
        if isinstance(tag, dict) and str(tag.get("name") or "").strip()
    ]
    values = [
        str(row.get(field) or "").strip()
        for field in ("description", "subtitle")
        if str(row.get(field) or "").strip()
    ]
    values.extend(tag_names)
    return " | ".join(values)


def fetch_kaggle_datasets(
    config: dict[str, Any],
    since: datetime,
    limit: int,
) -> list[RadarItem]:
    """Collect fresh public data releases from Kaggle's public dataset search API."""
    searches = [str(value).strip() for value in config.get("searches", []) if str(value).strip()]
    page_size = min(20, max(1, int(config.get("page_size", 20))))
    budget = max(1, int(config.get("max_requests", len(searches) or 1)))
    found: dict[str, RadarItem] = {}
    for search in searches[:budget]:
        payload = get_json(
            "https://www.kaggle.com/api/v1/datasets/list",
            params={"search": search, "sortBy": "updated", "pageSize": page_size},
            **_request_options(config),
        )
        if not isinstance(payload, list) or not all(isinstance(row, dict) for row in payload):
            raise ConnectorPayloadError("Kaggle datasets returned a non-array payload")
        for row in payload:
            source_id = str(row.get("ref") or "").strip()
            url = str(row.get("url") or row.get("urlNullable") or "").strip()
            title = str(row.get("title") or row.get("titleNullable") or "").strip()
            updated = _optional_date(row.get("lastUpdated"))
            if not source_id or not url or not title or updated is None:
                continue
            if updated < since or _reject_future(config, source_id, updated):
                continue
            found[source_id] = RadarItem(
                source="Kaggle Dataset",
                source_id=source_id,
                title=title,
                url=url,
                published_at=updated,
                updated_at=updated,
                summary=_kaggle_summary(row),
                event_kind="discovered",
                authors=(
                    [str(row.get("creatorName") or "").strip()] if row.get("creatorName") else []
                ),
                metrics=_reported_metrics(
                    row, downloads="downloadCount", votes="voteCount", views="viewCount"
                ),
                raw=row,
                parser_version=KAGGLE_DATASETS_PARSER_VERSION,
            )
    return sorted(
        found.values(), key=lambda item: item.updated_at or item.published_at, reverse=True
    )[:limit]


def fetch_huggingface_papers(
    config: dict[str, Any],
    since: datetime,
    limit: int,
) -> list[RadarItem]:
    """Collect community-surfaced papers while retaining the original arXiv identity."""
    payload = get_json(
        "https://huggingface.co/api/daily_papers",
        params={"limit": min(100, max(1, int(config.get("page_size", limit))))},
        **_request_options(config),
    )
    if not isinstance(payload, list) or not all(isinstance(row, dict) for row in payload):
        raise ConnectorPayloadError("Hugging Face Daily Papers returned a non-array payload")
    found: dict[str, RadarItem] = {}
    for row in payload:
        paper = row.get("paper")
        if not isinstance(paper, dict):
            continue
        paper_id = str(paper.get("id") or "").strip()
        title = str(paper.get("title") or row.get("title") or "").strip()
        published = _optional_date(paper.get("publishedAt") or row.get("publishedAt"))
        surfaced = _optional_date(paper.get("submittedOnDailyAt"))
        if not paper_id or not title or published is None or surfaced is None:
            continue
        if surfaced < since or _reject_future(config, paper_id, published, surfaced):
            continue
        artifact_urls = [f"https://arxiv.org/abs/{paper_id}"]
        for field in ("githubRepo", "projectPage"):
            value = str(paper.get(field) or "").strip()
            if value.startswith(("https://", "http://")):
                artifact_urls.append(value)
        authors = [
            str(author.get("name") or "").strip()
            for author in paper.get("authors") or []
            if isinstance(author, dict) and str(author.get("name") or "").strip()
        ]
        found[paper_id] = RadarItem(
            source="Hugging Face Papers",
            source_id=paper_id,
            title=title,
            url=f"https://huggingface.co/papers/{paper_id}",
            # Preserve the paper's own publication date for scoring. The daily
            # submission date only controls discovery eligibility above.
            published_at=published,
            updated_at=published,
            summary=str(paper.get("summary") or row.get("summary") or "").strip(),
            event_kind="discovered",
            authors=authors,
            artifact_urls=sorted(set(artifact_urls)),
            metrics=_reported_metrics(paper, upvotes="upvotes"),
            raw=row,
            parser_version=HUGGINGFACE_PAPERS_PARSER_VERSION,
        )
    return sorted(found.values(), key=lambda item: item.published_at, reverse=True)[:limit]


def fetch_zenodo_records(
    config: dict[str, Any],
    since: datetime,
    limit: int,
) -> list[RadarItem]:
    """Collect public DOI-bearing research artifacts from Zenodo's records API."""
    searches = [str(value).strip() for value in config.get("searches", []) if str(value).strip()]
    page_size = min(100, max(1, int(config.get("page_size", 20))))
    budget = max(1, int(config.get("max_requests", len(searches) or 1)))
    found: dict[str, RadarItem] = {}
    for search in searches[:budget]:
        payload = get_json(
            "https://zenodo.org/api/records",
            params={"q": search, "sort": "mostrecent", "page": 1, "size": page_size},
            **_request_options(config),
        )
        hits = _payload_dict(payload, "Zenodo").get("hits")
        if not isinstance(hits, dict):
            raise ConnectorPayloadError("Zenodo response is missing hits")
        rows = hits.get("hits")
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            raise ConnectorPayloadError("Zenodo hits.hits must be an array")
        for row in rows:
            metadata = row.get("metadata") or {}
            links = row.get("links") or {}
            if not isinstance(metadata, dict) or not isinstance(links, dict):
                raise ConnectorPayloadError("Zenodo record metadata and links must be objects")
            source_id = str(row.get("recid") or row.get("id") or "").strip()
            title = str(metadata.get("title") or row.get("title") or "").strip()
            url = str(links.get("self_html") or links.get("doi") or "").strip()
            # The depositor sets publication_date to any date, including a future
            # one or a bare year (#907). The deposition's own creation time
            # stands in when that value is unreadable or ahead of the clock, so
            # the record is kept; raw retains the depositor's value. The basis
            # and the source value are also serialized on the item (#1016), so
            # snapshots, the report, and the site can say which date this is.
            source_date = str(metadata.get("publication_date") or "").strip()
            published = _optional_date(source_date)
            published_basis = "publication_date"
            if published is None or published > _latest_allowed(config):
                published = _optional_date(str(row.get("created") or ""))
                published_basis = "created"
            updated = _optional_date(str(row.get("updated") or row.get("modified") or ""))
            activity = updated or published
            if not source_id or not title or not url or published is None or activity is None:
                continue
            if activity < since or _reject_future(config, source_id, published, updated):
                continue
            creators = metadata.get("creators") or []
            if not isinstance(creators, list):
                raise ConnectorPayloadError("Zenodo metadata creators must be an array")
            doi = str(row.get("doi_url") or links.get("doi") or "").strip()
            artifact_urls = [doi] if doi.startswith(("https://", "http://")) else []
            # Every version of a deposit shares Zenodo's concept DOI. Carrying
            # it lets the exact-identifier join merge a version with the
            # records of its other versions, across days (#1367).
            concept = _concept_doi_url(row.get("conceptdoi"))
            if concept and concept not in artifact_urls:
                artifact_urls.append(concept)
            own = _concept_doi_url(doi)
            version_of = {own: concept} if own and concept and concept != own else {}
            stats = row.get("stats") or {}
            if not isinstance(stats, dict):
                raise ConnectorPayloadError("Zenodo stats must be an object")
            found[source_id] = RadarItem(
                source="Zenodo",
                source_id=source_id,
                title=title,
                url=url,
                published_at=published,
                updated_at=updated or published,
                published_basis=published_basis,
                published_source_value=source_date or None,
                summary=clean_card_text(str(metadata.get("description") or "")),
                event_kind="updated" if updated and updated > published else "released",
                authors=[
                    str(creator.get("name") or "").strip()
                    for creator in creators
                    if isinstance(creator, dict) and str(creator.get("name") or "").strip()
                ],
                artifact_urls=artifact_urls,
                version_of=version_of,
                metrics=_reported_metrics(stats, downloads="downloads", views="views"),
                raw=row,
                parser_version="zenodo-records/2",
            )
    return sorted(
        collapse_batch_deposits(found.values()),
        key=lambda item: item.updated_at or item.published_at,
        reverse=True,
    )[:limit]


def _concept_doi_url(value: Any) -> str | None:
    """A bare DOI such as "10.5281/zenodo.123" as its doi.org URL, else None."""
    doi = str(value or "").strip().casefold()
    for prefix in ("https://doi.org/", "http://doi.org/", "doi:"):
        if doi.startswith(prefix):
            doi = doi[len(prefix) :]
    return f"https://doi.org/{doi}" if doi.startswith("10.") and "/" in doi else None


def collapse_batch_deposits(items: Iterable[RadarItem]) -> list[RadarItem]:
    """Keep one record per batch of sibling deposits that share a description.

    Zenodo mints a separate record, concept and DOI for every file an uploader
    archives, so a dataset split across dozens of files arrives as dozens of
    records carrying one description between them. Nothing in `deduplicate`
    joins them: the titles are distinct (`gujrolls2019-58`, `gujrolls2019-59`),
    and so are the DOIs and URLs it keys on. They reached `published` as dozens
    of separate findings and tripped `assert_no_boilerplate_summaries`, which
    reads a description repeated across records as templated text.

    A batch is one creator list plus one description. Both halves are required:
    the shared description alone would collapse two groups that happen to
    describe their work in the same words, and the shared creator list alone
    would collapse a lab's genuinely separate deposits. Together they identify
    files of one archive, because a creator who writes one description for two
    deposits is describing one artifact deposited in parts.

    The earliest publication date wins, with the record id breaking a tie so
    the choice is reproducible. A record with no description is never batched:
    the fetcher already publishes those as "no description available", and
    grouping on empty text would collapse an uploader's unrelated deposits.

    The survivor keeps its own download and view counts rather than absorbing
    its siblings'. Each record in the batch was scored on its own before this
    collapsed them, so summing them now would report one file's adoption as the
    whole archive's and raise the score the pre-collapse feed gave it.
    """
    batches: dict[tuple[str, str], list[tuple[datetime, str, RadarItem]]] = defaultdict(list)
    kept: list[RadarItem] = []
    for item in items:
        description = item.summary.strip().casefold()
        if not description or not item.authors:
            # Unknown creators cannot establish a common depositor. Otherwise
            # unrelated DOI records with the same prose become a fictitious batch.
            kept.append(item)
            continue
        creators = "\x1f".join(name.casefold() for name in item.authors)
        batches[(creators, description)].append((item.published_at, item.source_id, item))
    for batch in batches.values():
        batch.sort(key=lambda entry: (entry[0], entry[1]))
        survivor = batch[0][2]
        if len(batch) > 1:
            # The reader sees one finding where the source published many. Say
            # so on the record, so the count is explained where it is read
            # rather than only in this connector.
            survivor.rationale.append(
                f"One of {len(batch)} files this depositor archived together under one description"
            )
        kept.append(survivor)
    return kept


def _crossref_date(value: Any) -> datetime | None:
    """Parse a day-precision Crossref date without inventing missing parts."""
    if not isinstance(value, dict):
        return None
    date_parts = value.get("date-parts")
    if (
        not isinstance(date_parts, list)
        or not date_parts
        or not isinstance(date_parts[0], list)
        or len(date_parts[0]) < 3
    ):
        return None
    try:
        year, month, day = (int(part) for part in date_parts[0][:3])
        return datetime(year, month, day, tzinfo=UTC)
    except (TypeError, ValueError, OverflowError):
        return None


def fetch_crossref(
    config: dict[str, Any],
    since: datetime,
    limit: int,
) -> list[RadarItem]:
    """Collect recent DOI records from Crossref's public works API."""
    searches = [str(value).strip() for value in config.get("searches", []) if str(value).strip()]
    budget = max(1, int(config.get("max_requests", len(searches) or 1)))
    page_size = min(1000, max(1, int(config.get("page_size", 50))))
    until = _latest_allowed(config).date()
    found: dict[str, RadarItem] = {}
    for search in searches[:budget]:
        payload = get_json(
            "https://api.crossref.org/works",
            params={
                "query.title": search,
                "filter": (
                    f"from-pub-date:{since.date().isoformat()},until-pub-date:{until.isoformat()}"
                ),
                "rows": min(page_size, limit),
                "select": "DOI,title,abstract,author,published,URL,is-referenced-by-count",
            },
            **_request_options(config),
        )
        message = _payload_dict(payload, "Crossref").get("message")
        if not isinstance(message, dict):
            raise ConnectorPayloadError("Crossref response is missing message")
        for row in _payload_rows(message, "items", "Crossref"):
            doi = str(row.get("DOI") or "").strip().casefold()
            titles = row.get("title") or []
            if not isinstance(titles, list):
                raise ConnectorPayloadError("Crossref title must be an array")
            title = next((str(value).strip() for value in titles if str(value).strip()), "")
            published = _crossref_date(row.get("published"))
            if not doi or not title or published is None:
                continue
            if published.date() < since.date() or _reject_future(config, doi, published):
                continue
            authors = row.get("author") or []
            if not isinstance(authors, list) or not all(
                isinstance(author, dict) for author in authors
            ):
                raise ConnectorPayloadError("Crossref author must be an array of objects")
            author_names = []
            organizations = []
            for author in authors:
                name = " ".join(
                    value
                    for value in (
                        str(author.get("given") or "").strip(),
                        str(author.get("family") or "").strip(),
                    )
                    if value
                )
                if name:
                    author_names.append(name)
                affiliations = author.get("affiliation") or []
                if not isinstance(affiliations, list) or not all(
                    isinstance(affiliation, dict) for affiliation in affiliations
                ):
                    raise ConnectorPayloadError(
                        "Crossref author affiliation must be an array of objects"
                    )
                organizations.extend(
                    str(affiliation.get("name") or "").strip()
                    for affiliation in affiliations
                    if str(affiliation.get("name") or "").strip()
                )
            doi_url = f"https://doi.org/{doi}"
            found[doi] = RadarItem(
                source="Crossref",
                source_id=doi,
                title=title,
                url=doi_url,
                published_at=published,
                updated_at=published,
                summary=clean_card_text(str(row.get("abstract") or "")),
                event_kind="released",
                authors=author_names,
                organizations=list(dict.fromkeys(organizations)),
                artifact_urls=[doi_url],
                metrics=_reported_metrics(row, citations="is-referenced-by-count"),
                raw=row,
                parser_version="crossref-works/2",
            )
    return sorted(found.values(), key=lambda item: item.published_at, reverse=True)[:limit]


OPENAIRE_API_URL = "https://api.openaire.eu/graph/v3/research-products"

_OPENAIRE_QUOTE_TRIGGER = re.compile(r"\b(?:OR|AND|NOT)\b|[\s()]")


def _openaire_filter_value(value: str) -> str:
    """Quote a configured phrase so Graph v3 matches it as a phrase.

    Every shipped search phrase contains a space. v3 accepts an unquoted one,
    but matches its words far more loosely: `LLM benchmark` reports 213 titles
    quoted against 3,021 unquoted, so without this the source would collect
    titles that share only one common word with the phrase. A value that is
    already quoted or parenthesised is passed through, so a maintainer can
    write an inline `"a" OR "b"` expression without it being quoted again.
    """
    if value.startswith(('"', "(")):
        return value
    if not _OPENAIRE_QUOTE_TRIGGER.search(value):
        return value
    # A quote inside the phrase would close the wrapper early and hand the rest
    # of the phrase to the parser as query structure.
    return '"{}"'.format(value.replace('"', '\\"'))


def _openaire_rows(value: Any, field: str) -> list[dict[str, Any]]:
    if not isinstance(value, list) or not all(isinstance(row, dict) for row in value):
        raise ConnectorPayloadError(f"OpenAIRE {field} must be an array of objects")
    return value


def _openaire_author_name(author: dict[str, Any]) -> str:
    """The deposited full name, or the given and family parts joined.

    `fullName` is what the API records for display. The split parts are the
    fallback for a record that carries them without the joined form; nothing
    is reordered, because OpenAIRE aggregates from sources that disagree about
    whether `fullName` reads "Family, Given" or "Given Family" and a rule that
    guessed would rewrite one of them into a name no source deposited.
    """
    full_name = str(author.get("fullName") or "").strip()
    if full_name:
        return full_name
    parts = (str(author.get("name") or "").strip(), str(author.get("surname") or "").strip())
    return " ".join(part for part in parts if part)


def _openaire_organizations(value: Any) -> list[str]:
    """Legal names from the organization relations, when the row carries them.

    A v3 relation is a flat object carrying `legalName`, `acronym`, `id` and
    `pids`. The relation is absent from many products, and an entry naming
    neither field contributes nothing rather than a name assembled out of
    whatever other keys it happens to have.
    """
    if value in (None, ""):
        return []
    names: list[str] = []
    for entry in _openaire_rows(value, "organizations"):
        name = str(entry.get("legalName") or entry.get("acronym") or "").strip()
        if name:
            names.append(name)
    return names


_OPENAIRE_DOI_PREFIXES = (
    "https://doi.org/",
    "http://doi.org/",
    "https://dx.doi.org/",
    "http://dx.doi.org/",
    "doi:",
)


def _openaire_doi(pids: Any) -> str:
    """The first DOI among the record's persistent identifiers, as a bare name.

    OpenAIRE aggregates the sources this project already collects, so the DOI
    is what lets a record merge with the Crossref or Zenodo copy of the same
    artifact instead of publishing it a second time. Contributors
    deposit the identifier both bare and as a link, and passing a link through
    would build `https://doi.org/https://doi.org/10.x`, which resolves nowhere
    and shares no identity with the other copies of the same artifact.

    A value that does not name a DOI registrant is not returned at all: every
    DOI begins `10.`, and guessing at anything else would invent an address.
    """
    for pid in _openaire_rows(pids, "pids"):
        value = str(pid.get("value") or "").strip().casefold()
        if not value or str(pid.get("scheme") or "").strip().casefold() != "doi":
            continue
        for prefix in _OPENAIRE_DOI_PREFIXES:
            if value.startswith(prefix):
                value = value[len(prefix) :]
                break
        if value.startswith("10."):
            return value
    return ""


def _openaire_instance_urls(instances: Any) -> list[str]:
    urls: list[str] = []
    for instance in _openaire_rows(instances, "instances"):
        candidates = instance.get("urls") or []
        if not isinstance(candidates, list):
            raise ConnectorPayloadError("OpenAIRE instance urls must be an array")
        for candidate in candidates:
            url = str(candidate or "").strip()
            if url.startswith(("https://", "http://")):
                urls.append(url)
    return urls


def fetch_openaire(
    config: dict[str, Any],
    since: datetime,
    limit: int,
) -> list[RadarItem]:
    """Collect research products OpenAIRE published inside the collection window.

    Issue #545. OpenAIRE aggregates publications, datasets, software and other
    research products from repositories across Europe and beyond, including
    institutional repositories this project reaches through no other source.
    Reads need no credential.

    The window is `publicationDate`, the same field the query is bounded on and
    the same instant the record is dated by, so a backfilled day holds what a
    live run that day would have published. `dateOfCollection` records when
    OpenAIRE indexed the product rather than when it appeared, and the endpoint
    offers no range filter for it.

    Records duplicate the Crossref and arXiv copies of the same artifact by
    design: the DOI travels with every record that has one, so
    dedupe merges them instead of counting the artifact twice.
    """
    searches = [str(value).strip() for value in config.get("searches", []) if str(value).strip()]
    budget = max(1, int(config.get("max_requests", len(searches) or 1)))
    # V3 rejects a page larger than 100 rather than silently truncating it.
    page_size = min(100, max(1, int(config.get("page_size", 50))))
    window_start = since.astimezone(UTC).date()
    window_end = _latest_allowed(config).date()
    found: dict[str, RadarItem] = {}
    for search in searches[:budget]:
        payload = get_json(
            OPENAIRE_API_URL,
            params={
                # Title-scoped like the Crossref connector: the
                # full-text `search` field matches any abstract that mentions a
                # benchmark in passing, and the shared taxonomy filters what is
                # left downstream.
                "mainTitle": _openaire_filter_value(search),
                "fromPublicationDate": window_start.isoformat(),
                "toPublicationDate": window_end.isoformat(),
                "sortBy": "publicationDate DESC",
                "pageSize": max(1, min(page_size, limit)),
            },
            **_request_options(config),
        )
        parsed = _payload_dict(payload, "OpenAIRE")
        if "results" not in parsed:
            # An absent key is not an empty page. An error-shaped HTTP 200 body
            # carries no `results` at all, and reading it as "matched nothing"
            # would report the source healthy on a day it collected nothing,
            # which is the silent failure `_payload_rows` raises on everywhere
            # else. Only the documented null below is an ordinary empty page.
            raise ConnectorPayloadError("OpenAIRE response is missing results")
        rows = parsed["results"]
        if rows is None:
            # v3 sends `results: null` for a page that matched nothing. Failing
            # the payload here would mark the whole source broken for the day
            # on the strength of an ordinary empty result.
            rows = []
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            raise ConnectorPayloadError("OpenAIRE returned invalid results")
        for row in rows:
            source_id = str(row.get("id") or "").strip()
            title_value = row.get("mainTitle") or row.get("title") or ""
            if not isinstance(title_value, str):
                raise ConnectorPayloadError("OpenAIRE mainTitle must be a string")
            title = title_value.strip()
            published = _optional_date(row.get("publicationDate"))
            if not source_id or not title or published is None:
                continue
            if published.date() < window_start or _reject_future(config, source_id, published):
                continue
            doi = _openaire_doi(row.get("pids") or [])
            doi_url = f"https://doi.org/{doi}" if doi else ""
            instance_urls = _openaire_instance_urls(row.get("instances") or [])
            repository = str(row.get("codeRepositoryUrl") or "").strip()
            if not repository.startswith(("https://", "http://")):
                # Deposits write "N/A", a bare host or an ssh remote here. The
                # daily digest renders every link it is given, so a value that
                # does not open is dropped rather than published as a link.
                repository = ""
            url = doi_url or next(iter(instance_urls), "") or repository
            if not url:
                # Every record has to be checkable against something a reader
                # can open. A product with no DOI and no instance URL names no
                # such place, and OpenAIRE's own id does not resolve to one.
                continue
            # The record's own URL stays in the list, as it does for the
            # Crossref sibling: the cross-link evidence credit
            # reads `artifact_urls`, so dropping it would quietly score a
            # DOI-only product below an identical one that happens to carry a
            # second link.
            artifact_urls = [
                candidate
                for candidate in dict.fromkeys([url, doi_url, *instance_urls, repository])
                if candidate
            ]
            # v3 returns the abstract as `descriptions`, a list, and carries no
            # singular `description` member at all. A product may hold several,
            # none, or a null, and a deposit sometimes leads with an empty one,
            # so the first entry that survives cleaning is the prose a reader
            # would recognise as the abstract.
            descriptions = row.get("descriptions")
            if descriptions is not None and not isinstance(descriptions, list):
                raise ConnectorPayloadError("OpenAIRE descriptions must be an array")
            if descriptions and not all(isinstance(value, str) for value in descriptions):
                raise ConnectorPayloadError("OpenAIRE descriptions must hold strings")
            summary = next(
                (cleaned for value in descriptions or [] if (cleaned := clean_card_text(value))),
                "",
            )
            indicators = row.get("indicators") or {}
            if not isinstance(indicators, dict):
                raise ConnectorPayloadError("OpenAIRE indicators must be an object")
            citations = indicators.get("citationImpact") or {}
            usage = indicators.get("usageCounts") or {}
            if not isinstance(citations, dict) or not isinstance(usage, dict):
                raise ConnectorPayloadError("OpenAIRE indicator groups must be objects")
            found[source_id] = RadarItem(
                source="OpenAIRE",
                source_id=source_id,
                title=title,
                url=url,
                published_at=published,
                # The window key and the record's activity key are the same
                # field, so a simulated backfill places a product on the day a
                # live run would have found it.
                updated_at=published,
                summary=summary,
                event_kind="released",
                authors=[
                    name
                    for name in (
                        _openaire_author_name(author)
                        for author in _openaire_rows(row.get("authors") or [], "authors")
                    )
                    if name
                ],
                organizations=list(
                    dict.fromkeys(_openaire_organizations(row.get("organizations")))
                ),
                artifact_urls=artifact_urls,
                metrics={
                    **_reported_metrics(citations, citations="citationCount"),
                    **_reported_metrics(usage, downloads="downloads", views="views"),
                },
                raw=row,
                parser_version="openaire-graph-v3/2",
            )
    return sorted(found.values(), key=lambda item: item.published_at, reverse=True)[:limit]


DATACITE_API_URL = "https://api.datacite.org/dois"


def _datacite_query_time(value: datetime) -> str:
    """Render one bound of the `registered:[a TO b]` range the API is asked for.

    Second precision in UTC with an explicit `Z`, the resolution DataCite
    records `registered` at. A bare date would hand the bound to the index's
    day rounding and widen the window past the collection instant it is
    supposed to mean.
    """
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


# Characters that change the structure of an Elasticsearch query_string.
# `<` and `>` have no escape sequence at all, so they are dropped instead.
_DATACITE_RESERVED = frozenset('+-=&|!(){}[]^"~*?:\\/')


def _datacite_query_terms(search: str) -> str:
    """Escape a configured phrase and require every term of it.

    The phrase is interpolated into `titles.title:(...)`, which DataCite hands
    to a query_string parser. Two things about that parser matter here.

    An unescaped colon in a phrase such as "Benchmark: agents" reads as a
    clause on an unmapped field and returns zero rows while source health
    still reports the source healthy -- the silent emptiness this project
    treats as a bug rather than a quiet gap. So every reserved character is
    escaped first.

    Its default operator is then OR, so a bare "LLM benchmark" would match a
    title carrying only "benchmark" and pull geodesy and toxicology deposits
    into the feed under this project's broad benchmark taxonomy. The terms are
    joined with an explicit AND, which is the all-terms rule the config block
    documents.
    """
    stripped = "".join(" " if character in "<>" else character for character in search)
    terms = [
        "".join(
            f"\\{character}" if character in _DATACITE_RESERVED else character for character in term
        )
        for term in stripped.split()
    ]
    return " AND ".join(terms)


def _datacite_rows(value: Any, field: str) -> list[dict[str, Any]]:
    if not isinstance(value, list) or not all(isinstance(row, dict) for row in value):
        raise ConnectorPayloadError(f"DataCite {field} must be an array of objects")
    return value


def _datacite_array(attributes: dict[str, Any], field: str) -> list[dict[str, Any]]:
    """Read one array field, defaulting only when it is absent or null.

    `attributes.get(field) or []` looked equivalent and was not: it also
    swallowed `{}`, `""` and `0`, so a shape the connector cannot read passed
    as an empty list and the row was quietly dropped or published without its
    authors while source health still reported the source healthy. Absent and
    null are the two ways DataCite says "nothing here"; everything else is a
    parsing gap this connector is meant to surface.
    """
    value = attributes.get(field)
    return [] if value is None else _datacite_rows(value, field)


def _datacite_text(row: dict[str, Any], field: str) -> str:
    """One string field of a typed row, or raise if it is not a string.

    `str(value or "")` published a malformed object or array as its Python
    repr, which is upstream text no reader could trace back to the deposit.
    """
    value = row.get(field)
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ConnectorPayloadError(f"DataCite {field} must be a string")
    return value.strip()


def _datacite_title(titles: Any) -> str:
    """The main title: an untyped entry first, then any non-empty one.

    `titles` is an array of typed objects. A `Subtitle` or `AlternativeTitle`
    is upstream text too, but listed first it would become the record's name.
    """
    texts = [
        (_datacite_text(row, "titleType"), _datacite_text(row, "title"))
        for row in _datacite_rows(titles, "titles")
    ]
    for title_type, text in texts:
        if text and not title_type:
            return text
    return next((text for _, text in texts if text), "")


def _datacite_description(descriptions: Any) -> str:
    """The abstract when one is typed, otherwise the first description given."""
    texts = [
        (_datacite_text(row, "descriptionType"), _datacite_text(row, "description"))
        for row in _datacite_rows(descriptions, "descriptions")
    ]
    for description_type, text in texts:
        if text and description_type == "Abstract":
            return text
    return next((text for _, text in texts if text), "")


def _datacite_creator_name(creator: dict[str, Any]) -> str:
    """Render a creator as `Given Family`, matching the Crossref connector.

    A deposit without split name parts writes a person as "Family, Given", so
    that one shape is reordered. Only an explicitly personal name is: the
    field is optional in the DataCite schema and absent from older deposits,
    and treating a missing one as personal turns "University of California,
    Berkeley" into a name that appears in no source document.
    """
    given = str(creator.get("givenName") or "").strip()
    family = str(creator.get("familyName") or "").strip()
    if family:
        return " ".join(part for part in (given, family) if part)
    name = str(creator.get("name") or "").strip()
    if ", " in name and str(creator.get("nameType") or "").strip() == "Personal":
        family, given = name.split(", ", 1)
        return f"{given.strip()} {family.strip()}".strip()
    return name


def fetch_datacite(
    config: dict[str, Any],
    since: datetime,
    limit: int,
) -> list[RadarItem]:
    """Collect DOIs that DataCite made findable inside the collection window.

    Sibling of `fetch_crossref` for the other DOI registration agency (issue
    #544): datasets, software and reports deposited with Zenodo, Figshare,
    Dryad and institutional repositories. Reads need no credential, and an
    anonymous request only ever sees `findable` DOIs, so a draft cannot enter
    the feed.

    The window is the `registered` timestamp, the moment the DOI started to
    resolve, on both ends of the query and again on the parsed record. The
    metadata `published` value is not used because it is frequently a bare
    year, and `created` can predate registration by however long a deposit
    sat in draft.
    """
    searches = [str(value).strip() for value in config.get("searches", []) if str(value).strip()]
    budget = max(1, int(config.get("max_requests", len(searches) or 1)))
    page_size = min(1000, max(1, int(config.get("page_size", 50))))
    window_start = since.astimezone(UTC)
    window = (
        f"registered:[{_datacite_query_time(window_start)} TO "
        f"{_datacite_query_time(_latest_allowed(config))}]"
    )
    found: dict[str, RadarItem] = {}
    for search in searches[:budget]:
        terms = _datacite_query_terms(search)
        # `titles.title:()` is a query_string parse error that would fail every search.
        if not terms:
            continue
        payload = get_json(
            DATACITE_API_URL,
            params={
                # Title-scoped, like the Crossref connector: the description
                # field indexes every abstract that mentions a benchmark in
                # passing, and the shared taxonomy filters the rest downstream.
                "query": f"titles.title:({terms}) AND {window}",
                # The API cannot sort on `registered`; `-created` is the
                # closest server-side order, and the result is re-sorted below.
                "sort": "-created",
                "page[size]": min(page_size, limit),
            },
            **_request_options(config),
        )
        for row in _payload_rows(payload, "data", "DataCite"):
            attributes = row.get("attributes")
            if not isinstance(attributes, dict):
                raise ConnectorPayloadError("DataCite attributes must be an object")
            doi = str(attributes.get("doi") or row.get("id") or "").strip().casefold()
            title = _datacite_title(_datacite_array(attributes, "titles"))
            registered = _optional_date(attributes.get("registered"))
            if not doi or not title or registered is None:
                continue
            # Anonymous reads only return findable DOIs, so this guards a
            # credentialed run: a draft or registered-only DOI does not
            # resolve yet and must not be published as a release.
            if str(attributes.get("state") or "findable").strip().casefold() != "findable":
                continue
            # Only `registered` is checked against the collection instant,
            # because only `registered` dates this record. DataCite stamps
            # `updated` on every metadata edit, so during a simulated backfill
            # a DOI registered inside the requested window and edited after it
            # is ordinary history, not a future timestamp; rejecting it would
            # drop evidence that belongs on its registration day. The sibling
            # Crossref connector checks its own `published` alone for the same
            # reason. The deposited `updated` still travels in `raw`.
            if registered < window_start or _reject_future(config, doi, registered):
                continue
            authors: list[str] = []
            organizations: list[str] = []
            for creator in _datacite_array(attributes, "creators"):
                name = _datacite_creator_name(creator)
                if name:
                    authors.append(name)
                affiliations = creator.get("affiliation") or []
                if not isinstance(affiliations, list):
                    raise ConnectorPayloadError("DataCite creator affiliation must be an array")
                for affiliation in affiliations:
                    # A string by default; an object when `affiliation=true`
                    # is requested, which a later ROR lookup may want.
                    if isinstance(affiliation, dict):
                        affiliation = affiliation.get("name")
                    elif not isinstance(affiliation, str):
                        raise ConnectorPayloadError(
                            "DataCite affiliation entries must be strings or objects"
                        )
                    text = str(affiliation or "").strip()
                    if text:
                        organizations.append(text)
            doi_url = f"https://doi.org/{doi}"
            landing_page = str(attributes.get("url") or "").strip()
            artifact_urls = [doi_url]
            if landing_page.startswith(("https://", "http://")) and landing_page != doi_url:
                # The deposit's own page. The shared DOI already merges this
                # record with the Zenodo connector's copy, so this earns its
                # place on the deposits whose landing page is the GitHub or
                # Hugging Face URL that `dedupe_keys` resolves exactly.
                artifact_urls.append(landing_page)
            # A version names its canonical, all-versions DOI with an
            # IsVersionOf relation. Carrying it lets the exact-identifier join
            # merge every version of one deposit, across days (#1367). Other
            # relations (cites, is part of, ...) name different works and
            # are not identities.
            version_of: dict[str, str] = {}
            for related in _datacite_array(attributes, "relatedIdentifiers"):
                if (
                    str(related.get("relationType") or "") == "IsVersionOf"
                    and str(related.get("relatedIdentifierType") or "") == "DOI"
                ):
                    parent = _concept_doi_url(related.get("relatedIdentifier"))
                    if parent and parent not in artifact_urls:
                        artifact_urls.append(parent)
                    if parent and parent != doi_url and doi_url not in version_of:
                        version_of[doi_url] = parent
            found[doi] = RadarItem(
                source="DataCite",
                source_id=doi,
                title=title,
                url=doi_url,
                published_at=registered,
                # Recency scoring and simulated backfill both read `updated_at`
                # (`score_item` and `simulate_backfill` in pipeline.py), so it
                # has to name the same instant the window was tested against.
                # DataCite stamps `updated` on every metadata edit, seconds
                # after registration and again years later; keying on it would
                # give a long-stale DOI a brand-new record's recency score and
                # place it in a backfilled day this connector's own guard
                # rejects. The deposited value stays in `raw`.
                updated_at=registered,
                summary=clean_card_text(
                    _datacite_description(_datacite_array(attributes, "descriptions"))
                ),
                # Registration inside the window is the release event. A later
                # metadata edit does not demote it to an update: DataCite
                # touches `updated` seconds after registering, which would mark
                # nearly every new DOI as an update and halve its recency.
                event_kind="released",
                authors=authors,
                organizations=list(dict.fromkeys(organizations)),
                artifact_urls=artifact_urls,
                version_of=version_of,
                metrics=_reported_metrics(
                    attributes,
                    citations="citationCount",
                    downloads="downloadCount",
                    views="viewCount",
                ),
                raw=row,
                parser_version="datacite-dois/2",
            )
    return sorted(found.values(), key=lambda item: item.published_at, reverse=True)[:limit]


def fetch_openreview(
    config: dict[str, Any],
    since: datetime,
    limit: int,
) -> list[RadarItem]:
    """Fetch recent public conference/workshop submissions from API v2 via authenticated client."""
    import openreview

    username = os.getenv("OPENREVIEW_USERNAME", "").strip()
    password = os.getenv("OPENREVIEW_PASSWORD", "").strip()
    if not username or not password:
        raise ConnectorPayloadError(
            "OPENREVIEW_USERNAME and OPENREVIEW_PASSWORD must be set for OpenReview API v2"
        )

    client = openreview.api.OpenReviewClient(
        baseurl="https://api2.openreview.net",
        username=username,
        password=password,
    )

    found: dict[str, RadarItem] = {}
    venues = [str(value) for value in config.get("venues", []) if str(value).strip()]
    budget = max(1, int(config.get("max_requests", len(venues) or 1)))
    requests_made = 0
    failures: list[Exception] = []
    healthy_venues = 0

    for venue in venues:
        if requests_made >= budget or len(found) >= limit:
            break

        # Map venue to submission invitation ID (e.g., "ICLR.cc/2026/Conference/-/Submission")
        invitation = f"{venue}/-/Submission"
        venue_found: dict[str, RadarItem] = {}
        requests_made += 1
        try:
            notes = client.get_notes(invitation=invitation, limit=min(1000, limit - len(found)))
            if not isinstance(notes, list):
                raise ConnectorPayloadError(f"{venue} returned an incompatible notes payload")
            for note in notes:
                content = note.content
                if not isinstance(content, dict):
                    continue

                note_id = str(note.forum or note.id or "").strip()
                title = str(_openreview_content(content, "title", "")).strip()
                created = _milliseconds(note.cdate or note.pdate)
                modified = _milliseconds(note.mdate) or created
                activity = modified or created

                if not note_id or not title or not created or not activity:
                    continue
                if activity < since or _reject_future(config, note_id, activity):
                    continue

                abstract = str(_openreview_content(content, "abstract", "")).strip()

                authors = _openreview_content(content, "authors", [])
                if isinstance(authors, str):
                    authors = [authors]
                if not isinstance(authors, list):
                    authors = []

                artifact_urls = []
                for key in ("code", "dataset", "project", "supplementary_material"):
                    value = _openreview_content(content, key, [])
                    values = value if isinstance(value, list) else [value]
                    artifact_urls.extend(
                        str(url)
                        for url in values
                        if isinstance(url, str) and url.startswith(("https://", "http://"))
                    )

                venue_found[note_id] = RadarItem(
                    source="OpenReview",
                    source_id=note_id,
                    title=title,
                    url=f"https://openreview.net/forum?id={note_id}",
                    published_at=created,
                    updated_at=modified,
                    summary=abstract,
                    event_kind="updated" if modified and modified > created else "released",
                    authors=[str(author) for author in authors if str(author).strip()],
                    artifact_urls=sorted(set(artifact_urls)),
                    raw={
                        "id": note.id,
                        "forum": note.forum,
                        "cdate": note.cdate,
                        "mdate": note.mdate,
                        "content": note.content,
                    },
                    parser_version="openreview-api-v2/1",
                )
        except openreview.openreview.OpenReviewException as error:
            error_data = error.args[0] if error.args else {}
            if isinstance(error_data, dict) and error_data.get("name") == "ChallengeRequiredError":
                raise ConnectorPayloadError(
                    "OpenReview authentication failed: ChallengeRequiredError. "
                    "Check OPENREVIEW_USERNAME/OPENREVIEW_PASSWORD credentials."
                ) from error
            warnings = config.setdefault("_source_warnings", [])
            warnings.append(f"{venue}: {type(error).__name__}: {error}")
            failures.append(error)
            continue
        except Exception as error:
            warnings = config.setdefault("_source_warnings", [])
            warnings.append(f"{venue}: {type(error).__name__}: {error}")
            failures.append(error)
            continue
        healthy_venues += 1
        found.update(venue_found)

    if venues and healthy_venues == 0 and failures:
        raise failures[0]

    return sorted(
        found.values(),
        key=lambda item: (item.updated_at or item.published_at, item.source_id),
        reverse=True,
    )[:limit]


def fetch_semantic_scholar(
    config: dict[str, Any],
    since: datetime,
    limit: int,
) -> list[RadarItem]:
    """Fetch structured scholarly records with exact external identifiers."""
    api_key = os.getenv("SEMANTIC_SCHOLAR_API_KEY", "").strip()
    headers = {"x-api-key": api_key} if api_key else {}
    found: dict[str, RadarItem] = {}
    searches = [str(value) for value in config.get("searches", []) if str(value).strip()]
    budget = max(1, int(config.get("max_requests", len(searches) or 1)))
    page_size = min(100, max(1, int(config.get("page_size", 100))))
    # An individual Semantic Scholar key starts at one request per second.
    # Pace proactively instead of making every request after the first rely on
    # a 429 and retry. Anonymous callers remain on the shared pool and retain
    # the old no-delay default unless the configuration says otherwise.
    request_delay = max(
        0.0,
        float(config.get("request_delay_seconds", 1.1 if api_key else 0.0)),
    )
    requests_made = 0
    for search in searches:
        offset = 0
        while requests_made < budget and len(found) < limit:
            if requests_made and request_delay:
                time.sleep(request_delay)
            payload = get_json(
                "https://api.semanticscholar.org/graph/v1/paper/search",
                params={
                    "query": search,
                    "publicationDateOrYear": (
                        f"{since.date().isoformat()}:{_latest_allowed(config).date().isoformat()}"
                    ),
                    "offset": offset,
                    "limit": min(page_size, limit - len(found)),
                    "fields": (
                        "paperId,externalIds,url,title,abstract,publicationDate,"
                        "authors,citationCount,influentialCitationCount,openAccessPdf"
                    ),
                },
                headers=headers,
                **_request_options(config),
            )
            requests_made += 1
            rows = _payload_rows(payload, "data", "Semantic Scholar")
            if not rows:
                break
            for row in rows:
                paper_id = str(row.get("paperId") or "").strip()
                title = str(row.get("title") or "").strip()
                published_text = row.get("publicationDate")
                if not paper_id or not title or not published_text:
                    continue
                published = _optional_date(str(published_text))
                if published is None:
                    continue
                if published.date() < since.date() or _reject_future(config, paper_id, published):
                    continue
                external = row.get("externalIds") or {}
                if not isinstance(external, dict):
                    raise ConnectorPayloadError("Semantic Scholar externalIds must be an object")
                artifact_urls = []
                if external.get("DOI"):
                    artifact_urls.append(f"https://doi.org/{external['DOI']}")
                if external.get("ArXiv"):
                    artifact_urls.append(f"https://arxiv.org/abs/{external['ArXiv']}")
                open_access = row.get("openAccessPdf") or {}
                if not isinstance(open_access, dict):
                    raise ConnectorPayloadError("Semantic Scholar openAccessPdf must be an object")
                if str(open_access.get("url") or "").startswith(("https://", "http://")):
                    artifact_urls.append(str(open_access["url"]))
                authors = row.get("authors") or []
                if not isinstance(authors, list):
                    raise ConnectorPayloadError("Semantic Scholar authors must be an array")
                found[paper_id] = RadarItem(
                    source="Semantic Scholar",
                    source_id=paper_id,
                    title=title,
                    url=str(row.get("url") or f"https://www.semanticscholar.org/paper/{paper_id}"),
                    published_at=published,
                    updated_at=published,
                    summary=str(row.get("abstract") or "").strip(),
                    event_kind="released",
                    authors=[
                        str(author.get("name"))
                        for author in authors
                        if isinstance(author, dict) and author.get("name")
                    ],
                    artifact_urls=sorted(set(artifact_urls)),
                    metrics=_reported_metrics(
                        row,
                        citations="citationCount",
                        influential_citations="influentialCitationCount",
                    ),
                    raw=row,
                    parser_version="semantic-scholar-graph/2",
                )
            next_offset = _payload_dict(payload, "Semantic Scholar").get("next")
            if next_offset is None or len(rows) < min(page_size, limit - len(found)):
                break
            try:
                offset = int(next_offset)
            except (TypeError, ValueError) as error:
                raise ConnectorPayloadError(
                    "Semantic Scholar returned an invalid next offset"
                ) from error
        if requests_made >= budget or len(found) >= limit:
            break
    return sorted(found.values(), key=lambda item: item.published_at, reverse=True)[:limit]


def github_release_title(repository: str, tag: str, name: str) -> str:
    """Build a release title that never degrades to the bare tag.

    Some repositories (modelscope/evalscope among them) name each release
    after its own tag, so the raw ``name`` field carries no information and
    the record reads as "v1.11.0" (issue #362). When the name is empty or
    mirrors the tag modulo a leading "v", fall back to "<repository> <tag>".
    """
    cleaned = name.strip()
    if not cleaned or _mirrors_tag(cleaned, tag):
        return f"{repository} {tag}".strip()
    return cleaned


def _mirrors_tag(name: str, tag: str) -> bool:
    def normalize(value: str) -> str:
        value = value.strip().lower()
        if value[:1] == "v":
            value = value[1:]
        return value

    return normalize(name) == normalize(tag)


def fetch_github_releases(
    config: dict[str, Any],
    since: datetime,
    limit: int,
) -> list[RadarItem]:
    """Fetch published releases from a bounded first-party repository allowlist."""
    token = os.getenv("GITHUB_TOKEN")
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        **({"Authorization": f"Bearer {token}"} if token else {}),
    }
    repositories = [
        str(value).strip()
        for value in config.get("repositories", [])
        if re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", str(value).strip())
    ]
    page_size = min(100, max(1, int(config.get("page_size", 30))))
    max_pages = max(1, int(config.get("max_pages_per_repository", 2)))
    budget = max(1, int(config.get("max_requests", len(repositories) or 1)))
    replacement_budget = max(0, int(config.get("future_replacement_requests", 2)))
    metadata_budget = max(0, int(config.get("repository_metadata_requests", 8)))
    regular_requests = 0
    replacement_requests = 0
    found: dict[str, RadarItem] = {}
    failures: list[Exception] = []
    for repository in repositories:
        page = 1
        page_limit = max_pages
        while page <= page_limit:
            is_replacement = page > max_pages
            if (
                (is_replacement and replacement_requests >= replacement_budget)
                or (not is_replacement and regular_requests >= budget)
                or len(found) >= limit
            ):
                break
            try:
                payload = get_json(
                    f"https://api.github.com/repos/{repository}/releases",
                    params={"per_page": min(page_size, limit - len(found)), "page": page},
                    headers=headers,
                    **_request_options(config),
                )
            except Exception as error:
                # Degrade per repository: one renamed, archived, or temporarily
                # unavailable project must not erase every healthy release.
                warnings = config.setdefault("_source_warnings", [])
                warnings.append(f"{repository}: {type(error).__name__}: {error}")
                failures.append(error)
                break
            if is_replacement:
                replacement_requests += 1
            else:
                regular_requests += 1
            if not isinstance(payload, list) or not all(isinstance(row, dict) for row in payload):
                raise ConnectorPayloadError("GitHub Releases returned a non-array payload")
            if not payload:
                break
            oldest: datetime | None = None
            rejected_on_page = 0
            for row in payload:
                if row.get("draft"):
                    continue
                published_text = row.get("published_at") or row.get("created_at")
                if not published_text:
                    continue
                published = _optional_date(str(published_text))
                if published is None:
                    continue
                oldest = min(oldest or published, published)
                if published < since:
                    continue
                tag = str(row.get("tag_name") or "").strip()
                url = str(row.get("html_url") or "").strip()
                if not tag or not url:
                    continue
                if _reject_future(config, f"{repository}@{tag}", published):
                    rejected_on_page += 1
                    continue
                author = row.get("author") or {}
                assets = row.get("assets") or []
                if not isinstance(assets, list) or not all(
                    isinstance(asset, dict) for asset in assets
                ):
                    raise ConnectorPayloadError("GitHub release assets must be an array")
                found[f"{repository}@{tag}"] = RadarItem(
                    source="GitHub Release",
                    source_id=f"{repository}@{tag}",
                    title=github_release_title(repository, tag, str(row.get("name") or "")),
                    url=url,
                    published_at=published,
                    updated_at=published,
                    summary=clean_card_text(row.get("body")),
                    event_kind="prereleased" if row.get("prerelease") else "released",
                    authors=(
                        [str(author["login"])]
                        if isinstance(author, dict) and author.get("login")
                        else []
                    ),
                    artifact_urls=[f"https://github.com/{repository}"],
                    metrics=_release_download_metrics(row, assets),
                    raw=row,
                    parser_version=GITHUB_RELEASE_PARSER_VERSION,
                )
            if len(payload) < min(page_size, limit - len(found)) or (
                oldest is not None and oldest < since
            ):
                break
            if rejected_on_page:
                page_limit += 1
            page += 1
        if regular_requests >= budget or len(found) >= limit:
            break
    warnings = config.get("_source_warnings") or []
    if repositories and len(warnings) == len(repositories):
        raise failures[0]

    # Popularity lives on the repository resource, not the release resource.
    # Enrich only after release pagination has finished and under a separate
    # request cap, so a metadata request can never consume the budget needed to
    # discover a later repository's releases.
    released_repositories = {
        item.source_id.split("@", 1)[0] for item in found.values() if "@" in item.source_id
    }
    metadata_requests = 0
    for repository in repositories:
        if repository not in released_repositories or metadata_requests >= metadata_budget:
            continue
        metadata_requests += 1
        try:
            repository_payload = get_json(
                f"https://api.github.com/repos/{repository}",
                params={},
                headers=headers,
                **_request_options(config),
            )
            if not isinstance(repository_payload, dict):
                raise ConnectorPayloadError("GitHub repository metadata was not an object")
            repository_metrics = _reported_metrics(
                repository_payload, stars="stargazers_count", forks="forks_count"
            )
        except Exception as error:
            config.setdefault("_source_warnings", []).append(
                f"{repository} metadata: {type(error).__name__}: {error}"
            )
            continue
        for item in found.values():
            if not item.source_id.startswith(f"{repository}@"):
                continue
            item.metrics.update(repository_metrics)
            item.raw = {"release": item.raw, "repository": repository_payload}
    return sorted(found.values(), key=lambda item: item.published_at, reverse=True)[:limit]


def fetch_openalex(
    config: dict[str, Any],
    since: datetime,
    limit: int,
    *,
    now: datetime | None = None,
) -> list[RadarItem]:
    # OpenAlex replaced its mailto-based polite pool with free API keys in
    # February 2026. Anonymous calls still have a small compatibility budget,
    # but they are not the documented production path.
    api_key = os.getenv("OPENALEX_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("OPENALEX_API_KEY is not configured")
    now = now or _latest_allowed(config) - FUTURE_TIMESTAMP_TOLERANCE
    config.setdefault("_collection_now", now)
    found: dict[str, RadarItem] = {}
    for search in config.get("searches", []):
        payload = get_json(
            "https://api.openalex.org/works",
            params={
                "api_key": api_key,
                "search": search,
                # The lower bound alone lets erroneous future records sort to
                # the front and crowd real current work out of the first page.
                "filter": (
                    f"from_publication_date:{since.date().isoformat()},"
                    f"to_publication_date:{now.date().isoformat()}"
                ),
                "sort": "publication_date:desc",
                "per_page": min(limit, 100),
                "select": "id,doi,display_name,publication_date,authorships,"
                "cited_by_count,primary_location,type",
            },
        )
        # `payload.get("results", [])` treated a `{}` response as a successful
        # empty fetch, so a malformed reply was indistinguishable from a day
        # with no matching works.
        for row in _payload_rows(payload, "results", "OpenAlex"):
            source_id = row["id"].rsplit("/", 1)[-1]
            authorships = row.get("authorships") or []
            if not isinstance(authorships, list) or not all(
                isinstance(authorship, dict) for authorship in authorships
            ):
                raise ConnectorPayloadError("OpenAlex authorships must be an array")
            authors = [
                (authorship.get("author") or {}).get("display_name", "")
                for authorship in authorships
                if isinstance(authorship.get("author") or {}, dict)
            ]
            organizations = list(
                dict.fromkeys(
                    str(institution.get("display_name") or "").strip()
                    for authorship in authorships
                    for institution in (authorship.get("institutions") or [])
                    if isinstance(institution, dict)
                    if str(institution.get("display_name") or "").strip()
                )
            )
            primary = row.get("primary_location") or {}
            url = row.get("doi") or primary.get("landing_page_url") or row["id"]
            # OpenAlex publishes a date, not a timestamp, so an exact cutoff
            # against `since` would drop every paper dated the since-day. The
            # comparison stays date-granular to match the field's real
            # resolution; an undated row is skipped rather than dated "now",
            # which would have handed it maximum recency.
            published = _optional_date(row.get("publication_date"))
            # OpenAlex serves `display_name: null` for works whose metadata is
            # incomplete or withdrawn. Every other connector coerces its title,
            # so this was the one path that could hand a None title to the
            # shared scorer, where normalized_title() crashed the whole daily
            # run on it. An untitled work cannot be deduplicated by title or
            # given a heading a reader could act on, and unlike Brave or GitHub
            # Release there is no second human-meaningful field to fall back to,
            # so it is dropped the same way an undated work is.
            title = str(row.get("display_name") or "").strip()
            # Keep a defensive client-side bound as well as the API filter: a
            # malformed or ignored upstream filter must not grant future work
            # maximum recency in the shared scorer.
            if (
                not title
                or published is None
                or published.date() < since.date()
                or _reject_future(config, source_id, published)
            ):
                continue
            found[source_id] = RadarItem(
                source="OpenAlex",
                source_id=source_id,
                title=title,
                url=url,
                published_at=published,
                event_kind="released",
                authors=[author for author in authors if author],
                organizations=organizations,
                metrics=_reported_metrics(row, citations="cited_by_count"),
                raw=row,
                parser_version="openalex-works/2",
            )
    return list(found.values())


def fetch_xbsleepy(
    config: dict[str, Any],
    since: datetime,
    limit: int,
) -> list[RadarItem]:
    """Collect agent-benchmark papers from the XBsleepy daily arXiv digest.

    The digest (xbsleepy/daily-agent-benchmarks) pre-filters arXiv for papers
    that introduce agent benchmarks and tags each one with capability themes
    (issue #380). Its published index is cumulative, so `since` filtering
    happens locally and an unchanged index legitimately yields zero new rows.
    Theme tags ride through in `source_tags` prefixed with the source, so
    downstream grouping can use the digest's own taxonomy while `categories`
    stays the pipeline's own keyword classification.
    """
    config["_overlap_suppressed"] = 0
    index_url = str(config.get("index_url") or "").strip()
    if not index_url:
        raise ConnectorPayloadError("xbsleepy source config is missing index_url")
    payload = get_json(index_url, **_request_options(config))
    rows = _payload_rows(payload, "papers", "XBsleepy")
    found: dict[str, RadarItem] = {}
    activity_by_id: dict[str, datetime] = {}
    skipped_rows = 0
    missing_fields: dict[str, int] = defaultdict(int)
    invalid_citations = 0
    for row in rows:
        paper_id = str(row.get("id") or "").strip()
        title = str(row.get("title") or "").strip()
        links = row.get("links")
        if links is not None and not isinstance(links, dict):
            raise ConnectorPayloadError("XBsleepy paper links must be an object")
        links = links if isinstance(links, dict) else {}
        url = str(links.get("abs") or "").strip()
        published = _optional_date(str(row.get("published") or ""))
        announced_raw = str(row.get("announced_date") or "").strip()
        announced = _optional_date(announced_raw)
        updated = _optional_date(str(row.get("updated") or ""))
        first_seen_raw = str(row.get("first_seen") or "").strip()
        first_seen = _optional_date(first_seen_raw)
        published_at = published or announced
        updated_at = updated or published_at
        # `published` is the arXiv v1 submission time, not the announcement, so
        # a paper announced today with an older submission and no revision would
        # fall outside `since` and never be collected. Mirror fetch_arxiv and
        # take the latest known timestamp as the activity signal, while the
        # item's own dates stay the paper's publication provenance.
        activity_at = max(
            (
                value
                for value in (updated, published_at, announced, first_seen)
                if value is not None
            ),
            default=None,
        )
        missing = [
            name
            for name, value in (("id", paper_id), ("title", title), ("links.abs", url))
            if not value
        ]
        try:
            parsed_url = urlsplit(url)
            valid_url = url.startswith(("http://", "https://")) and bool(parsed_url.hostname)
        except ValueError:
            valid_url = False
        if url and not valid_url:
            missing.append("HTTP(S) links.abs")
        if published_at is None or activity_at is None:
            missing.append("valid date")
        if missing:
            skipped_rows += 1
            for name in missing:
                missing_fields[name] += 1
            continue
        # Digest discovery and announcement cursors can have day precision.
        # Keep the cutoff day without changing the paper's stored dates.
        date_activity_in_window = any(
            len(raw_date) == 10 and value is not None and value.date() >= since.date()
            for raw_date, value in ((announced_raw, announced), (first_seen_raw, first_seen))
        )
        if (activity_at < since and not date_activity_in_window) or _reject_future(
            config, paper_id, published_at, updated, announced, first_seen
        ):
            continue
        raw_authors = row.get("authors")
        if raw_authors is not None and not isinstance(raw_authors, list):
            raise ConnectorPayloadError("XBsleepy paper authors must be an array")
        raw_tags = row.get("tags")
        if raw_tags is not None and not isinstance(raw_tags, list):
            raise ConnectorPayloadError("XBsleepy paper tags must be an array")
        authors = [str(author).strip() for author in raw_authors or [] if str(author).strip()]
        artifact_urls = [
            str(links.get(key) or "").strip()
            for key in ("pdf", "html")
            if str(links.get(key) or "").startswith(("https://", "http://"))
        ]
        source_tags = [f"xbsleepy:{str(tag).strip()}" for tag in raw_tags or [] if str(tag).strip()]
        metrics = {}
        citation_value = row.get("citations")
        if citation_value is not None and citation_value != "":
            try:
                citations = float(citation_value)
                if (
                    isinstance(citation_value, bool)
                    or not math.isfinite(citations)
                    or citations < 0
                ):
                    raise ValueError("invalid citation count")
            except (TypeError, ValueError, OverflowError):
                invalid_citations += 1
            else:
                metrics["citations"] = citations
        source_id = f"xbsleepy:{paper_id}"
        activity_by_id[source_id] = activity_at
        found[source_id] = RadarItem(
            source="XBsleepy",
            source_id=f"xbsleepy:{paper_id}",
            title=title,
            url=url,
            published_at=published_at,
            updated_at=updated_at,
            digest_activity_at=activity_at.astimezone(UTC).isoformat(),
            summary=clean_card_text(str(row.get("abstract") or "")),
            event_kind="discovered",
            authors=authors,
            artifact_urls=artifact_urls,
            metrics=metrics,
            source_tags=source_tags,
            raw=row,
            parser_version="xbsleepy-index/2",
        )
    if skipped_rows:
        reasons = ", ".join(f"{name}: {count}" for name, count in sorted(missing_fields.items()))
        config.setdefault("_source_warnings", []).append(
            f"XBsleepy skipped {skipped_rows} malformed row(s) ({reasons})"
        )
    if rows and skipped_rows == len(rows):
        raise ConnectorPayloadError("XBsleepy non-empty index contains no valid paper rows")
    if invalid_citations:
        config.setdefault("_source_warnings", []).append(
            f"XBsleepy omitted {invalid_citations} invalid citation count(s)"
        )
    seen = config.get("_seen_state") or {}
    unseen = []
    for item in found.values():
        previous = seen.get(item.source_id) or {}
        previous_activity = _optional_date(str(previous.get("last_activity_at") or ""))
        activity = activity_by_id[item.source_id]
        if previous_activity is not None and (
            activity < previous_activity
            or (
                activity == previous_activity
                and digest_evidence_version(item) == previous.get("version")
            )
        ):
            config["_overlap_suppressed"] = config.get("_overlap_suppressed", 0) + 1
        else:
            unseen.append(item)
    if config.get("_overlap_suppressed"):
        config.setdefault("_source_warnings", []).append(
            f"XBsleepy suppressed {config['_overlap_suppressed']} unchanged or older record(s)"
        )
    # Suppress durable overlap before applying the source cap, so already-seen
    # rows cannot repeatedly consume the capacity meant for unseen records.
    ordered = sorted(unseen, key=lambda item: activity_by_id[item.source_id], reverse=True)
    if limit <= 0:
        return []
    if len(ordered) > limit:
        boundary = activity_by_id[ordered[limit - 1].source_id]
        end = limit
        while end < len(ordered) and activity_by_id[ordered[end].source_id] == boundary:
            end += 1
        if end > limit:
            config.setdefault("_source_warnings", []).append(
                f"XBsleepy kept {end} records at cap {limit} to preserve the tied activity cohort"
            )
        return ordered[:end]
    return ordered


# Brave's freshness range is date-granular and inclusive. `since` plus the
# longest lookback the radar runs with, rounded up, keeps today inside the range
# without reading the clock.
_BRAVE_RANGE_DAYS = 7


def fetch_brave(config: dict[str, Any], since: datetime, limit: int) -> list[RadarItem]:
    api_key = os.getenv("BRAVE_API_KEY")
    if not api_key:
        raise RuntimeError("BRAVE_API_KEY is not configured")
    found: dict[str, RadarItem] = {}
    freshness_end = min(
        since + timedelta(days=_BRAVE_RANGE_DAYS),
        _latest_allowed(config),
    ).date()
    for query in config.get("searches", []):
        payload = get_json(
            "https://api.search.brave.com/res/v1/web/search",
            params={
                "q": query,
                # Anchored to `since` rather than wall-clock now, so replaying a
                # run reconstructs the same query. The end is padded past the
                # lookback so the present day stays inside the range: reading
                # the clock here made the request depend on when it was issued.
                "freshness": (f"{since.date().isoformat()}to{freshness_end.isoformat()}"),
                "count": min(limit, 20),
                "extra_snippets": "true",
            },
            headers={"X-Subscription-Token": api_key},
        )
        # Same reasoning as OpenAlex: a `{}` reply must not read as a genuine
        # zero-result day. Brave nests its rows under `web`, so the wrapper is
        # validated before the rows are.
        web = _payload_dict(payload, "Brave Web").get("web")
        if not isinstance(web, dict):
            raise ConnectorPayloadError("Brave Web response is missing web")
        for row in _payload_rows(web, "results", "Brave Web"):
            url = row.get("url")
            if not url:
                continue
            source_id = re.sub(r"\W+", "-", url).strip("-")[-120:]
            # Brave omits page_age for many results. Dating those "now" claimed
            # a freshness the response never asserted and awarded them full
            # recency, so an undated result is skipped instead.
            published = _optional_date(row.get("page_age"))
            if published is None or _reject_future(config, url, published):
                continue
            found[url] = RadarItem(
                source="Brave Web",
                source_id=source_id,
                title=row.get("title") or url,
                url=url,
                published_at=published,
                summary=" ".join([row.get("description") or "", *row.get("extra_snippets", [])]),
                event_kind="discovered",
                raw=row,
                parser_version="brave-web-search/1",
            )
    return list(found.values())


SOURCE_FETCHERS = {
    "arxiv": fetch_arxiv,
    "huggingface": fetch_huggingface,
    "github": fetch_github,
    "github_organizations": fetch_github_organizations,
    "github_requested_repositories": fetch_github_requested_repositories,
    "huggingface_papers": fetch_huggingface_papers,
    "kaggle_datasets": fetch_kaggle_datasets,
    "zenodo": fetch_zenodo_records,
    "crossref": fetch_crossref,
    "datacite": fetch_datacite,
    "openaire": fetch_openaire,
    "openreview": fetch_openreview,
    "semantic_scholar": fetch_semantic_scholar,
    "github_releases": fetch_github_releases,
    "first_party_feeds": fetch_first_party_feeds,
    "agent_studies": fetch_agent_studies,
    "openalex": fetch_openalex,
    "brave": fetch_brave,
    "xbsleepy": fetch_xbsleepy,
}

# What each connector's `parser_version` prefix says about how a record was
# actually collected. arXiv, for one, tries its Atom API and falls back to
# RSS mid-run, so this cannot be a static per-source label (issue #174).
_PARSER_VERSION_METHODS = {
    "arxiv-rss": "RSS",
    "arxiv-atom": "API",
    "first-party-rss-atom": "RSS/Atom",
    "agent-studies-json": "Index JSON",
    "huggingface-hub": "API",
    "github-search": "API",
    "github-organizations": "API",
    "github-requested": "API",
    "huggingface-papers": "API",
    "kaggle-datasets": "API",
    "zenodo-records": "API",
    "crossref-works": "API",
    "datacite-dois": "API",
    "openaire-graph-v3": "API",
    "openreview-api-v2": "API",
    "semantic-scholar-graph": "API",
    "github-releases": "API",
    "openalex-works": "API",
    "brave-web-search": "API",
    "xbsleepy-index": "Index JSON",
}

# Fallback label when a connector run produced no items to inspect (an empty
# but healthy fetch, or a failure before any record was parsed).
SOURCE_DEFAULT_METHODS = {
    "arxiv": "RSS",
    "huggingface": "API",
    "github": "API",
    "github_organizations": "API",
    "github_requested_repositories": "API",
    "huggingface_papers": "API",
    "kaggle_datasets": "API",
    "zenodo": "API",
    "crossref": "API",
    "datacite": "API",
    "openaire": "API",
    "openreview": "API",
    "semantic_scholar": "API",
    "github_releases": "API",
    "first_party_feeds": "RSS/Atom",
    "agent_studies": "Index JSON",
    "openalex": "API",
    "brave": "API",
    "xbsleepy": "Index JSON",
}


def collection_method(source_name: str, fetched: list[RadarItem]) -> str:
    """The collection method actually used this run, derived from what ran."""
    for item in fetched:
        prefix = item.parser_version.rsplit("/", 1)[0]
        method = _PARSER_VERSION_METHODS.get(prefix)
        if method:
            return method
    return SOURCE_DEFAULT_METHODS.get(source_name, "")


def default_since(hours: int) -> datetime:
    return datetime.now(UTC) - timedelta(hours=hours)
