"""Normalize registered leaderboard snapshots into the shared benchmark catalog.

All adapters emit the same records, series, observations and cited documents.
Source names preserve provenance and never determine a record's eligibility.
Missing fields stay unknown until reviewed evidence supplies them. Identity
links do not merge source records, transfer scores or establish a test protocol.

LLM Stats and Artificial Analysis use the CSV adapter here. Their model-release
dates are labelled proxies, not evaluation dates. A declared maximum can be
contradicted by the observations; it never establishes a percentage scale on
its own. Each series carries its measured direction and display metadata.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .catalog_names import display_name
from .catalog_snapshot_adapters import (
    SCORE_SERIES_POLICIES,
    CatalogSnapshotAdapterError,
    adapt_catalog_row,
)
from .score_summary import score_summary
from .search_impact import impact_counts, impact_scores, search_order_fields

CATALOG_SCHEMA_VERSION = 1

DEFAULT_OUTPUT_DIR = Path("data/catalog")

LLM_STATS_SNAPSHOT_ID = "llm_stats_2026-08-17"
LLM_STATS_SOURCE = "llm_stats"
LLM_STATS_KEY_PREFIX = "llm-stats"

ARTIFICIAL_ANALYSIS_SNAPSHOT_ID = "artificial_analysis_2026-08-25"
ARTIFICIAL_ANALYSIS_SOURCE = "artificial_analysis"
ARTIFICIAL_ANALYSIS_KEY_PREFIX = "artificial-analysis"

# Publication identity stays separate from input shape. Registry-selected
# adapters translate source rows before this map supplies their catalog keys.
SOURCES = {
    LLM_STATS_SNAPSHOT_ID: (LLM_STATS_SOURCE, LLM_STATS_KEY_PREFIX),
    ARTIFICIAL_ANALYSIS_SNAPSHOT_ID: (ARTIFICIAL_ANALYSIS_SOURCE, ARTIFICIAL_ANALYSIS_KEY_PREFIX),
    "benchmark_saturation_2026-11-04": ("benchmark_saturation", "benchmark-saturation"),
    "aider_2026-11-27": ("aider", "aider"),
    "mteb_2026-12-19": ("mteb", "mteb"),
    "harbor_hub_2026-12-21": ("harbor_hub", "harbor-hub"),
    "evalscope_2026-12-21": ("evalscope", "evalscope"),
    "huggingface_bench_2026-12-26": ("huggingface_bench", "huggingface-bench"),
    "huggingface_hub_stats_2026-12-29": ("huggingface_hub_stats", "huggingface-hub-stats"),
}
# Sources a scheduled refresh re-exports (#1661). Each refresh renames the
# snapshot after its crawl date, `claire_radar_2026-12-20`, so these are found
# by the id before the date rather than listed one id at a time.
REFRESHED_SOURCES = {
    "claire_radar": ("claire_radar", "claire-radar"),
}
_DATED_SNAPSHOT_ID = re.compile(r"(?P<name>[a-z0-9_]+)_\d{4}-\d{2}-\d{2}")


def snapshot_source(snapshot_id: str) -> tuple[str, str] | None:
    """The (source, key prefix) a registered snapshot publishes under, if any."""
    if snapshot_id in SOURCES:
        return SOURCES[snapshot_id]
    match = _DATED_SNAPSHOT_ID.fullmatch(snapshot_id)
    return REFRESHED_SOURCES.get(match["name"]) if match else None


_SLUG_STRIP = re.compile(r"[^a-z0-9]+")
# Hosts that answer every http:// request with a permanent redirect to the same
# https:// URL (checked 2026-10-26). A source that still writes http:// for them
# costs each reader and crawler a redirect hop, so the link is published as the
# address the host sends them to. Any other host keeps the scheme it was given:
# rewriting a host that only speaks http would break the link.
_HTTPS_HOSTS = frozenset({"arxiv.org", "github.com", "robodojo-benchmark.com"})

# One organization, one name, across all sources.
#
# The aggregator names an organization however its own catalog spells it, and
# that spelling is not always the one the curated registry uses for the same
# company. Left unmapped, `Alibaba Cloud / Qwen Team` and `Qwen` are two
# organizations to every count, color and brand glyph on the site, and the two
# largest crawled publishers end up with no mark at all -- not because no mark
# exists, but because the key did not match.
#
# Each entry below was confirmed by reading the model lines on both sides, not
# by name similarity: the vendor's `Alibaba Cloud / Qwen Team` rows are Qwen
# models, its `Zhipu AI` rows are GLM models. Organizations that merely sound
# related are absent -- Microsoft publishes Phi and is not OpenAI, OpenBMB
# publishes MiniCPM and has no curated twin. A merge here asserts same
# publisher, so an unverified one would be a wrong attribution, which is the
# error this module exists to avoid.
#
# `Google` is canonical over the curated layer's `Google DeepMind` (issue
# #261): the releasing entity names the organization. That direction is the
# reverse of the other three, so the curated YAML was rewritten to match
# rather than aliased here -- this map only ever sees crawled vendor strings,
# and the vendor already says `Google`.
CANONICAL_ORGANIZATIONS = {
    "Alibaba Cloud / Qwen Team": "Qwen",
    "Mistral AI": "Mistral",
    "Zhipu AI": "Z.ai",
    # Artificial Analysis spells the same four vendors its own way. Each pair
    # below was confirmed the same way as the three above, by reading the model
    # lines on both sides rather than by name similarity: the `Alibaba` rows are
    # 14 Qwen models, `Kimi` publishes the Kimi K2 line Moonshot AI publishes,
    # `SpaceXAI` publishes Grok, and `Z AI` publishes GLM. Left unmapped these
    # were 20 duplicate models on the site, one under each spelling.
    "Alibaba": "Qwen",
    "Kimi": "Moonshot AI",
    "SpaceXAI": "xAI",
    "Z AI": "Z.ai",
}


def canonical_organization(name: str | None) -> str | None:
    """The one name this project uses for an organization, or None.

    Unknown names pass through unchanged: a name absent from the map is a
    distinct organization, not an error, and 29 of the 33 crawled publishers
    are exactly that.
    """
    if name is None:
        return None
    cleaned = name.strip()
    if not cleaned:
        return None
    return CANONICAL_ORGANIZATIONS.get(cleaned, cleaned)


class CatalogError(ValueError):
    """Raised when a snapshot cannot be normalized into catalog records."""


def slugify(key: str) -> str:
    """A filesystem and URL safe form of a record key.

    Source ids are not safe to use as filenames. llm-stats issues ids such as
    `community:07c9946d-dcf0-4977-a640-a6b1356b4f0b`, and OpenCompass uses
    `1248__MMMU`; colons, slashes and non-ASCII all appear. The slug is emitted
    into the record so no consumer has to recompute it and risk disagreeing
    about the shard filename.
    """
    slug = _SLUG_STRIP.sub("-", key.lower()).strip("-")
    if not slug:
        raise CatalogError(f"key {key!r} has no slug-safe characters")
    return slug


def assign_slugs(keys: list[str]) -> dict[str, str]:
    """Slugs for every key, with deterministic suffixes when two collide.

    Collisions are resolved in sorted key order rather than input order so the
    same input always produces the same assignment, whatever order the rows
    happened to arrive in.
    """
    assigned: dict[str, str] = {}
    used: set[str] = set()
    for key in sorted(keys):
        base = slugify(key)
        slug = base
        count = 1
        # A "-N" suffix can land on another key's natural slug (two variants of
        # "vending bench" collide onto "vending-bench-2" while a real
        # "vending-bench-2" key already owns that slug), so keep bumping until
        # the slug is globally free rather than trusting the per-base counter.
        while slug in used:
            count += 1
            slug = f"{base}-{count}"
        used.add(slug)
        assigned[key] = slug
    return assigned


def finite_float(value: str) -> float | None:
    text = (value or "").strip()
    if not text:
        return None
    try:
        parsed = float(text)
    except ValueError:
        return None
    return parsed if math.isfinite(parsed) else None


def json_list(value: str) -> list[str]:
    text = (value or "").strip()
    if not text:
        return []
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return []
    return [str(item) for item in parsed] if isinstance(parsed, list) else []


def artifact_identifier(url: str) -> str | None:
    """Return a catalog identity anchor for a supported first-party URL.

    Identity links are reviewed elsewhere; this function only gives a stable
    spelling to an arXiv paper, GitHub repository, or Hugging Face dataset so
    the candidate generator can compare like with like. Repository subpaths
    are deliberately rejected because a directory inside a monorepo is not the
    same identity claim as the repository itself.
    """
    parsed = urlsplit(url)
    host = (parsed.hostname or "").lower().removeprefix("www.")
    path = parsed.path.strip("/")
    if host == "arxiv.org":
        match = re.fullmatch(r"(?:abs|pdf)/(\d{4}\.\d{4,5})(?:v\d+)?(?:\.pdf)?", path)
        return f"arxiv:{match.group(1)}" if match else None
    if host == "github.com":
        parts = path.removesuffix(".git").split("/")
        return f"gh:{parts[0]}/{parts[1]}".lower() if len(parts) == 2 else None
    if host == "huggingface.co":
        parts = path.split("/")
        if len(parts) == 3 and parts[0] == "datasets":
            return f"hf:{parts[1]}/{parts[2]}".lower()
    return None


def value_kind(raw: str, parsed: float | None) -> str:
    if not (raw or "").strip():
        return "missing"
    return "number" if parsed is not None else "text"


# Sources whose records are named after the record's own paper, repository or
# dataset rather than after the importer (#1589). Claire Radar is a discovery
# feed: the benchmark it found is the arXiv paper or the GitHub repository, so
# that link names the record, as `arxiv:2610.07423` or `github:owner/repo`.
ARTIFACT_KEYED_SOURCES = frozenset({"claire_radar"})
_ARXIV_ID = re.compile(r"\d{4}\.\d{4,5}")
# Spelled out in the key, the way the source itself spells its own ids.
_ARTIFACT_KEY_PREFIXES = {"arxiv": "arxiv", "gh": "github", "hf": "huggingface"}


def record_key(source: str, key_prefix: str, row: dict[str, Any]) -> str:
    """The catalog key of one source row.

    Most sources keep their own id under the source's prefix. For a source in
    ARTIFACT_KEYED_SOURCES the key is the row's arXiv paper, GitHub repository
    or Hugging Face dataset: the id when it already is one, otherwise the first
    of the row's paper, repository and dataset links that is. A row with none
    of these stops the build, so a new import is reviewed rather than being
    published under the importer's name.
    """
    source_id = row["benchmark_id"].strip()
    if source not in ARTIFACT_KEYED_SOURCES:
        return f"{key_prefix}:{source_id}"
    if _ARXIV_ID.fullmatch(source_id):
        return f"arxiv:{source_id}"
    if source_id.lower().startswith(("github:", "huggingface:")):
        return source_id.lower()
    for column in ("paper_url", "repo_url", "dataset_url"):
        identifier = artifact_identifier(https_url((row.get(column) or "").strip()))
        if identifier:
            kind, _, value = identifier.partition(":")
            return f"{_ARTIFACT_KEY_PREFIXES[kind]}:{value}"
    raise CatalogError(
        f"{source}:{source_id}: no arXiv, GitHub or Hugging Face link to name the record by"
    )


def https_url(url: str) -> str:
    """The https:// form of a link whose host only redirects http:// to it."""
    if url[:7].lower() == "http://" and urlsplit(url).hostname in _HTTPS_HOSTS:
        return "https://" + url[7:]
    return url


def _source_record(
    row: dict[str, Any],
    slug: str,
    crawled_at: str,
    *,
    source: str,
    key_prefix: str,
    snapshot_id: str,
) -> dict[str, Any]:
    source_id = row["benchmark_id"].strip()
    description = (row.get("description") or "").strip()
    artifacts = []
    for kind, column in (
        ("paper", "paper_url"),
        ("repo", "repo_url"),
        ("dataset", "dataset_url"),
        ("website", "project_url"),
    ):
        url = https_url((row.get(column) or "").strip())
        if url:
            artifact = {"kind": kind, "url": url}
            identifier = artifact_identifier(url)
            if identifier:
                artifact["id"] = identifier
            if artifact not in artifacts:
                artifacts.append(artifact)
    provenance = {
        "source_url": https_url((row.get("detail_source_url") or "").strip()) or None,
        "crawled_at": crawled_at,
        "crawl_bundle": snapshot_id,
    }
    optional_provenance = {
        "origin_source": (row.get("origin_source") or "").strip(),
        "origin_record_id": (row.get("origin_record_id") or "").strip(),
        "display_eligible": (row.get("display_eligible") or "").strip(),
        "data_status": (row.get("data_status") or "").strip(),
        "confidence": (row.get("confidence") or "").strip(),
        "recognition_confidence": (row.get("recognition_confidence") or "").strip(),
        "relation": (row.get("relation") or "").strip(),
        "review_state": (row.get("review_state") or "").strip(),
        "reviewed_at": (row.get("reviewed_at") or "").strip(),
        "review_model": (row.get("review_model") or "").strip(),
        "admission_policy_version": (row.get("admission_policy_version") or "").strip(),
        "record_sha256": (row.get("record_sha256") or "").strip(),
    }
    provenance.update({key: value for key, value in optional_provenance.items() if value})
    source_metadata = row.get("source_metadata") or {}
    if not isinstance(source_metadata, dict):
        raise CatalogError(f"{snapshot_id}:{source_id}:source_metadata must be an object")
    source_url = provenance["source_url"]
    released = str(row.get("released") or "").strip() or None
    if released:
        try:
            if date.fromisoformat(released).isoformat() != released:
                raise ValueError
        except ValueError as error:
            raise CatalogError(
                f"{snapshot_id}:{source_id}: released {released!r} is not an ISO date"
            ) from error
    released_basis = str(row.get("released_basis") or "benchmark_release").strip()
    if released_basis not in {"benchmark_release", "first_public"}:
        raise CatalogError(
            f"{snapshot_id}:{source_id}: released_basis {released_basis!r} is not supported"
        )
    released_source_url = str(row.get("released_source_url") or "").strip() or source_url
    publication_dates = row.get("publication_dates") or []
    if not isinstance(publication_dates, list):
        raise CatalogError(f"{snapshot_id}:{source_id}: publication_dates must be an array")
    normalized_publication_dates: list[dict[str, str]] = []
    for index, item in enumerate(publication_dates):
        if not isinstance(item, dict):
            raise CatalogError(
                f"{snapshot_id}:{source_id}: publication_dates[{index}] must be an object"
            )
        date_value = str(item.get("date") or "").strip()
        basis = str(item.get("basis") or "").strip()
        evidence_url = str(item.get("source_url") or "").strip()
        if basis != "paper_first_version":
            raise CatalogError(
                f"{snapshot_id}:{source_id}: publication_dates[{index}].basis "
                f"{basis!r} is not supported"
            )
        if not date_value or not evidence_url:
            raise CatalogError(
                f"{snapshot_id}:{source_id}: publication_dates[{index}] needs date and source_url"
            )
        try:
            if date.fromisoformat(date_value).isoformat() != date_value:
                raise ValueError
        except ValueError as error:
            raise CatalogError(
                f"{snapshot_id}:{source_id}: publication_dates[{index}].date "
                f"{date_value!r} is not an ISO date"
            ) from error
        normalized_publication_dates.append(
            {"date": date_value, "basis": basis, "source_url": evidence_url}
        )
    # A LaTeX or slug name reads as broken data (#1476): the reader sees the
    # readable form, and the source's string stays an alias search can find.
    source_name = (row.get("name") or "").strip() or source_id
    name = display_name(source_name, description)
    aliases = json_list(row.get("aliases", ""))
    if name != source_name and source_name not in aliases:
        aliases = [source_name, *aliases]
    key = record_key(source, key_prefix, row)
    record: dict[str, Any] = {
        "key": key,
        "slug": slug,
        "schema_version": CATALOG_SCHEMA_VERSION,
        "source": source,
        "source_benchmark_id": source_id,
        "name": name,
        "aliases": aliases,
        "description": {"en": description} if description else {},
        # Optional source fields stay optional; unknown values remain unknown.
        # See the module docstring: these are answers, not gaps.
        "publisher": None,
        "artifacts": artifacts,
        "openness": {
            "status": "unknown",
            "code_license": None,
            "data_license": None,
            "evidence": [],
        },
        "sizes": [],
        "released": released,
        "released_reference": (
            {
                "source_key": key,
                "source_url": released_source_url,
                "basis": released_basis,
            }
            if released and released_source_url
            else None
        ),
        **(
            {"publication_dates": normalized_publication_dates}
            if normalized_publication_dates
            else {}
        ),
        "modality": (row.get("modality") or "").strip() or None,
        "categories": json_list(row.get("categories", "")),
        "provenance": provenance,
        **({"source_metadata": {source: source_metadata}} if source_metadata else {}),
    }
    # The key this record was published under before #1589, so the page at
    # that address can forward to the record instead of going missing.
    former_key = f"{key_prefix}:{source_id}"
    if former_key != key:
        record["former_keys"] = [former_key]
    return record


def _observation(
    row: dict[str, str],
    *,
    key: str,
    series_id: str,
    crawled_at: str,
    source: str,
) -> dict[str, Any]:
    raw_value = (row.get("benchmark_score") or "").strip()
    parsed = finite_float(raw_value)
    rank = (row.get("rank") or "").strip()
    # Identity is (benchmark, model_id): distinct dated checkpoints can share a
    # display name, so the name is vocabulary and the id is what a row is.
    model_id = (row.get("model_id") or "").strip() or None
    # A source that publishes one row per run (Aider, #1317) names the run in
    # run_id: the run is the observation, and model_id the model it ran, so a
    # model run twice is two observations but one model.
    run_id = (row.get("run_id") or "").strip() or None
    observation_identity = (
        run_id
        or model_id
        or "unidentified-"
        + hashlib.sha256(
            json.dumps(row, sort_keys=True, ensure_ascii=False).encode("utf-8")
        ).hexdigest()[:20]
    )
    self_reported = (row.get("self_reported") or "").strip().lower()
    return {
        "obs_id": f"{source}:{row['benchmark_id'].strip()}:{observation_identity}",
        "key": key,
        "series_id": series_id,
        "model_name": (row.get("model_name") or "").strip(),
        "model_id": model_id,
        "organization": canonical_organization(row.get("organization_name")),
        "raw_value": raw_value,
        "value": parsed,
        "value_kind": value_kind(raw_value, parsed),
        # The source flags self-reporting but never records a protocol, so the
        # only honest comparability class is "none". Null never joins to null.
        "reported_by": (
            "self_reported"
            if self_reported == "true"
            else "third_party"
            if self_reported == "false"
            else "unknown"
        ),
        # A source that ran every test itself names itself per row (#1317);
        # Artificial Analysis predates that column and is named here.
        "measured_by": (row.get("measured_by") or "").strip()
        or ("Artificial Analysis" if source == ARTIFICIAL_ANALYSIS_SOURCE else None),
        "comparable_group": None,
        # The conditions a source states for one row (Aider: edit format and
        # aider version). Sources that state none leave it null.
        "protocol": (row.get("protocol") or "").strip() or None,
        "rank_in_source_response": int(rank) if rank.isdigit() else None,
        "crawled_at": crawled_at,
        # This is the MODEL's own announcement date, not a measurement date: the
        # source records when a model shipped, never when this specific score
        # was run. It still orders and dates the field honestly (100% fill,
        # vs. release_date's 99.6%), which "no date at all" did not, so it is
        # kept and labelled for what it is rather than discarded because it
        # is not a full evaluation date. `date_precision` says which claim the
        # value supports.
        # A row that carries its own run date (score_date, #1317) is dated by
        # the day the score was measured, the stronger claim; every other row
        # keeps the model announcement date described above.
        "reported_date": (
            (row.get("score_date") or "").strip()
            or (row.get("announcement_date") or "").strip()
            or None
        ),
        "date_precision": (
            "measurement" if (row.get("score_date") or "").strip() else "model_announcement"
        ),
        "source_url": (row.get("source_url") or "").strip() or None,
    }


def first_score_record(
    observations: list[dict[str, Any]], *, allow_model_dates: bool = True
) -> dict[str, Any] | None:
    """Earliest dated numeric score, preserving the source's date precision."""
    precisions = {"day", "document_publication", "score_publication"}
    if allow_model_dates:
        # Neither is a score report: a model's release date, and the day a
        # third party ran the benchmark (Aider). Both still date the first
        # score record, each under its own label, but never fill the report
        # fields (review on #1366).
        precisions |= {"model_announcement", "measurement"}
    reports = []
    for row in observations:
        value = row.get("value")
        if (
            not isinstance(value, (int, float))
            or isinstance(value, bool)
            or not math.isfinite(value)
            or row.get("date_precision") not in precisions
        ):
            continue
        reported = row.get("reported_at") or row.get("reported_date")
        try:
            if (
                not isinstance(reported, str)
                or date.fromisoformat(reported).isoformat() != reported
            ):
                continue
        except ValueError:
            continue
        reports.append(
            {
                "reported_at": reported,
                "obs_id": row.get("obs_id"),
                "source_url": row.get("source_url"),
                "date_precision": row.get("date_precision"),
            }
        )
    return min(reports, key=lambda row: (row["reported_at"], row["obs_id"] or ""), default=None)


def _series(
    row: dict[str, Any],
    *,
    key: str,
    observations: list[dict[str, Any]],
    source: str,
) -> dict[str, Any]:
    declared_max = finite_float(row.get("max_score", ""))
    values = [obs["value"] for obs in observations if obs["value"] is not None]
    observed_max = max(values) if values else None
    contradicted = (
        declared_max is not None and observed_max is not None and observed_max > declared_max
    )
    return {
        "series_id": f"{source}:{row['benchmark_id'].strip()}:default",
        "key": key,
        # A source that states its metric (Benchmark Saturation: "Accuracy",
        # "F1") names it on the row; the aggregator APIs do not, so theirs stays
        # null. Direction is not guessed from the scale: every scored series is
        # source-ranked in descending numeric order, pinned by the snapshot
        # invariant tests.
        "metric": str(row.get("metric") or "").strip() or None,
        # Only a source that states its unit names it (Aider: percent); the
        # aggregator APIs do not, so theirs stays null rather than guessed.
        "unit": str(row.get("unit") or "").strip() or None,
        "direction": "higher_is_better",
        "direction_basis": "source_rank_descending",
        "bounds": {"min": None, "max": declared_max, "basis": "aggregator_declared"},
        "declared_max": declared_max,
        "observed_max": observed_max,
        "max_score_contradicted": contradicted,
        # No scale means no percentage bar. See the module docstring.
        "display_scale": None,
        "observation_count": len(observations),
        "first_score_report": first_score_record(observations, allow_model_dates=False),
        "first_score_record": first_score_record(observations),
        "score_summary": score_summary(
            observations,
            fractional_display=True,
            unit=str(row.get("unit") or "").strip() or None,
            declared_max=declared_max,
            max_score_contradicted=contradicted,
        ),
    }


def normalize_snapshot(snapshot: dict[str, Any]) -> dict[str, Any]:
    """Turn one validated crawl snapshot into catalog records.

    Registry-selected adapters translate source-private rows into the common
    contract consumed here. This function applies source-independent record and
    series rules, then returns validation counts a reviewer can check without
    rereading the CSVs.
    """
    snapshot_id = snapshot["id"]
    descriptor = snapshot_source(snapshot_id)
    if descriptor is None:
        raise CatalogError(f"snapshot {snapshot_id!r} has no source descriptor")
    source, key_prefix = descriptor

    adapter = snapshot.get("catalog_adapter") or "identity"
    adapter_options = snapshot.get("adapter_options") or {}
    try:
        benchmark_rows = [
            adapt_catalog_row(
                row,
                adapter=adapter,
                adapter_options=adapter_options,
                snapshot_id=snapshot_id,
            )
            for row in snapshot["benchmark_rows"]
        ]
    except CatalogSnapshotAdapterError as error:
        raise CatalogError(str(error)) from error
    score_rows = snapshot["score_rows"] or []
    score_series_policy = snapshot.get("score_series_policy")
    if score_series_policy not in SCORE_SERIES_POLICIES:
        raise CatalogError(
            f"snapshot {snapshot_id!r} has invalid score_series_policy {score_series_policy!r}"
        )
    crawled_at = snapshot["crawled_at"]

    keys = [record_key(source, key_prefix, row) for row in benchmark_rows]
    duplicates = sorted(key for key, count in Counter(keys).items() if count > 1)
    if duplicates:
        raise CatalogError(f"{snapshot_id}: rows share a record key: {', '.join(duplicates[:5])}")
    slugs = assign_slugs(keys)

    by_benchmark: dict[str, list[dict[str, str]]] = {}
    for row in score_rows:
        by_benchmark.setdefault(row["benchmark_id"].strip(), []).append(row)

    records: list[dict[str, Any]] = []
    series: list[dict[str, Any]] = []
    observations: list[dict[str, Any]] = []

    for row in benchmark_rows:
        source_id = row["benchmark_id"].strip()
        key = record_key(source, key_prefix, row)
        records.append(
            _source_record(
                row,
                slugs[key],
                # An adapter may carry a row's own collection time, for a row
                # kept from an earlier crawl; every other row was collected now.
                str(row.get("crawled_at") or crawled_at),
                source=source,
                key_prefix=key_prefix,
                snapshot_id=snapshot_id,
            )
        )
        series_id = f"{source}:{source_id}:default"
        rows = by_benchmark.get(source_id, [])
        observed = [
            _observation(
                score_row, key=key, series_id=series_id, crawled_at=crawled_at, source=source
            )
            for score_row in rows
        ]
        observations.extend(observed)
        if observed or score_series_policy == "preserve_empty":
            series.append(_series(row, key=key, observations=observed, source=source))

    records.sort(key=lambda item: item["key"])
    series.sort(key=lambda item: item["series_id"])

    def _order(item: dict[str, Any]) -> tuple[str, int, str]:
        rank = item["rank_in_source_response"]
        return (item["key"], rank if rank is not None else 1 << 30, item["model_id"] or "")

    observations.sort(key=_order)

    return {
        "source_records": records,
        "score_series": series,
        "score_observations": observations,
        "validation": _validation(
            records, series, observations, source=source, snapshot_id=snapshot_id
        ),
    }


def _validation(
    records: list[dict[str, Any]],
    series: list[dict[str, Any]],
    observations: list[dict[str, Any]],
    *,
    source: str,
    snapshot_id: str,
) -> dict[str, Any]:
    seen: dict[str, int] = {}
    for obs in observations:
        seen[obs["obs_id"]] = seen.get(obs["obs_id"], 0) + 1
    collisions = sorted(obs_id for obs_id, count in seen.items() if count > 1)

    kinds: dict[str, int] = {}
    reported: dict[str, int] = {}
    for obs in observations:
        kinds[obs["value_kind"]] = kinds.get(obs["value_kind"], 0) + 1
        reported[obs["reported_by"]] = reported.get(obs["reported_by"], 0) + 1

    contradicted = [item["key"] for item in series if item["max_score_contradicted"]]
    return {
        "schema_version": CATALOG_SCHEMA_VERSION,
        "source": source,
        "snapshot": snapshot_id,
        "source_record_count": len(records),
        "score_series_count": len(series),
        "score_observation_count": len(observations),
        "obs_id_unique": not collisions,
        "obs_id_collisions": collisions,
        "benchmarks_with_zero_observations": sorted(
            {item["key"] for item in records} - {item["key"] for item in observations}
        ),
        "max_score_contradicted_benchmarks": sorted(contradicted),
        "max_score_contradicted_row_count": sum(
            1
            for obs in observations
            for item in series
            if item["key"] == obs["key"]
            and item["max_score_contradicted"]
            and obs["value"] is not None
            and item["declared_max"] is not None
            and obs["value"] > item["declared_max"]
        ),
        "value_kind_distribution": dict(sorted(kinds.items())),
        "reported_by_distribution": dict(sorted(reported.items())),
        # The three invariants the rest of the system is allowed to rely on.
        "comparable_group_null_fraction": (
            sum(1 for obs in observations if obs["comparable_group"] is None) / len(observations)
            if observations
            else 1.0
        ),
        "display_scale_null_fraction": (
            sum(1 for item in series if item["display_scale"] is None) / len(series)
            if series
            else 1.0
        ),
        "empty_provenance_fraction": (
            sum(
                1
                for item in records
                if item["publisher"] is None and not item["artifacts"] and not item["sizes"]
            )
            / len(records)
            if records
            else 1.0
        ),
    }


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.write_text(
        "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows),
        encoding="utf-8",
    )


def write_catalog(
    normalized: dict[str, Any],
    output_dir: Path = DEFAULT_OUTPUT_DIR,
) -> dict[str, Path]:
    """Write the normalized catalog to disk, deterministically.

    Keys are sorted and no build timestamp is embedded, so rerunning against
    unchanged inputs produces byte-identical files and a rebuild shows an empty
    diff rather than a whole-file churn.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    # Filenames carry the source, so a second snapshot writes beside the first
    # rather than over it.
    source = normalized["validation"]["source"]
    paths = {
        "source_records": output_dir / f"{source}_source_records.jsonl",
        "score_series": output_dir / f"{source}_score_series.jsonl",
        "score_observations": output_dir / f"{source}_score_observations.jsonl",
        "validation": output_dir / f"{source}_normalization_validation.json",
    }
    _write_jsonl(paths["source_records"], normalized["source_records"])
    _write_jsonl(paths["score_series"], normalized["score_series"])
    _write_jsonl(paths["score_observations"], normalized["score_observations"])
    paths["validation"].write_text(
        json.dumps(normalized["validation"], ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return paths


def build_benchmark_index(
    records: list[dict[str, Any]],
    series_by_key: dict[str, dict[str, Any]] | None = None,
    observations: list[dict[str, Any]] | None = None,
    directions_by_key: dict[str, dict[str, Any]] | None = None,
    signals_by_key: dict[str, dict[str, Any]] | None = None,
    citations_by_key: dict[str, int] | None = None,
) -> list[dict[str, Any]]:
    """The small search payload: one entry per source record, never per merge.

    Merging two sources into one row is a claim that they describe the same
    benchmark, and that claim lives in `identity.yml` under human review. Doing
    it here would bake a wrong join into the artifact the reader searches, where
    it is invisible. One row per record keeps a bad grouping a display bug.
    """
    series_by_key = series_by_key or {}
    directions_by_key = directions_by_key or {}
    signals_by_key = signals_by_key or {}
    citations_by_key = citations_by_key or {}
    models_by_key: dict[str, dict[str, dict[str, Any]]] = {}
    for observation in observations or []:
        name = observation.get("model_name")
        if not name or not isinstance(observation.get("value"), (int, float)):
            continue
        models = models_by_key.setdefault(observation["key"], {})
        # One model name per source benchmark. Keep the most recent recorded
        # date and its precision; a model release is not an evaluation update.
        current = models.get(name)
        if current is None or (observation.get("reported_date") or "") > (current["date"] or ""):
            models[name] = {
                "name": name,
                "date": observation.get("reported_date"),
                "date_precision": observation.get("date_precision"),
            }
    index: list[dict[str, Any]] = []
    for record in records:
        openness = record.get("openness") or {}
        artifacts = record.get("artifacts") or []
        series = series_by_key.get(record["key"]) or {}
        dated_reports = [
            report
            for report in (
                series.get("first_score_report"),
                record.get("first_score_source_reference"),
            )
            if report and report.get("reported_at")
        ]
        first_report = min(dated_reports, key=lambda report: report["reported_at"], default=None)
        publisher = record.get("publisher")
        repository = record.get("repository") or {}
        index.append(
            {
                "slug": record["slug"],
                "key": record["key"],
                # Addresses the record was published under before (#1106), so
                # detail lookup finds it by them as its pages forward.
                **(
                    {"former_slugs": list(record["former_slugs"])}
                    if record.get("former_slugs")
                    else {}
                ),
                "name": record["name"],
                "aliases": list(record.get("aliases") or []),
                # Independent audits, where the source recorded any: the
                # compact form of the shard's evidence, so search results can
                # show that a benchmark's numbers have been questioned
                # without fetching its shard.
                "audits": list(record.get("audits") or []),
                # How many there are, which result rows show as a marker and
                # the compact search file carries in place of the findings
                # (#1547). A count of cited findings, never a rating.
                "audit_count": len(record.get("audits") or []),
                # Search text stays source-derived. The normalizers carry
                # descriptions by language; no generated prose or inferred
                # category is introduced in this compact index.
                "description": " ".join(
                    str(value).strip()
                    for value in (
                        record.get("description", {}).values()
                        if isinstance(record.get("description"), dict)
                        else [record.get("description")]
                    )
                    if str(value or "").strip()
                ),
                "categories": list(record.get("categories") or []),
                "languages": list(record.get("languages") or []),
                "source": record["source"],
                "publisher": publisher["name"] if publisher else None,
                # Read from the record's own introducing paper (#933); empty
                # when no cited document names them.
                "authors": list(record.get("authors") or []),
                # OpenAlex's linked institutions for the same paper, in
                # first-appearance order; separate from the cited publisher.
                "institutions": list(record.get("institutions") or []),
                "released": record.get("released"),
                "released_reference": record.get("released_reference"),
                # Collection is provenance, never benchmark introduction.
                # Keep actual publication evidence separate from model-date
                # proxies so every consumer can explain its fallback.
                "collected_at": (record.get("provenance") or {}).get("crawled_at"),
                "first_score_reported_at": (first_report or {}).get("reported_at"),
                "first_score_source_reference": first_report,
                "first_score_record": series.get("first_score_record"),
                "source_url": (record.get("provenance") or {}).get("source_url"),
                "openness": openness.get("status", "unknown"),
                "modality": record.get("modality"),
                "score_count": series.get("observation_count", 0),
                "scored_models": sorted(
                    models_by_key.get(record["key"], {}).values(),
                    key=lambda model: model["name"].lower(),
                ),
                # Zero observations keep a declared scale's summary so the
                # index agrees with the shard; a stub without that declared
                # evidence (direction) still reads as absent (#709).
                "score_summary": (
                    series.get("score_summary")
                    if series.get("observation_count", 0) or series.get("direction")
                    else None
                ),
                "score_direction": series.get("direction"),
                "unit": series.get("unit"),
                "declared_max": series.get("declared_max"),
                "declared_min": series.get("declared_min", (series.get("bounds") or {}).get("min")),
                "metric": series.get("metric"),
                "evidence_summary": record.get("evidence_summary"),
                "has_paper": any(item["kind"] == "paper" for item in artifacts),
                "has_repo": any(item["kind"] == "repo" for item in artifacts),
                "repo_kind": repository.get("kind"),
                "repo_resolution_status": repository.get("resolution_status"),
                "has_dataset": any(item["kind"] == "dataset" for item in artifacts),
                "has_size": bool(record.get("sizes")),
                # Subject, skill, modality, interaction and goal, one value each,
                # with the evidence they came from (benchmark_axes.py, #1815).
                "axes": record.get("axes"),
                "axes_basis": record.get("axes_basis"),
                "evaluation_profiles": record.get("evaluation_profiles", []),
                # A reviewed classification from benchmark-radar.com's Library,
                # kept apart from the source `categories` that search ranks on
                # and labelled with its basis and join (library_directions.py).
                "library_direction": directions_by_key.get(record["key"]),
                # Dated observations of the record's repository and paper from
                # benchmark-radar.com, labelled with their date and join
                # (library_signals.py); never a score or a ranking.
                "attention_signals": signals_by_key.get(record["key"]),
                # The citation count of the record's arXiv paper
                # (paper_citations.py, #540); who counted it and on what day
                # is stated once, as paper_citations_source. An observation of
                # the paper, never a score; None when unknown.
                "paper_citations": citations_by_key.get(record["key"]),
            }
        )
    index.sort(key=lambda item: (item["name"].lower(), item["key"]))
    return index


# Read by site/assets/catalog-search.js (the QueryService ranking port) and by
# the homepage's benchmark result rows, and nothing else (issue #1305).
BENCHMARK_SEARCH_FIELDS = (
    "slug",
    "key",
    "name",
    "aliases",
    "description",
    "categories",
    "publisher",
    "modality",
    "languages",
    "source",
    "released",
    "has_paper",
    "has_repo",
    "has_dataset",
    "score_count",
    # Independent audits behind the result row's marker (#1547).
    "audit_count",
    # Search order and evidence badges (#1545): computed once in Python.
    "impact",
    "impact_counts",
    "primary_direction",
)


def benchmark_search_payload(index: list[dict[str, Any]]) -> dict[str, Any]:
    """Every catalog record, reduced to the fields homepage search reads.

    A homepage query matched registry records by downloading the whole
    benchmark-index.json, 1.9 MB of gzip, most of it document registry and
    score summaries the result rows never show. This keeps every record, in
    the same order, as arrays under one field list, so the same ranking runs
    on the same inputs.
    """
    rows = with_search_order(index)
    return {
        "schema_version": CATALOG_SCHEMA_VERSION,
        "count": len(index),
        "fields": list(BENCHMARK_SEARCH_FIELDS),
        "records": [[row.get(field) for field in BENCHMARK_SEARCH_FIELDS] for row in rows],
    }


def with_search_order(index: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Catalog records with the two fields site search orders by (#1545).

    Home search reads benchmark-search.json and the Saturation, Library and
    Models views read benchmark-index.json; both carry ``impact`` and
    ``primary_direction`` so every site search orders as QueryService does.
    """
    impact = impact_scores(index)
    rows = []
    for record in index:
        fields = search_order_fields(record, impact.get(str(record.get("key"))))
        counts = impact_counts(record)
        rows.append(
            {
                **record,
                "impact": fields["impact"],
                **({"impact_counts": counts} if counts else {}),
                "primary_direction": fields["primary_direction"],
            }
        )
    return rows


def write_benchmark_index(
    index: list[dict[str, Any]],
    output: Path,
    *,
    documents: dict[str, Any] | None = None,
    library_taxonomy: dict[str, Any] | None = None,
    paper_citations_source: dict[str, Any] | None = None,
) -> Path:
    output.parent.mkdir(parents=True, exist_ok=True)
    output.with_name("benchmark-search.json").write_text(
        json.dumps(benchmark_search_payload(index), ensure_ascii=False, separators=(",", ":"))
        + "\n",
        encoding="utf-8",
    )
    output.write_text(
        json.dumps(
            {
                "schema_version": CATALOG_SCHEMA_VERSION,
                "count": len(index),
                "benchmarks": with_search_order(index),
                **({"document_registry": documents} if documents is not None else {}),
                **({"library_taxonomy": library_taxonomy} if library_taxonomy else {}),
                **(
                    {"paper_citations_source": paper_citations_source}
                    if paper_citations_source
                    else {}
                ),
            },
            ensure_ascii=False,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    return output
