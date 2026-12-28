"""Reusable topic radars and subscribable per-direction RSS feeds (#1591).

A topic radar lets a researcher pick one or more Library directions (such as
``cybersecurity``), optionally refine by subtopic terms (such as
``vulnerability``, ``exploitation``, ``reverse engineering``, or
``incident response``), and follow both:

- existing catalog benchmarks in those directions (separate from Radar), and
- recent Radar observations that share an exact artifact link with one of those
  benchmarks, or that a reviewer tied to one.

Radar records carry no direction of their own, so a record that only matches a
subtopic term is listed apart. It can belong to a direction that was not asked for.

A Radar entry states its publication date and when Benchmark Radar first saw it,
so a newly published benchmark, an older one newly added and an update to a
known one read differently. The catalog records no first-added date: a catalog
entry states its release date and when its source was last collected.
Catalog records and Radar observations are never summed into one count.
"""

from __future__ import annotations

import calendar
import json
import os
import re
import tempfile
import unicodedata
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from email.utils import format_datetime
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from .catalog import artifact_identifier
from .corpus import observation_identity
from .feed import ATOM_NAMESPACE, SITE_URL
from .rubric import hide_copies_of_present_originals
from .zenodo_versions import VersionMap, annotate_deposits, own_zenodo_record

TOPIC_RADAR_SCHEMA_VERSION = 1
DEFAULT_DIRECTION_FEEDS_DIR = Path("site/feeds/directions")
DEFAULT_WINDOW_DAYS = 30
DEFAULT_LIMIT = 50
RADAR_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
_WORD_GAP_RE = re.compile(r"[\s_\-\u2010-\u2015\u2212]+")
# Thai, Lao, Burmese, Khmer, Chinese and Japanese put no space between words, and
# Korean joins particles to them.
_UNSPACED = (
    r"\u0e00-\u0eff\u1000-\u109f\u1780-\u17ff\u1100-\u11ff\uac00-\ud7af"
    r"\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U0003ffff"
)
# Accents, vowel points and Indic vowel signs continue a word, although Python
# counts none of them as a letter. The marks from Thai on belong to unspaced scripts.
_MARKS = "".join(
    char for char in map(chr, range(0x0300, 0x0E00)) if unicodedata.category(char)[0] == "M"
)
# A letter or digit of any other script, or a mark on one.
_WORD_CHARACTER = rf"(?:[^\W_{_UNSPACED}]|[{_MARKS}])"
_ISO_DATE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})")
_ARXIV_ANCHOR_RE = re.compile(r"^arxiv:(\d{2})(0[1-9]|1[0-2])\.")
_ARXIV_DOI_RE = re.compile(
    r"https?://(?:dx\.)?doi\.org/10\.48550/arxiv\.(\d{4}\.\d{4,5})(?:v\d+)?$", re.IGNORECASE
)
_ZENODO_LINK_RE = re.compile(
    r"zenodo\.org/records?/(\d+)(?![^/?#])|10\.5281/zenodo\.(\d+)", re.IGNORECASE
)
_LATER_ARXIV_VERSION_RE = re.compile(r"arxiv\.org/abs/\d{4}\.\d{4,5}v(?!1$)\d+$")
# Sources whose records are papers, so an arXiv link on one is the paper itself.
_PAPER_SOURCES = frozenset(
    {
        "arXiv",
        "Crossref",
        "DataCite",
        "Hugging Face Papers",
        "OpenAlex",
        "Semantic Scholar",
        "XBsleepy",
    }
)
_PREPRINT_SOURCES = frozenset({"arXiv", "Hugging Face Papers", "XBsleepy"})
# Sources that can give a publication date and no time of a change. The date moves:
# Crossref's from the accepted manuscript to the typeset article, and a blog's feed
# dates old posts anew. It moved 114 times up to 2026-12-21. Nothing else changed in
# 71 of them, and mostly the typesetting did in the others.
_PUBLICATION_DATED = frozenset(
    {"Brave Web", "Crossref", "First-party feed", "OpenAIRE", "OpenAlex", "Semantic Scholar"}
)
# A paper submitted on the last day of a month is announced early in the next.
_ARXIV_ANNOUNCEMENT_LAG = timedelta(days=4)
# Zenodo numbers a deposit and its first version together. Asked about the 96
# records seen up to 2026-12-21 that are 2 to 999 apart, Zenodo gave the first
# version for all 38 at most 3 apart, and a later one for all 58 others, the
# closest of which is 34 apart.
_ZENODO_LATER_VERSION_GAP = 10
# Preprint servers and data repositories number the versions of a work in its DOI:
# chemrxiv.15011165/v2, preprints202609.0201.v2, osf.io/tc5zq_v3 and, at Mendeley
# Data and Qeios, wsxmhf8sgv.3.
_DOI_RE = re.compile(r"doi\.org/(10\.\d{4,9}/\S+)")
_DOI_VERSION_RE = re.compile(r"(10\.(?:17632|32388)/[^/.]+)\.(\d+)|(10\.\S+?)[/._]v(\d+)")
# Reviewed kinds of a repository that holds more than the benchmark it is named for.
_BROADER_REPOSITORY_KINDS = {"harness_only", "monorepo_subdir"}
_RADAR_FRESHNESS = ("newly_published", "older_newly_added", "updated", "date_unverified")


def _parse_iso_date(value: Any) -> date | None:
    if not value:
        return None
    match = _ISO_DATE_RE.match(str(value).strip())
    if not match:
        return None
    try:
        return date.fromisoformat(match.group(1))
    except ValueError:
        return None


def _parse_timestamp(value: Any) -> datetime | None:
    if not value:
        return None
    text = str(value).strip()
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return parsed.astimezone(UTC) if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    except ValueError:
        parsed_date = _parse_iso_date(text)
        if parsed_date is not None:
            return datetime.combine(parsed_date, time.min, tzinfo=UTC)
        return None


def _folded(text: str) -> str:
    """Text as terms are compared: without case, full-width forms or soft hyphens."""
    return unicodedata.normalize("NFKC", text).casefold().replace("\u00ad", "")


def _term_pattern(term: str) -> re.Pattern[str]:
    """The term as whole words, which a space, an underscore or any dash can join."""
    folded = _folded(term)
    words = [re.escape(word) for word in _WORD_GAP_RE.split(folded) if word]
    escaped = _WORD_GAP_RE.pattern.join(words) or re.escape(folded)
    starts, ends = (re.match(f"[{_UNSPACED}]", edge) for edge in (folded[:1], folded[-1:]))
    before = "" if starts else f"(?<!{_WORD_CHARACTER})"
    after = "" if ends else f"(?!{_WORD_CHARACTER})"
    return re.compile(f"{before}{escaped}{after}")


def _normalize_terms(terms: Sequence[str]) -> list[str]:
    seen: set[str] = set()
    cleaned: list[str] = []
    for raw in terms:
        term = " ".join(str(raw).strip().split())
        if not term:
            continue
        key = term.casefold()
        if key not in seen:
            seen.add(key)
            cleaned.append(term)
    return cleaned


def _matched_terms(text: str, patterns: Mapping[str, re.Pattern[str]]) -> list[str]:
    if not patterns:
        return []
    folded = _folded(text)
    return [term for term, pattern in patterns.items() if pattern.search(folded)]


def _parse_release_bounds(value: Any) -> tuple[date, date] | None:
    """Return (earliest_day, latest_day) for YYYY-MM-DD or month-precision YYYY-MM."""
    exact = _parse_iso_date(value)
    if exact is not None:
        return (exact, exact)
    if not value:
        return None
    text = str(value).strip()
    if len(text) == 7 and text[4] == "-":
        try:
            year, month = int(text[:4]), int(text[5:7])
            last_day = calendar.monthrange(year, month)[1]
            return (date(year, month, 1), date(year, month, last_day))
        except ValueError:
            return None
    return None


def classify_catalog_freshness(
    record: dict[str, Any],
    *,
    as_of_date: date,
    window_days: int = DEFAULT_WINDOW_DAYS,
) -> str:
    """Classify a catalog record's release and collection dates without guessing.

    ``collected_at`` is when the record's source was last collected, so a refresh
    of a whole source moves it for records the catalog already held. The status
    therefore says "recently collected"; it does not claim a first addition.
    """
    bounds = _parse_release_bounds(record.get("released"))
    if bounds is None:
        return "release_date_unknown"
    earliest, latest = bounds
    if (as_of_date - earliest).days < window_days:
        return "newly_published"
    if (as_of_date - latest).days < window_days:
        return "release_date_unknown"
    collected = _parse_iso_date(record.get("collected_at"))
    if collected is not None and (as_of_date - collected).days < window_days:
        return "older_recently_collected"
    return "established"


def _arxiv_id(item: dict[str, Any]) -> str | None:
    """The arXiv identifier of a paper, without its version.

    None when the record links several and is on none of their pages: Semantic
    Scholar gives one record both 2507.06506 and 2608.04311, two versions of a work.
    """
    if item.get("source") not in _PAPER_SOURCES:
        return None
    for anchors in (_anchors([item.get("url")]), _radar_anchors(item)):
        ids = [anchor for anchor in anchors if _ARXIV_ANCHOR_RE.match(anchor)]
        if len(ids) == 1:
            return ids[0].removeprefix("arxiv:")
    return None


def _arxiv_month(item: dict[str, Any]) -> str | None:
    """The month a paper was first submitted, as its arXiv identifier states it."""
    paper = _arxiv_id(item)
    return f"20{paper[:2]}-{paper[2:4]}" if paper else None


def _announcement_lag(item: dict[str, Any]) -> timedelta:
    """How long after its submission a paper can carry this source's date.

    Hugging Face gives the submission date itself, but of a later version for some
    papers. For all 2,035 papers with one version up to 2026-12-21 it gave the first.
    """
    return timedelta() if item.get("source") == "Hugging Face Papers" else _ARXIV_ANNOUNCEMENT_LAG


def _is_after_month(item: dict[str, Any], month: str | None) -> bool:
    """The item is dated after the month its paper was submitted in."""
    dated = _parse_iso_date(item.get("published_at"))
    if month is None or dated is None:
        return False
    return (dated - _announcement_lag(item)).isoformat()[:7] > month


def _is_later_deposit_version(item: dict[str, Any]) -> bool:
    """The item is a new version of a Zenodo deposit that already existed."""
    deposit = str(item.get("record_identity") or "").removeprefix("zenodo-deposit:")
    record = own_zenodo_record(item)
    if not (deposit.isdigit() and record):
        return False
    # The deposit's own number is listed with its versions, but is none of them.
    if any(int(deposit) < int(known) < int(record) for known in item.get("deposit_records") or ()):
        return True
    return int(record) - int(deposit) >= _ZENODO_LATER_VERSION_GAP


def _split_doi(url: Any) -> tuple[str | None, int]:
    """The DOI a link names, in lower case and without its version, and that version or 0."""
    doi = _DOI_RE.search(str(url or "").casefold())
    if doi is None:
        return None, 0
    numbered = _DOI_VERSION_RE.fullmatch(doi[1])
    if numbered is None:
        return doi[1], 0
    return numbered[1] or numbered[3], int(numbered[2] or numbered[4])


def _doi_work(item: dict[str, Any]) -> tuple[str | None, int]:
    """The DOI of the item's work without a version, and the version, or 0 if it names none.

    Some records have the DOI of all versions and link the version they describe.
    """
    work, version = _split_doi(item.get("url"))
    if work is None:
        return None, 0
    linked = [_split_doi(url) for url in item.get("artifact_urls") or []]
    return work, max([version, *(number for name, number in linked if name == work)])


def _with_known_version(item: dict[str, Any], last_item: dict[str, Any]) -> dict[str, Any]:
    """The item, with the links that said which version it is when it no longer has them.

    OpenAlex named version 2 of W7201866319 on one day and no version on the next,
    with the same date. That does not make it the date of the first version.
    """
    work, version = _doi_work(last_item)
    if not version or _doi_work(item) != (work, 0):
        return item
    links = [last_item.get("url"), *(last_item.get("artifact_urls") or [])]
    named = [link for link in links if _split_doi(link) == (work, version)]
    return {**item, "artifact_urls": [*(item.get("artifact_urls") or []), *named]}


def _names_later_version(item: dict[str, Any]) -> bool:
    """The item is itself a later version: of a deposit, of a DOI, or of a repository."""
    return (
        item.get("source") == "GitHub Release"
        or _is_later_deposit_version(item)
        or _doi_work(item)[1] > 1
    )


def _is_dated_later(item: dict[str, Any], paper_published: str | None = None) -> bool:
    """The item's date is not that of the first version, which is older.

    The connectors label only some of these "updated", so the identifier decides,
    or an earlier date that Radar already has for the same paper.
    """
    source = item.get("source")
    if source == "arXiv" and item.get("event_kind") == "updated":
        return True
    if source in {"arXiv", "Hugging Face Papers"} and _is_after_month(item, _arxiv_month(item)):
        return True
    # Within that month, by the day the paper is known to have existed.
    if source in {"arXiv", "Hugging Face Papers"}:
        dated = _parse_iso_date(item.get("published_at"))
        for known in (item.get("numbered_by"), _parse_iso_date(paper_published)):
            if dated and known and dated - _announcement_lag(item) > known:
                return True
    # XBsleepy links the version it lists, such as 2612.07307v2.
    if _LATER_ARXIV_VERSION_RE.search(str(item.get("url") or "")):
        return True
    return _names_later_version(item)


def _is_new_version(item: dict[str, Any], paper_published: str | None = None) -> bool:
    """The item is shown to be a new version of something published earlier.

    arXiv's feed lists an older paper as "released" for some new versions, but also
    when it joins another category (2605.13542), so only the "updated" label is proof.
    """
    if item.get("source") == "arXiv":
        return item.get("event_kind") == "updated"
    return _is_dated_later(item, paper_published)


def _same_text(item: dict[str, Any], other: dict[str, Any]) -> bool:
    return all(
        str(item.get(field) or "").split() == str(other.get(field) or "").split()
        for field in ("title", "summary")
    )


def _is_listed_again(
    item: dict[str, Any], stamp: datetime, last_item: dict[str, Any], last_date: date
) -> bool:
    """The item is the version already seen, although its date is later.

    arXiv lists a paper again when it is added to another category, under the same
    "released" label as a new paper. Without a changed title or abstract nothing
    tells such a listing from a new version. XBsleepy takes over that listing date
    when its link does not name a version. Where a source gives nothing but a
    publication date, only a higher version in the DOI is one.
    """
    source = item.get("source")
    if source in _PUBLICATION_DATED and item.get("updated_at") in {None, item["published_at"]}:
        return _doi_work(item)[1] <= max(1, _doi_work(last_item)[1])
    if source == "XBsleepy":
        return not _LATER_ARXIV_VERSION_RE.search(str(item.get("url") or ""))
    if source == "arXiv":
        return item.get("event_kind") != "updated" and _same_text(item, last_item)
    if source == "Hugging Face Papers":
        return (stamp.date() - last_date).days <= 1 and _same_text(item, last_item)
    return False


def _publication_date(item: dict[str, Any]) -> str | None:
    """The item's publication date, or None when ``published_at`` holds another date.

    A date, or only a month when the arXiv identifier is all that states one.
    """
    source = item.get("source")
    month = _arxiv_month(item)
    if month and _is_after_month(item, month):
        return month
    if source in {"arXiv", "Hugging Face Papers"} and _is_dated_later(item):
        # The arXiv API, unlike the feed, dates the first version and the update apart.
        dated_apart = item.get("updated_at") not in {None, item.get("published_at")}
        return item["published_at"] if source == "arXiv" and dated_apart else month
    # DataCite's date is when the DOI was registered.
    if source == "DataCite":
        return month
    # Kaggle's list gives only the last update, which fills both date fields.
    if source == "Kaggle Dataset":
        return None
    # Until 2026-08-26 these two stored the last change here, and no updated_at.
    if source in {"GitHub", "Hugging Face"} and not item.get("updated_at"):
        return None
    # Dated by its creation, as its own date was unusable (#1016), or by its
    # latest activity, as the source gave no publication date.
    basis = str(item.get("published_basis") or "").strip().casefold()
    if basis in {"created", "activity"}:
        return None
    if basis == "month":
        return str(item["published_at"])[:7]
    if _names_later_version(item):
        return None
    # Zenodo dates the version. Until its deposit is verified, that can be a later
    # one, as it was for 31 of 198 such records from 2026-11-21 to 2026-12-21.
    if source == "Zenodo" and not item.get("record_identity"):
        return None
    return item.get("published_at") if _parse_iso_date(item.get("published_at")) else None


def _date_basis(source: Any, value: str | None) -> str | None:
    """What a record's date states: arXiv's feed dates the announcement, not the version.

    The feed gives midnight in New York, 04:00 or 05:00 UTC. XBsleepy copies that
    date when it does not have the submission time.
    """
    if value is None:
        return None
    if re.fullmatch(r"\d{4}-\d{2}", value):
        return "arxiv_identifier_month" if source in _PAPER_SOURCES else "source_month"
    stamp = _parse_timestamp(value)
    if (
        source in _PREPRINT_SOURCES
        and stamp is not None
        and stamp.hour in {4, 5}
        and stamp.minute == stamp.second == 0
    ):
        return "arxiv_announcement"
    return "source_date"


def _latest_publication_day(value: str | None) -> date | None:
    """The day of a publication date, or the last day of a month."""
    if value and re.fullmatch(r"\d{4}-\d{2}", value):
        year, month = int(value[:4]), int(value[5:])
        return date(year, month, calendar.monthrange(year, month)[1])
    return _parse_iso_date(value)


def classify_radar_freshness(
    *,
    published_at: str | None,
    first_seen_date: date,
    revised: bool,
    window_days: int = DEFAULT_WINDOW_DAYS,
) -> str:
    """Distinguish newly published releases, older newly added items, and updates."""
    if revised:
        return "updated"
    published = _latest_publication_day(published_at)
    if published is None:
        return "date_unverified"
    if (first_seen_date - published).days < window_days:
        return "newly_published"
    return "older_newly_added"


def _impact_score(record: dict[str, Any]) -> float | None:
    raw = record.get("impact")
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return float(raw)
    if isinstance(raw, dict):
        nested = raw.get("score")
        if isinstance(nested, (int, float)) and not isinstance(nested, bool):
            return float(nested)
    return None


def _catalog_text(record: dict[str, Any]) -> str:
    parts: list[str] = [
        str(record.get("name") or ""),
        str(record.get("description") or ""),
        str(record.get("primary_direction") or ""),
    ]
    parts.extend(str(value) for value in (record.get("aliases") or []))
    parts.extend(str(value) for value in (record.get("categories") or []))
    # A benchmark filed under two directions is found by the second one too.
    parts.extend((record.get("library_direction") or {}).get("categories") or [])
    return " ".join(part for part in parts if part)


def _anchor(url: str) -> str | None:
    """The artifact a link names. A DOI names a paper or dataset, with all its versions."""
    if match := _ARXIV_DOI_RE.match(url.strip()):
        return f"arxiv:{match.group(1)}"
    if match := _ZENODO_LINK_RE.search(url):
        return f"zenodo:{match.group(1) or match.group(2)}"
    if work := _split_doi(url)[0]:
        return f"doi:{work}"
    return artifact_identifier(url)


def _anchors(urls: Iterable[Any]) -> set[str]:
    return {anchor for url in urls if url and (anchor := _anchor(str(url)))}


def _page_anchor(url: Any) -> set[str]:
    """The exact page a link opens, for benchmarks published on a site of their own."""
    # Imported here, as in removed_records: the pipeline imports the build modules.
    from .pipeline import canonical_url

    text = str(url or "")
    if not text.startswith(("https://", "http://")):
        return set()
    return {f"page:{canonical_url(text).partition('://')[2].removeprefix('www.')}"}


def _radar_anchors(item: dict[str, Any]) -> set[str]:
    return _anchors([item.get("url"), *(item.get("artifact_urls") or [])])


def _match_anchors(record: _RadarRecord) -> set[str]:
    """What can tie a Radar record to a benchmark: its key, its artifacts and its own page.

    A Zenodo deposit counts with all its versions, as a benchmark can link any of them.

    The other pages it links are left out, because two benchmarks can share a
    project page.
    """
    item = record.item
    versions = {f"zenodo:{version}" for version in item.get("deposit_records") or ()}
    return {record.key, *versions, *_radar_anchors(item), *_page_anchor(item.get("url"))}


def _in_directions(record: dict[str, Any], directions: set[str]) -> bool:
    categories = (record.get("library_direction") or {}).get("categories") or []
    return not directions.isdisjoint(categories)


def _record_detail(record: dict[str, Any], shard_dir: Path) -> dict[str, Any]:
    shard = json.loads((shard_dir / f"{record['slug']}.json").read_text(encoding="utf-8"))
    detail = shard["record"]
    if detail.get("key") != record["key"]:
        raise ValueError(
            f"detail shard {record['slug']}.json does not match catalog key {record['key']}"
        )
    return detail


def _signal_repositories(record: dict[str, Any]) -> set[str]:
    """The repository of the record's attention signals, when it is the benchmark's own.

    The signals count the stars of a repository. For an LLM Stats benchmark that can
    be a harness that runs it, such as lm-evaluation-harness for AIME 2024, and a
    reviewed repository, or a review that found none, is better evidence anyway.
    """
    signals = record.get("attention_signals") or {}
    if record.get("repo_resolution_status") or signals.get("join") == "llm_stats_id":
        return set()
    # Already in anchor form: "gh:owner/repo", or several joined by commas.
    repositories = signals.get("repository")
    return set(repositories.split(",")) if repositories else set()


def load_catalog_anchors(
    index_payload: dict[str, Any], shard_dir: Path, *, directions: Iterable[str]
) -> dict[str, set[str]]:
    """Return ``{catalog key: exact artifact anchors}`` for records in ``directions``.

    The index row says only whether a paper, repository or dataset exists. Their
    links are in the record's detail shard, so a dataset or repository the record
    declares is matched as well as the link the record came from. For some records
    only the attention signals name the repository, joined by exact identity. A
    record that was reviewed against Agent Studies names its Radar record there, and
    the paper, repository, dataset and website that the study gives.

    A repository reviewed as a harness or a monorepo that holds a benchmark, such as
    openai/simple-evals, identifies none: its releases are about other things too.
    """
    wanted = set(directions)
    records = index_payload.get("benchmarks") or []
    broader = _anchors(
        artifact.get("url")
        for record in records
        if record.get("repo_kind") in _BROADER_REPOSITORY_KINDS
        for artifact in _record_detail(record, shard_dir).get("artifacts") or []
        if artifact.get("kind") == "repo"
    )
    anchors: dict[str, set[str]] = {}
    for record in records:
        if not _in_directions(record, wanted):
            continue
        detail = _record_detail(record, shard_dir)
        links = [
            record.get("source_url"),
            (record.get("released_reference") or {}).get("source_url"),
            *(artifact.get("url") for artifact in detail.get("artifacts") or []),
            *(detail.get("radar_links") or []),
        ]
        links = [link for link in links if link and _anchor(str(link)) not in broader]
        anchors[str(record["key"])] = {
            *_anchors(links).union(*map(_page_anchor, links)),
            *(_signal_repositories(record) - broader),
            *(detail.get("radar_keys") or ()),
        }
    return anchors


def _source_key(item: dict[str, Any]) -> str:
    """The key of the item's own source record, which no later evidence changes."""
    return f"radar:{str(item.get('source') or '').casefold()}:{observation_identity(item)}"


def _radar_key(item: dict[str, Any]) -> str:
    """The record's key in search results, or its deposit when it has versions."""
    if item.get("record_identity"):
        return f"radar:{item['record_identity']}"
    return _source_key(item)


def _first_seen(item: dict[str, Any], snapshot_date: date) -> date:
    """The day Radar discovered the item, which can precede its first snapshot row."""
    discovered = _parse_iso_date(item.get("discovered_at"))
    return min(discovered, snapshot_date) if discovered else snapshot_date


def _source_stamp(item: dict[str, Any]) -> tuple[datetime, str] | None:
    """The moment the source says the item last changed, parsed and as written.

    A publication date can be later than that: Zenodo's is a day in the depositor's
    time zone. It counts only when the source gives no other.
    """
    for value in (item.get("updated_at"), item.get("published_at")):
        if (parsed := _parse_timestamp(value)) is not None:
            return parsed, str(value)
    return None


def _deposit_version(item: dict[str, Any]) -> int:
    """The number of a Zenodo record, higher for each new version of its deposit, or 0."""
    return int(own_zenodo_record(item) or 0)


@dataclass
class _RadarRecord:
    """One Radar record, read from all its sightings in date order."""

    key: str
    item: dict[str, Any]
    first_seen: date
    snapshot_date: date
    stamp: tuple[datetime, str] | None
    # The source's own time of the latest revision since Radar first saw the
    # record, or None. A record first seen as a new version has one too.
    revised_at: str | None
    # The source that gave that time.
    revised_by: str | None
    published_at: str | None
    # Names the latest event after the source record that showed it. ``key`` can
    # change when Radar learns later that the record belongs to a Zenodo deposit,
    # and that must not announce the same event again.
    event_id: str

    @classmethod
    def first(
        cls,
        key: str,
        items: list[dict[str, Any]],
        snapshot_date: date,
        paper_published: str | None,
    ) -> _RadarRecord:
        item = latest_version(items)
        stamp = _source_stamp(item)
        revised = stamp is not None and _is_new_version(item, paper_published)
        return cls(
            key=key,
            item=item,
            first_seen=min(_first_seen(row, snapshot_date) for row in items),
            snapshot_date=snapshot_date,
            stamp=stamp,
            revised_at=stamp[1] if revised else None,
            revised_by=item.get("source") if revised else None,
            published_at=_earliest_publication(items),
            event_id=f"{_source_key(item)}:first-seen",
        )

    @property
    def event_date(self) -> str:
        """When the latest event happened; seeing the same version again is none."""
        first_seen = self.first_seen.isoformat()
        return max(self.revised_at or first_seen, first_seen)

    @property
    def revised_basis(self) -> str | None:
        """What ``revised_at`` states. DataCite gives the registration of a version's DOI."""
        if self.revised_by == "DataCite":
            return "doi_registration"
        return _date_basis(self.revised_by, self.revised_at)

    def see(self, items: list[dict[str, Any]], snapshot_date: date) -> None:
        """Add a later day's sighting.

        Only a later source time or a later version of a deposit makes it a
        revision. The source's label does not: Hugging Face calls an unchanged
        repository "released" one day and "updated" the next, Zenodo calls almost
        every new deposit "updated", and Kaggle calls each revision "discovered".
        """
        items = [_with_known_version(row, self.item) for row in items]
        item = latest_version(items)
        stamp = _source_stamp(item)
        version, known = _deposit_version(item), _deposit_version(self.item)
        # DataCite's time is the registration of a DOI. It says nothing about a
        # change, and Zenodo's own time for the same version differs from it.
        from_datacite = item.get("source") == "DataCite"
        comparable = not from_datacite and self.item.get("source") != "DataCite"
        if version != known:
            older = version < known
            revised = not older and _is_later_deposit_version(item)
        elif stamp and self.stamp and comparable:
            older = stamp[0] < self.stamp[0]
            revised = stamp[0] > self.stamp[0] and not _is_listed_again(
                item, stamp[0], self.item, self.stamp[0].date()
            )
        else:
            older = from_datacite and self.item.get("source") != "DataCite"
            revised = False
        if stamp and revised:
            self.revised_at, self.revised_by = stamp[1], item.get("source")
            # A new version of a deposit is a source record of its own.
            event = "first-seen" if version != known else f"updated:{stamp[1]}"
            self.event_id = f"{_source_key(item)}:{event}"
        if stamp and not older:
            self.stamp = stamp
        self.published_at = _earliest_publication(items, self.published_at)
        self.first_seen = min(self.first_seen, *(_first_seen(row, snapshot_date) for row in items))
        self.snapshot_date = snapshot_date
        if not older:  # An older version of a deposit does not replace a newer one.
            self.item = item


def latest_version(items: list[dict[str, Any]]) -> dict[str, Any]:
    """The newest of one record's rows in a snapshot, whatever order they are in."""

    def rank(item: dict[str, Any]) -> tuple[int, bool, datetime, str, str]:
        stamp = _source_stamp(item)
        return (
            _deposit_version(item),
            item.get("source") != "DataCite",
            stamp[0] if stamp else datetime.min.replace(tzinfo=UTC),
            str(item.get("source")),
            str(item.get("source_id")),
        )

    return max(items, key=rank)


def _earliest_publication(items: list[dict[str, Any]], *known: str | None) -> str | None:
    dates = [value for value in (*known, *map(_publication_date, items)) if value]

    def by_day(value: str) -> tuple[date, str]:
        day = _latest_publication_day(value) or date.max
        # A full date in or just after a month says more than the month does.
        return (day if _parse_iso_date(value) else day + _ARXIV_ANNOUNCEMENT_LAG), value

    return min(dates, key=by_day, default=None)


def _catalog_as_of_date(index_payload: dict[str, Any], snapshots: Sequence[dict[str, Any]]) -> date:
    dates: list[date] = []
    for snapshot in snapshots:
        parsed = _parse_iso_date(snapshot.get("date"))
        if parsed is not None:
            dates.append(parsed)
    for record in index_payload.get("benchmarks") or []:
        for field in ("collected_at", "released"):
            parsed = _parse_iso_date(record.get(field))
            if parsed is not None:
                dates.append(parsed)
    return max(dates) if dates else date(2026, 1, 1)


def taxonomy_directions(index_payload: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Return ``{direction_id: category_meta}`` from the catalog's Library taxonomy."""
    taxonomy = index_payload.get("library_taxonomy")
    categories = taxonomy.get("categories") if isinstance(taxonomy, dict) else None
    return {
        str(category["id"]): dict(category)
        for category in (categories if isinstance(categories, list) else [])
        if isinstance(category, dict) and category.get("id")
    }


def _window_start(as_of_date: date, days: int) -> date:
    """First day of a window of ``days`` dates ending on ``as_of_date``."""
    return as_of_date - timedelta(days=min(days - 1, (as_of_date - date.min).days))


def _mark_arxiv_numbering(
    items: Iterable[dict[str, Any]], tops: dict[str, dict[date, int]]
) -> None:
    """Set ``numbered_by``: the first day arXiv announced this paper's number or a higher one.

    arXiv numbers the papers of a month in order, so the paper existed by then.
    ``tops`` keeps the highest number per month and announcement day.
    """
    numbered: list[tuple[dict[str, Any], dict[date, int], int]] = []
    for item in items:
        source = item.get("source")
        if source not in {"arXiv", "Hugging Face Papers"} or not (paper := _arxiv_id(item)):
            continue
        month, _, number = paper.partition(".")
        top = tops.setdefault(month, {})
        published = item.get("published_at")
        if source == "arXiv":
            if _date_basis(source, published) != "arxiv_announcement":
                continue
            day = _parse_iso_date(published)
            top[day] = max(top.get(day, 0), int(number))
        numbered.append((item, top, int(number)))
    for item, top, number in numbered:
        item["numbered_by"] = min(
            (day for day, highest in top.items() if highest >= number), default=None
        )


def _radar_records(
    snapshots: Sequence[dict[str, Any]], *, window_start: date, version_map: VersionMap | None
) -> list[tuple[_RadarRecord, set[str]]]:
    """Records whose latest event is in the window, each with its exact links.

    Read once for all directions, so a build of every feed stays O(N).
    """
    published_snapshots, _ = hide_copies_of_present_originals(list(snapshots))
    # Marked on copies, as search does: versions of one deposit are one record.
    published_snapshots = [
        {**snap, "evidence_items": [dict(item) for item in snap.get("evidence_items") or []]}
        for snap in published_snapshots
    ]
    annotate_deposits(
        (item for snap in published_snapshots for item in snap["evidence_items"]), version_map
    )
    records: dict[str, _RadarRecord] = {}
    # The earliest date per arXiv paper, from the sources that list preprints,
    # and of the first version of each work with a numbered DOI.
    papers: dict[str, str] = {}
    arxiv_numbers: dict[str, dict[date, int]] = {}
    for snapshot in sorted(published_snapshots, key=lambda snap: str(snap.get("date") or "")):
        snap_date = _parse_iso_date(snapshot.get("date"))
        if snap_date is None:
            continue
        _mark_arxiv_numbering(snapshot["evidence_items"], arxiv_numbers)
        sightings: dict[str, list[dict[str, Any]]] = {}
        for item in snapshot["evidence_items"]:
            sightings.setdefault(_radar_key(item), []).append(item)
            if item.get("source") in _PREPRINT_SOURCES and (paper := _arxiv_id(item)):
                if dated := _earliest_publication([item], papers.get(paper)):
                    papers[paper] = dated
            work, version = _doi_work(item)
            if version == 1 and (dated := _earliest_publication([item], papers.get(work))):
                papers[work] = dated
        for key, items in sightings.items():
            if key in records:
                records[key].see(items, snap_date)
            else:
                on_hub = items[0].get("source") == "Hugging Face Papers"
                known = papers.get(_arxiv_id(items[0])) if on_hub else None
                records[key] = _RadarRecord.first(key, items, snap_date, known)
    for record in records.values():
        # arXiv can make a paper public weeks after its submission, so only the
        # source that can give a later version's date takes the earlier one.
        if record.item.get("source") == "Hugging Face Papers":
            known = papers.get(_arxiv_id(record.item))
            record.published_at = _earliest_publication([], record.published_at, known)
        work, version = _doi_work(record.item)
        if version > 1:
            record.published_at = _earliest_publication([], record.published_at, papers.get(work))
    return [
        (record, _match_anchors(record))
        for record in records.values()
        if _parse_iso_date(record.event_date) >= window_start
    ]


def build_topic_radar(
    index_payload: dict[str, Any],
    snapshots: Sequence[dict[str, Any]],
    *,
    catalog_anchors: Mapping[str, set[str]],
    version_map: VersionMap | None = None,
    directions: Sequence[str],
    terms: Sequence[str] = (),
    days: int = DEFAULT_WINDOW_DAYS,
    limit: int = DEFAULT_LIMIT,
    _as_of_date: date | None = None,
    _prepared_radar: list[tuple[_RadarRecord, set[str]]] | None = None,
) -> dict[str, Any]:
    """Build a reusable topic radar over local catalog and Radar snapshot artifacts.

    ``limit`` shortens each section and has no upper bound: ``total_matching``
    says how many entries match, and passing it as ``limit`` returns all of them.
    """
    if not directions:
        raise ValueError("at least one direction is required")
    if days < 1:
        raise ValueError("days must be at least 1")
    if limit < 1:
        raise ValueError("limit must be at least 1")

    known_directions = taxonomy_directions(index_payload)
    normalized_directions: list[str] = []
    for raw in directions:
        value = str(raw).strip()
        if not value:
            continue
        if value not in known_directions:
            raise ValueError(f"unknown direction {value!r}")
        if value not in normalized_directions:
            normalized_directions.append(value)
    if not normalized_directions:
        raise ValueError("at least one direction is required")

    cleaned_terms = _normalize_terms(terms)
    patterns = {term: _term_pattern(term) for term in cleaned_terms}
    direction_set = set(normalized_directions)
    as_of_date = _as_of_date or _catalog_as_of_date(index_payload, snapshots)
    window_start = _window_start(as_of_date, days)

    # 1. Existing catalog benchmarks (strictly separate from Radar observations).
    direction_benchmarks: list[dict[str, Any]] = []
    catalog_term_hits: dict[str, list[str]] = {}
    anchor_to_catalog_keys: dict[str, list[str]] = {}
    for record in index_payload.get("benchmarks") or []:
        if not _in_directions(record, direction_set):
            continue
        direction_benchmarks.append(record)
        key = str(record.get("key") or "")
        for anchor in catalog_anchors.get(key, ()):
            anchor_to_catalog_keys.setdefault(anchor, []).append(key)

    catalog_matches: list[dict[str, Any]] = []
    catalog_counts: Counter[str] = Counter()
    for record in direction_benchmarks:
        hits = _matched_terms(_catalog_text(record), patterns)
        catalog_term_hits[str(record.get("key") or "")] = hits
        if cleaned_terms and not hits:
            continue
        freshness = classify_catalog_freshness(record, as_of_date=as_of_date, window_days=days)
        catalog_counts[freshness] += 1
        slug = str(record.get("slug") or "")
        catalog_matches.append(
            {
                "key": record.get("key"),
                "slug": slug,
                "name": record.get("name"),
                "source": record.get("source"),
                "released": record.get("released"),
                "collected_at": record.get("collected_at"),
                "freshness": freshness,
                "url": f"{SITE_URL}/benchmarks/{slug}/" if slug else None,
                "source_url": record.get("source_url"),
                "directions": list((record.get("library_direction") or {}).get("categories") or []),
                "matched_terms": hits,
                "impact_score": _impact_score(record),
            }
        )

    catalog_matches.sort(
        key=lambda item: (
            item["freshness"] == "newly_published",
            item["freshness"] == "older_recently_collected",
            str(item.get("released") or ""),
            float(item["impact_score"]) if item.get("impact_score") is not None else -1.0,
            str(item.get("key") or ""),
        ),
        reverse=True,
    )

    # 2. Radar records with an event in the window, each listed once.
    if _prepared_radar is None:
        _prepared_radar = _radar_records(
            snapshots, window_start=window_start, version_map=version_map
        )

    radar_matches: list[dict[str, Any]] = []
    term_matches: list[dict[str, Any]] = []
    for record, record_anchors in _prepared_radar:
        matched_catalog_keys = sorted(
            {key for anchor in record_anchors for key in anchor_to_catalog_keys.get(anchor, ())}
        )
        if not cleaned_terms and not matched_catalog_keys:
            continue
        item = record.item
        # A subtopic narrows the direction: a term must appear in the record or
        # in the catalog benchmark it belongs to.
        text = f"{item.get('title') or ''} {item.get('summary') or ''}"
        found = {
            *_matched_terms(text, patterns),
            *(term for match in matched_catalog_keys for term in catalog_term_hits[match]),
        }
        if cleaned_terms and not found:
            continue
        section = radar_matches if matched_catalog_keys else term_matches
        section.append(
            {
                "key": record.key,
                "title": item.get("title"),
                "source": item.get("source"),
                "source_id": item.get("source_id"),
                "url": item.get("url"),
                "event_kind": item.get("event_kind"),
                "event_id": record.event_id,
                "event_date": record.event_date,
                "published_at": record.published_at,
                "published_basis": _date_basis(item.get("source"), record.published_at),
                "revised_at": record.revised_at,
                "revised_basis": record.revised_basis,
                "first_seen_date": record.first_seen.isoformat(),
                "snapshot_date": record.snapshot_date.isoformat(),
                "freshness": classify_radar_freshness(
                    published_at=record.published_at,
                    first_seen_date=record.first_seen,
                    revised=record.revised_at is not None,
                    window_days=days,
                ),
                "matched_terms": [term for term in cleaned_terms if term in found],
                "matched_catalog_keys": matched_catalog_keys,
            }
        )

    def radar_section(matches: list[dict[str, Any]]) -> dict[str, Any]:
        matches.sort(key=lambda entry: (entry["event_date"], entry["key"]), reverse=True)
        counts = Counter(entry["freshness"] for entry in matches)
        return {
            "window_start": window_start.isoformat(),
            "window_end": as_of_date.isoformat(),
            "total_matching": len(matches),
            "count": min(len(matches), limit),
            "summary_counts": {name: counts[name] for name in _RADAR_FRESHNESS},
            "items": matches[:limit],
        }

    generated = [str(snap["generated_at"]) for snap in snapshots if snap.get("generated_at")]
    direction_labels = [
        {
            "id": direction_id,
            "name": (known_directions.get(direction_id) or {}).get("name") or direction_id,
        }
        for direction_id in normalized_directions
    ]

    return {
        "topic": {
            "directions": normalized_directions,
            "direction_labels": direction_labels,
            "terms": cleaned_terms,
            "window_days": days,
            "as_of": as_of_date.isoformat(),
            "latest_generated_at": max(generated, key=_parse_timestamp, default=None),
            "window_start": window_start.isoformat(),
        },
        "feed_urls": [
            f"{SITE_URL}/feeds/directions/{direction_id}.xml"
            for direction_id in normalized_directions
        ],
        "library_urls": [
            f"{SITE_URL}/library/?dir={direction_id}" for direction_id in normalized_directions
        ],
        "catalog": {
            "direction_total": len(direction_benchmarks),
            "total_matching": len(catalog_matches),
            "count": min(len(catalog_matches), limit),
            "summary_counts": {
                "newly_published": catalog_counts["newly_published"],
                "older_recently_collected": catalog_counts["older_recently_collected"],
                "established": catalog_counts["established"],
                "release_date_unknown": catalog_counts["release_date_unknown"],
            },
            "items": catalog_matches[:limit],
        },
        "radar_updates": radar_section(radar_matches),
        "radar_term_matches": radar_section(term_matches),
    }


_FRESHNESS_LABELS = {
    "newly_published": "Newly published",
    "older_newly_added": "Older benchmark, newly added",
    "older_recently_collected": "Older benchmark, recently collected",
    "established": "Established",
    "updated": "Updated",
    "release_date_unknown": "Release date unknown",
    "date_unverified": "Release date unverified",
}


_DATE_BASIS_NOTES = {
    "arxiv_announcement": " (arXiv announcement)",
    "arxiv_identifier_month": " (month in the arXiv identifier)",
    "source_month": " (the source gives only the month)",
    "doi_registration": " (DOI registration)",
}


def radar_date_text(entry: dict[str, Any], event: str) -> str:
    """The entry's "published" or "revised" date, with what it states when not that day."""
    value = entry[f"{event}_at"]
    if value is None:
        return "unverified"
    return f"{value}{_DATE_BASIS_NOTES.get(entry[f'{event}_basis'], '')}"


def _shown_of_total(section: dict[str, Any]) -> str:
    return f"{section['count']} of {section['total_matching']}"


def _rss_date(value: datetime) -> str:
    return format_datetime(value.astimezone(UTC), usegmt=True)


def topic_radar_rss_tree(
    payload: dict[str, Any],
    *,
    feed_title: str | None = None,
    feed_url: str | None = None,
    channel_link: str | None = None,
) -> ET.ElementTree:
    """Render a deterministic RSS 2.0 feed from a topic radar payload.

    ``feed_url`` is where this exact feed is published. A local export has no
    such address, and naming the direction's public feed would lose its terms.
    """
    topic = payload["topic"]
    labels = ", ".join(entry["name"] for entry in topic["direction_labels"])
    title = feed_title or f"Benchmark Radar — {labels}"
    if topic["terms"] and not feed_title:
        title += f" ({', '.join(topic['terms'])})"
    link = channel_link or (
        payload["library_urls"][0] if payload["library_urls"] else f"{SITE_URL}/library/"
    )

    term_matches = payload["radar_term_matches"]
    root = ET.Element("rss", {"version": "2.0"})
    channel = ET.SubElement(root, "channel")
    ET.SubElement(channel, "title").text = title
    ET.SubElement(channel, "link").text = link
    ET.SubElement(channel, "description").text = (
        f"Benchmarks and recent updates for {labels}. "
        "Each item distinguishes newly published benchmarks from older ones. "
        f"This feed lists {_shown_of_total(payload['radar_updates'])} matching Radar updates "
        f"since {topic['window_start']} and {_shown_of_total(payload['catalog'])} matching "
        f"catalog benchmarks; the full direction is at {link}"
        + (
            f". It also lists {_shown_of_total(term_matches)} Radar records that match the "
            "terms but no benchmark in these directions, so they may be from another field"
            if term_matches["count"]
            else ""
        )
    )
    ET.SubElement(channel, "language").text = "en"
    if feed_url:
        ET.SubElement(
            channel,
            f"{{{ATOM_NAMESPACE}}}link",
            {"href": feed_url, "rel": "self", "type": "application/rss+xml"},
        )

    as_of_dt = _parse_timestamp(topic["as_of"]) or datetime(2026, 1, 1, tzinfo=UTC)
    radar_entries = [*payload["radar_updates"]["items"], *term_matches["items"]]
    # As in the daily feed: when the latest snapshot was made. Its collection can
    # go on for some minutes, so an event can be a little later than that. The
    # catalog can be newer than the snapshots, and ``as_of`` covers its dates.
    generated = _parse_timestamp(topic["latest_generated_at"])
    events = (_parse_timestamp(entry["event_date"]) for entry in radar_entries)
    built = max(filter(None, (as_of_dt, generated, *events)))
    ET.SubElement(channel, "lastBuildDate").text = _rss_date(built)

    # Emit Radar updates first (recent activity), then Catalog entries (existing benchmarks),
    # clearly labelling layer and freshness on every item.
    for entry in radar_entries:
        freshness_label = _FRESHNESS_LABELS.get(entry["freshness"], entry["freshness"])
        if not entry["matched_catalog_keys"]:
            freshness_label += " · matches terms only"
        item = ET.SubElement(channel, "item")
        ET.SubElement(item, "title").text = f"[Radar · {freshness_label}] {entry['title']}"
        item_url = entry.get("url") or link
        ET.SubElement(item, "link").text = item_url
        ET.SubElement(item, "guid", {"isPermaLink": "false"}).text = entry["event_id"]
        ET.SubElement(item, "pubDate").text = _rss_date(
            _parse_timestamp(entry["event_date"]) or as_of_dt
        )
        details = [
            f"Status: {freshness_label}",
            f"Source: {entry.get('source') or 'unknown'}",
            f"Published: {radar_date_text(entry, 'published')}",
            f"First seen by Benchmark Radar: {entry.get('first_seen_date')}",
        ]
        if entry["revised_at"]:
            details.append(f"Updated: {radar_date_text(entry, 'revised')}")
        if entry.get("matched_terms"):
            details.append(f"Subtopic terms: {', '.join(entry['matched_terms'])}")
        ET.SubElement(item, "description").text = "; ".join(details) + "."

    for entry in payload["catalog"]["items"]:
        freshness_label = _FRESHNESS_LABELS.get(entry["freshness"], entry["freshness"])
        item = ET.SubElement(channel, "item")
        ET.SubElement(item, "title").text = f"[Catalog · {freshness_label}] {entry['name']}"
        item_url = entry.get("url") or entry.get("source_url") or link
        ET.SubElement(item, "link").text = item_url
        ET.SubElement(item, "guid", {"isPermaLink": "false"}).text = f"catalog:{entry['key']}"
        if released := _parse_timestamp(entry.get("released")):
            ET.SubElement(item, "pubDate").text = _rss_date(released)
        details = [
            f"Status: {freshness_label}",
            f"Source: {entry.get('source') or 'unknown'}",
            f"Released: {entry.get('released') or 'unknown'}",
        ]
        if entry.get("collected_at"):
            details.append(f"Catalog snapshot: {entry['collected_at']}")
        if entry.get("source_url"):
            details.append(f"Primary link: {entry['source_url']}")
        ET.SubElement(item, "description").text = "; ".join(details) + "."

    return ET.ElementTree(root)


def render_topic_radar_rss(
    payload: dict[str, Any],
    *,
    feed_title: str | None = None,
    feed_url: str | None = None,
    channel_link: str | None = None,
) -> str:
    """Serialize a topic radar RSS feed to a deterministic UTF-8 XML string."""
    tree = topic_radar_rss_tree(
        payload,
        feed_title=feed_title,
        feed_url=feed_url,
        channel_link=channel_link,
    )
    ET.indent(tree, space="  ")
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        + ET.tostring(tree.getroot(), encoding="unicode")
        + "\n"
    )


def write_direction_feeds(
    index_payload: dict[str, Any],
    snapshots: Sequence[dict[str, Any]],
    output_dir: Path = DEFAULT_DIRECTION_FEEDS_DIR,
    *,
    shard_dir: Path,
    days: int = DEFAULT_WINDOW_DAYS,
    limit: int = DEFAULT_LIMIT,
) -> dict[str, Any]:
    """Generate one deterministic RSS 2.0 feed per Library direction."""
    directions = taxonomy_directions(index_payload)
    output_dir.mkdir(parents=True, exist_ok=True)
    as_of_date = _catalog_as_of_date(index_payload, snapshots)
    prepared_radar = _radar_records(
        snapshots, window_start=_window_start(as_of_date, days), version_map=None
    )
    anchors = load_catalog_anchors(index_payload, shard_dir, directions=directions)
    written: list[str] = []
    for direction_id in sorted(directions):
        payload = build_topic_radar(
            index_payload,
            snapshots,
            catalog_anchors=anchors,
            directions=[direction_id],
            days=days,
            limit=limit,
            _as_of_date=as_of_date,
            _prepared_radar=prepared_radar,
        )
        feed_url = f"{SITE_URL}/feeds/directions/{direction_id}.xml"
        xml_text = render_topic_radar_rss(payload, feed_url=feed_url)
        target = output_dir / f"{direction_id}.xml"
        target.write_text(xml_text, encoding="utf-8")
        written.append(direction_id)
    return {"output_dir": str(output_dir), "feed_count": len(written), "directions": written}


def validate_radar_name(name: str) -> str:
    cleaned = name.strip()
    if not RADAR_NAME_RE.fullmatch(cleaned):
        raise ValueError(
            "radar name must match ^[a-z0-9][a-z0-9_-]{0,63}$ (lowercase letters, digits, - and _)"
        )
    return cleaned


def _is_saved_radar(payload: Any, name: str) -> bool:
    """Whether a file holds what `SavedRadarStore.save` writes."""
    if not isinstance(payload, dict) or payload.get("name") != name:
        return False
    texts = [payload.get("directions"), payload.get("terms")]
    counts = [payload.get("days"), payload.get("limit")]
    return (
        all(isinstance(value, list) for value in texts)
        and all(isinstance(entry, str) and entry.strip() for value in texts for entry in value)
        and bool(payload["directions"])
        and all(type(value) is int and value >= 1 for value in counts)
    )


class SavedRadarStore:
    """Local JSON storage for reusable user-configured topic radars."""

    def __init__(self, root: Path) -> None:
        self.root = root / "radars"

    def _path(self, name: str) -> Path:
        safe = validate_radar_name(name)
        return self.root / f"{safe}.json"

    def save(
        self,
        name: str,
        *,
        directions: Sequence[str],
        terms: Sequence[str] = (),
        days: int = DEFAULT_WINDOW_DAYS,
        limit: int = DEFAULT_LIMIT,
    ) -> dict[str, Any]:
        safe = validate_radar_name(name)
        if not directions:
            raise ValueError("at least one direction is required")
        if days < 1:
            raise ValueError("days must be at least 1")
        if limit < 1:
            raise ValueError("limit must be at least 1")
        config = {
            "schema_version": TOPIC_RADAR_SCHEMA_VERSION,
            "name": safe,
            "directions": list(dict.fromkeys(str(d).strip() for d in directions if str(d).strip())),
            "terms": _normalize_terms(terms),
            "days": int(days),
            "limit": int(limit),
        }
        self.root.mkdir(parents=True, exist_ok=True)
        target = self._path(safe)
        fd, tmp_name = tempfile.mkstemp(prefix=f".{safe}.", suffix=".tmp", dir=self.root)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(config, handle, ensure_ascii=False, indent=2, sort_keys=True)
                handle.write("\n")
            os.replace(tmp_name, target)
        except Exception:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise
        return config

    def load(self, name: str) -> dict[str, Any]:
        path = self._path(name)
        if not path.is_file():
            raise FileNotFoundError(f"saved radar {name!r} was not found")
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            payload = None
        if not _is_saved_radar(payload, path.stem):
            raise ValueError(f"saved radar {name!r} is damaged: {path}")
        return payload

    def list_radars(self) -> tuple[list[dict[str, Any]], list[str]]:
        """The saved radars, and the files that cannot be read as one."""
        radars: list[dict[str, Any]] = []
        damaged: list[str] = []
        for path in sorted(self.root.glob("*.json")):
            try:
                radars.append(self.load(path.stem))
            except (OSError, ValueError):
                damaged.append(str(path))
        return radars, damaged

    def delete(self, name: str) -> bool:
        path = self._path(name)
        if not path.is_file():
            return False
        path.unlink()
        return True
