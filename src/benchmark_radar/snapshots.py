from __future__ import annotations

import gzip
import hashlib
import json
import math
import re
from collections import Counter
from copy import deepcopy
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from . import kw_bench, rubric
from .affiliation_rank import (
    institution_counts,
    institution_ranking,
    paper_institutions,
)
from .app_pages import write_app_pages
from .attention import fetch_attention_feeds
from .benchmark_attention import merge_benchmark_attention
from .benchmark_scores import DEFAULT_SCORES_PATH, load_scores, score_progression
from .blog import write_blog
from .card_page import CARD_PAGE_PATH
from .corpus import (
    ArtifactAliases,
    artifact_alias_map,
    build_corpus,
    exact_artifact_key,
    organizations_for_item,
)
from .feed import write_feed
from .insights import build_insights
from .kw_bench_tracks import classification_layer, derive_tracks
from .model_cards import DEFAULT_REGISTRY_PATH, adoption_rank, load_registry
from .models import RadarItem, RadarRun
from .pipeline import match_phrase, match_proximity_rule, score_evidence_and_adoption
from .record_links import apply_author_corrections
from .record_pages import RECORDS_PATH, assign_slugs, write_record_pages
from .release_leaderboard import (
    SIGNAL_SOURCES,
    SIGNAL_VALUE_KINDS,
    build_latest_releases_leaderboard,
    canonical_metric_key,
    is_exact_attention_source_url,
)
from .release_signals import ReleaseSignals, load_release_signals
from .rubric import (
    SCORING_VERSION,
    hide_copies_of_present_originals,
    legacy_rubric_reference,
    rubric_reference,
    taxonomy_version,
    v2_rubric_reference,
    v3_rubric_reference,
    v4_rubric_reference,
    v5_rubric_reference,
    v6_rubric_reference,
)
from .science_domains import science_domains_for_record
from .search_index import source_record_key, write_search_index
from .site_about import write_about
from .site_bfe import write_bfe
from .site_faq import write_faq
from .site_fusion import write_fusion
from .site_not_found import write_not_found
from .site_pages import (
    DEFAULT_SHARD_DIR,
    SWE_GUIDE_PATH,
    benchmark_sitemap_entries,
    saturation_sitemap_entries,
)
from .site_publications import write_publications
from .site_seo import PUBLICATIONS_PATH, site_lastmod, talk_page_entries, write_sitemap
from .site_showcase import write_showcase
from .site_standalone import write_standalone_pages
from .site_start import write_start
from .site_talks import write_talks
from .sources import github_release_title
from .topic_radar import write_direction_feeds
from .zenodo_versions import annotate_deposits

SCHEMA_VERSION = 2
SUPPORTED_SCHEMA_VERSIONS = {1, SCHEMA_VERSION}
# Mirrors briefing.MAX_BULLETS. Defined here rather than imported because
# `briefing` imports this module, and a validator cannot depend on its caller.
MAX_BRIEFING_BULLETS = 10
# Mirrors translate_zh.MAX_BULLET_CHARS. Defined here to validate persisted
# briefings at the storage boundary so generation, translation, and storage
# each enforce the same ceiling.
MAX_BRIEFING_BULLET_CHARS = 2_100

# Mirrors the `required: true` sources in config.yml: the connectors that need
# no optional secret and whose failure `run_pipeline` already treats as fatal
# to the run. `coverage_gaps` below also flags optional sources (brave,
# openalex, ...), which fail on every run without their API key and would
# make a "degraded" signal fire constantly if used for that instead of this.
REQUIRED_SOURCES = {"arxiv", "huggingface", "github"}


class SnapshotError(ValueError):
    """Raised when persisted public data does not match the supported schema."""


def _iso_utc(value: datetime) -> str:
    return value.astimezone(UTC).isoformat()


def snapshot_for_run(run: RadarRun) -> dict[str, Any]:
    date = run.generated_at.astimezone(UTC).date().isoformat()
    briefing = (
        {
            "date": date,
            "bullets": list(run.daily_briefing),
            **run.daily_briefing_metadata,
        }
        if run.daily_briefing
        else None
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "date": date,
        "generated_at": _iso_utc(run.generated_at),
        "since": _iso_utc(run.since),
        # Omitted entirely when the day has no briefing, so an absent key means
        # "not generated yet" and a later pass knows to retry.
        **({"briefing": briefing} if briefing else {}),
        # Q&A always carries a `status` (generated/disabled/error) so a
        # skip or failure is distinguishable from "not attempted yet" instead
        # of collapsing into one absent key.
        **({"questions": run.daily_questions} if run.daily_questions else {}),
        "evidence_items": [item.to_dict() for item in run.items],
        "attention": {
            "observations": [observation.to_dict() for observation in run.attention],
        },
        "ingest_health": [
            health.to_dict() for health in [*run.health, *run.attention_ingest_health]
        ],
        "producer_health": [health.to_dict() for health in run.producer_health],
        "selection": run.selection,
        "discovery_state": run.discovery_state,
        # Present only when the collector ran, so the ranking can tell "no
        # signals observed" from "collection disabled" (issue #530).
        **({"benchmark_attention": run.benchmark_attention} if run.benchmark_attention else {}),
    }


def _compact_json_bytes(value: Any) -> bytes:
    return (
        json.dumps(
            value,
            indent=None,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        + "\n"
    ).encode("utf-8")


def _write_json_gz(path: Path, value: dict[str, Any], *, compresslevel: int = 6) -> None:
    """Write deterministic gzipped JSON (mtime=0) to keep Pages under its 1 GB cap."""
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = _compact_json_bytes(value)
    with path.open("wb") as raw_handle:
        with gzip.GzipFile(
            filename="",
            mode="wb",
            compresslevel=compresslevel,
            fileobj=raw_handle,
            mtime=0,
        ) as gz_handle:
            gz_handle.write(payload)


def _write_json(path: Path, value: dict[str, Any], *, indent: int | None = 2) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    separators = (",", ":") if indent is None else None
    path.write_text(
        json.dumps(
            value,
            indent=indent,
            ensure_ascii=False,
            sort_keys=True,
            separators=separators,
        )
        + "\n",
        encoding="utf-8",
    )


def _validate_time(value: Any, *, source: str, field: str) -> datetime:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(UTC)
    except ValueError as error:
        raise SnapshotError(f"{source}: invalid {field}") from error


def _validate_evidence_items(items: Any, *, source: str) -> None:
    if not isinstance(items, list):
        raise SnapshotError(f"{source}: evidence_items must be an array")
    item_fields = {
        "source",
        "source_id",
        "title",
        "url",
        "published_at",
        "event_kind",
        "categories",
        "metrics",
        "evidence_score",
        "relevance_score",
        "recency_score",
        "adoption_score",
        "total_score",
        "rationale",
    }
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            raise SnapshotError(f"{source}: evidence item {index} must be an object")
        if "raw" in item:
            raise SnapshotError(
                f"{source}: evidence item {index} must not expose raw source payloads"
            )
        if "contributing_sources" in item and (
            not isinstance(item["contributing_sources"], list)
            or any(
                not isinstance(name, str) or not name.strip()
                for name in item["contributing_sources"]
            )
        ):
            raise SnapshotError(
                f"{source}: evidence item {index} contributing_sources must be names"
            )
        if "metrics_by_source" in item:
            by_source = item["metrics_by_source"]
            if not isinstance(by_source, dict) or any(
                not isinstance(metrics, dict)
                or any(
                    isinstance(value, bool) or not isinstance(value, (int, float))
                    for value in metrics.values()
                )
                for metrics in by_source.values()
            ):
                raise SnapshotError(
                    f"{source}: evidence item {index} metrics_by_source must map "
                    "sources to numeric metrics"
                )
        if "recommended" in item and not isinstance(item["recommended"], bool):
            raise SnapshotError(f"{source}: evidence item {index} recommended must be a boolean")
        item_missing = sorted(item_fields - item.keys())
        if item_missing:
            raise SnapshotError(
                f"{source}: evidence item {index} missing fields: {', '.join(item_missing)}"
            )
        if not str(item["url"]).startswith(("https://", "http://")):
            raise SnapshotError(f"{source}: evidence item {index} URL must be HTTP(S)")
        _validate_time(
            item["published_at"],
            source=source,
            field=f"evidence item {index} published_at",
        )
        for field in ("updated_at", "discovered_at", "digest_activity_at"):
            if item.get(field):
                _validate_time(
                    item[field],
                    source=source,
                    field=f"evidence item {index} {field}",
                )
        if item.get("retrieved_at"):
            _validate_time(
                item["retrieved_at"],
                source=source,
                field=f"evidence item {index} retrieved_at",
            )
        if item.get("raw_payload_hash") and not re.fullmatch(
            r"sha256:[0-9a-f]{64}", str(item["raw_payload_hash"])
        ):
            raise SnapshotError(f"{source}: evidence item {index} raw_payload_hash must use sha256")


def _validate_health(values: Any, *, source: str, field: str) -> None:
    if not isinstance(values, list):
        raise SnapshotError(f"{source}: {field} must be an array")
    for index, health in enumerate(values):
        if (
            not isinstance(health, dict)
            or not {
                "source",
                "ok",
                "item_count",
            }
            <= health.keys()
        ):
            raise SnapshotError(f"{source}: {field} {index} is invalid")


def _validate_briefing(briefing: Any, *, source: str, date: str) -> None:
    if not isinstance(briefing, dict):
        raise SnapshotError(f"{source}: briefing must be an object")
    if briefing.get("date") != date:
        raise SnapshotError(
            f"{source}: briefing date {briefing.get('date')!r} "
            f"does not match snapshot date {date!r}"
        )
    bullets = briefing.get("bullets")
    if not isinstance(bullets, list) or not bullets:
        raise SnapshotError(f"{source}: briefing.bullets must be a non-empty array")
    if len(bullets) > MAX_BRIEFING_BULLETS:
        raise SnapshotError(
            f"{source}: briefing.bullets holds {len(bullets)} entries, "
            f"more than the {MAX_BRIEFING_BULLETS} a briefing may carry"
        )
    for bullet in bullets:
        if not isinstance(bullet, str) or not bullet.strip():
            raise SnapshotError(f"{source}: briefing.bullets entries must be non-empty strings")
        if len(bullet) > MAX_BRIEFING_BULLET_CHARS:
            raise SnapshotError(
                f"{source}: briefing.bullets entry holds {len(bullet)} characters, "
                f"more than the {MAX_BRIEFING_BULLET_CHARS} a briefing bullet may carry"
            )
    # Optional Chinese rendering (issue #231). Present only when the run asked
    # for it and the translation passed; when present it must mirror the
    # English, because the dashboard swaps the two arrays wholesale.
    bullets_zh = briefing.get("bullets_zh")
    if bullets_zh is not None:
        if not isinstance(bullets_zh, list) or len(bullets_zh) != len(bullets):
            raise SnapshotError(
                f"{source}: briefing.bullets_zh must be an array matching bullets in count"
            )
        for bullet in bullets_zh:
            if not isinstance(bullet, str) or not bullet.strip():
                raise SnapshotError(
                    f"{source}: briefing.bullets_zh entries must be non-empty strings"
                )
            if len(bullet) > MAX_BRIEFING_BULLET_CHARS:
                raise SnapshotError(
                    f"{source}: briefing.bullets_zh entry holds {len(bullet)} characters, "
                    f"more than the {MAX_BRIEFING_BULLET_CHARS} a briefing bullet may carry"
                )
    if briefing.get("caveat_zh") is not None and (
        not isinstance(briefing["caveat_zh"], str) or not briefing["caveat_zh"].strip()
    ):
        raise SnapshotError(f"{source}: briefing.caveat_zh must be a non-empty string")
    zh_translation = briefing.get("zh_translation")
    if zh_translation is not None:
        if (
            not isinstance(zh_translation, dict)
            or not str(zh_translation.get("model") or "").strip()
            or not str(zh_translation.get("response_id") or "").startswith("resp_")
        ):
            raise SnapshotError(f"{source}: OpenAI briefing zh_translation is invalid")
        usage = zh_translation.get("usage")
        if not isinstance(usage, dict) or any(
            not isinstance(usage.get(field), int) or usage[field] < 0
            for field in ("input_tokens", "output_tokens", "total_tokens")
        ):
            raise SnapshotError(f"{source}: OpenAI briefing zh_translation usage is invalid")
    if briefing.get("generator") != "openai-responses":
        return
    if not str(briefing.get("model") or "").strip():
        raise SnapshotError(f"{source}: OpenAI briefing must name its model")
    if not str(briefing.get("response_id") or "").startswith("resp_"):
        raise SnapshotError(f"{source}: OpenAI briefing must retain its response ID")
    usage = briefing.get("usage")
    if not isinstance(usage, dict) or any(
        not isinstance(usage.get(field), int) or usage[field] < 0
        for field in ("input_tokens", "output_tokens", "total_tokens")
    ):
        raise SnapshotError(f"{source}: OpenAI briefing usage is invalid")
    if usage["total_tokens"] <= 0:
        raise SnapshotError(f"{source}: OpenAI briefing must retain nonzero token usage")
    input_scope = briefing.get("input")
    if not isinstance(input_scope, dict) or not isinstance(input_scope.get("evidence_items"), int):
        raise SnapshotError(f"{source}: OpenAI briefing input scope is invalid")
    citations = briefing.get("citations")
    if not isinstance(citations, list):
        raise SnapshotError(f"{source}: OpenAI briefing citations must be an array")
    for citation in citations:
        if (
            not isinstance(citation, dict)
            or not str(citation.get("id") or "").startswith("E")
            or not str(citation.get("title") or "").strip()
            or not str(citation.get("url") or "").startswith(("https://", "http://"))
        ):
            raise SnapshotError(f"{source}: OpenAI briefing citation is invalid")


def _validate_questions(questions: Any, *, source: str, date: str) -> None:
    if not isinstance(questions, dict):
        raise SnapshotError(f"{source}: questions must be an object")
    if questions.get("status") != "generated":
        return
    if questions.get("date") != date:
        raise SnapshotError(
            f"{source}: questions date {questions.get('date')!r} "
            f"does not match snapshot date {date!r}"
        )
    groups = questions.get("groups")
    if not isinstance(groups, list):
        raise SnapshotError(f"{source}: generated questions must hold a groups array")
    # Optional Chinese rendering (issue #231): the zh answer fields are
    # accepted when present and never required, so snapshots written before the
    # feature stay valid.
    for group_index, group in enumerate(groups):
        if not isinstance(group, dict) or not isinstance(group.get("answers"), list):
            raise SnapshotError(
                f"{source}: questions group {group_index} is missing its answers array"
            )
        for answer_index, answer in enumerate(group["answers"]):
            if not isinstance(answer, dict):
                raise SnapshotError(
                    f"{source}: questions group {group_index} answer {answer_index} "
                    "must be an object"
                )
            for field in ("signal_zh", "plain_chinese", "takeaway_zh", "counter_view_zh"):
                value = answer.get(field)
                if value is not None and (not isinstance(value, str) or not value.strip()):
                    raise SnapshotError(
                        f"{source}: questions group {group_index} answer {answer_index} "
                        f"{field} must be a non-empty string when present"
                    )


def _validate_attention(attention: Any, *, source: str) -> None:
    if not isinstance(attention, dict) or not isinstance(attention.get("observations"), list):
        raise SnapshotError(f"{source}: attention.observations must be an array")
    required = {
        "observation_id",
        "producer",
        "source",
        "source_id",
        "title",
        "url",
        "published_at",
        "discovered_at",
        "observed_at",
        "event_kind",
        "categories",
        "metrics",
        "rationale",
        "quality_scored",
    }
    for index, observation in enumerate(attention["observations"]):
        if not isinstance(observation, dict):
            raise SnapshotError(f"{source}: attention observation {index} must be an object")
        missing = sorted(required - observation.keys())
        if missing:
            raise SnapshotError(
                f"{source}: attention observation {index} missing fields: {', '.join(missing)}"
            )
        if observation["quality_scored"] is not False:
            raise SnapshotError(
                f"{source}: attention observation {index} must set quality_scored false"
            )
        if not str(observation["url"]).startswith(("https://", "http://")):
            raise SnapshotError(f"{source}: attention observation {index} URL must be HTTP(S)")
        for field in ("published_at", "discovered_at", "observed_at"):
            _validate_time(
                observation[field],
                source=source,
                field=f"attention observation {index} {field}",
            )
        for supporting_index, supporting in enumerate(
            observation.get("supporting_observations") or []
        ):
            if (
                not isinstance(supporting, dict)
                or not {
                    "source",
                    "source_id",
                    "url",
                    "published_at",
                    "metrics",
                }
                <= supporting.keys()
            ):
                raise SnapshotError(
                    f"{source}: attention observation {index} supporting observation "
                    f"{supporting_index} is invalid"
                )
            if not str(supporting["url"]).startswith(("https://", "http://")):
                raise SnapshotError(
                    f"{source}: attention observation {index} supporting observation "
                    f"{supporting_index} URL must be HTTP(S)"
                )
            _validate_time(
                supporting["published_at"],
                source=source,
                field=(
                    f"attention observation {index} supporting observation "
                    f"{supporting_index} published_at"
                ),
            )


def _validate_benchmark_attention(benchmark_attention: Any, *, source: str) -> None:
    if not isinstance(benchmark_attention, dict):
        raise SnapshotError(f"{source}: benchmark_attention must be an object")
    if benchmark_attention.get("schema_version") != 1:
        raise SnapshotError(
            f"{source}: benchmark_attention schema_version must be 1, got "
            f"{benchmark_attention.get('schema_version')!r}"
        )
    _validate_time(
        benchmark_attention.get("observed_at"),
        source=source,
        field="benchmark_attention observed_at",
    )
    if not isinstance(benchmark_attention.get("observations"), list):
        raise SnapshotError(f"{source}: benchmark_attention.observations must be an array")
    _validate_health(
        benchmark_attention.get("health"),
        source=source,
        field="benchmark_attention.health",
    )

    allowed_block_fields = {"schema_version", "observed_at", "observations", "health"}
    extra_block_fields = sorted(benchmark_attention.keys() - allowed_block_fields)
    if extra_block_fields:
        raise SnapshotError(
            f"{source}: benchmark_attention has unexpected fields: {', '.join(extra_block_fields)}"
        )

    allowed_health_fields = {"source", "ok", "item_count", "error", "metric"}
    for index, health in enumerate(benchmark_attention["health"]):
        extra = sorted(health.keys() - allowed_health_fields)
        if extra:
            raise SnapshotError(
                f"{source}: benchmark_attention.health {index} has unexpected fields: "
                f"{', '.join(extra)}"
            )
        if health["source"] not in set(SIGNAL_SOURCES.values()):
            raise SnapshotError(f"{source}: benchmark_attention.health {index} source is invalid")
        if not isinstance(health["ok"], bool):
            raise SnapshotError(f"{source}: benchmark_attention.health {index} ok must be boolean")
        if (
            isinstance(health["item_count"], bool)
            or not isinstance(health["item_count"], int)
            or health["item_count"] < 0
        ):
            raise SnapshotError(
                f"{source}: benchmark_attention.health {index} item_count must be non-negative"
            )
        health_metric = health.get("metric")
        if health_metric is not None:
            signal = canonical_metric_key(health_metric)
            if signal is None or SIGNAL_SOURCES[signal] != health["source"]:
                raise SnapshotError(
                    f"{source}: benchmark_attention.health {index} metric/source mismatch"
                )

    required = {
        "canonical_artifact_id",
        "source",
        "metric",
        "value",
        "value_kind",
        "source_url",
        "status",
    }
    allowed_observation_fields = required | {"observed_at", "last_successful_date"}
    for index, observation in enumerate(benchmark_attention["observations"]):
        if not isinstance(observation, dict):
            raise SnapshotError(
                f"{source}: benchmark_attention observation {index} must be an object"
            )
        missing = sorted(required - observation.keys())
        if missing:
            raise SnapshotError(
                f"{source}: benchmark_attention observation {index} "
                f"missing fields: {', '.join(missing)}"
            )
        extra = sorted(observation.keys() - allowed_observation_fields)
        if extra:
            raise SnapshotError(
                f"{source}: benchmark_attention observation {index} "
                f"has unexpected fields: {', '.join(extra)}"
            )
        if not str(observation["canonical_artifact_id"]).strip():
            raise SnapshotError(
                f"{source}: benchmark_attention observation {index} "
                "canonical_artifact_id must be non-empty"
            )
        val = observation["value"]
        if val is not None and (
            isinstance(val, bool)
            or not isinstance(val, (int, float))
            or not math.isfinite(val)
            or val < 0
        ):
            raise SnapshotError(
                f"{source}: benchmark_attention observation {index} "
                "value must be a non-negative number or null"
            )
        signal = canonical_metric_key(observation["metric"])
        if signal is None:
            raise SnapshotError(
                f"{source}: benchmark_attention observation {index} metric is invalid"
            )
        if observation["source"] != SIGNAL_SOURCES[signal]:
            raise SnapshotError(
                f"{source}: benchmark_attention observation {index} metric/source mismatch"
            )
        if observation["value_kind"] != SIGNAL_VALUE_KINDS[signal]:
            raise SnapshotError(
                f"{source}: benchmark_attention observation {index} value_kind is invalid"
            )
        url = str(observation["source_url"] or "")
        if not is_exact_attention_source_url(signal, url):
            raise SnapshotError(
                f"{source}: benchmark_attention observation {index} source_url must be "
                "HTTP(S) and name the exact metric resource"
            )
        status = observation["status"]
        if status not in {"fresh", "stale", "unknown", "unavailable"}:
            raise SnapshotError(
                f"{source}: benchmark_attention observation {index} status is invalid: {status!r}"
            )
        if status in {"fresh", "stale"} and val is None:
            raise SnapshotError(
                f"{source}: benchmark_attention observation {index} {status} value must not be null"
            )
        if status in {"unknown", "unavailable"} and val is not None:
            raise SnapshotError(
                f"{source}: benchmark_attention observation {index} {status} value must be null"
            )
        for field in ("observed_at", "last_successful_date"):
            if observation.get(field):
                _validate_time(
                    observation[field],
                    source=source,
                    field=f"benchmark_attention observation {index} {field}",
                )


def validate_snapshot(snapshot: dict[str, Any], *, source: str = "snapshot") -> None:
    version = snapshot.get("schema_version")
    if version not in SUPPORTED_SCHEMA_VERSIONS:
        raise SnapshotError(f"{source}: unsupported schema_version {version!r}")
    if version == 1:
        required = {"schema_version", "date", "generated_at", "since", "items", "health"}
    else:
        required = {
            "schema_version",
            "date",
            "generated_at",
            "since",
            "evidence_items",
            "attention",
            "ingest_health",
            "producer_health",
            "discovery_state",
        }
    missing = sorted(required - snapshot.keys())
    if missing:
        raise SnapshotError(f"{source}: missing fields: {', '.join(missing)}")
    generated = _validate_time(snapshot["generated_at"], source=source, field="generated_at")
    since = _validate_time(snapshot["since"], source=source, field="since")
    expected_date = generated.date().isoformat()
    if snapshot["date"] != expected_date:
        raise SnapshotError(
            f"{source}: date {snapshot['date']!r} does not match generated_at UTC date"
        )
    if since > generated:
        raise SnapshotError(f"{source}: since must not be after generated_at")
    if version == 1:
        _validate_evidence_items(snapshot["items"], source=source)
        _validate_health(snapshot["health"], source=source, field="health")
        return
    _validate_evidence_items(snapshot["evidence_items"], source=source)
    _validate_attention(snapshot["attention"], source=source)
    _validate_health(snapshot["ingest_health"], source=source, field="ingest_health")
    _validate_health(snapshot["producer_health"], source=source, field="producer_health")
    if not isinstance(snapshot["discovery_state"], dict):
        raise SnapshotError(f"{source}: discovery_state must be an object")
    # Optional: snapshots written before per-stage counts were tracked stay valid.
    if "selection" in snapshot and not isinstance(snapshot["selection"], dict):
        raise SnapshotError(f"{source}: selection must be an object")
    # Optional: snapshots written before the briefing was persisted stay valid.
    # An extra key passing the required-field check is not enough, because a
    # briefing carrying the wrong date would be reused as if it described this
    # day. A mismatch is a bug in whatever wrote the file, not a day to
    # silently regenerate, so it fails loudly here.
    if "briefing" in snapshot:
        _validate_briefing(snapshot["briefing"], source=source, date=snapshot["date"])
    # Optional: snapshots written before the daily Q&A was persisted stay valid.
    if "questions" in snapshot:
        _validate_questions(snapshot["questions"], source=source, date=snapshot["date"])
    if "benchmark_attention" in snapshot:
        _validate_benchmark_attention(snapshot["benchmark_attention"], source=source)


def normalize_snapshot(snapshot: dict[str, Any], *, source: str = "snapshot") -> dict[str, Any]:
    validate_snapshot(snapshot, source=source)
    if snapshot["schema_version"] == SCHEMA_VERSION:
        return deepcopy(snapshot)
    evidence_items = []
    discovery_state: dict[str, Any] = {}
    for item in snapshot["items"]:
        normalized_item = {
            **item,
            "updated_at": item.get("updated_at"),
            "discovered_at": item.get("discovered_at") or snapshot["generated_at"],
        }
        evidence_items.append(normalized_item)
        if item["source"] == "arXiv":
            discovery_state.setdefault("arxiv", {})[item["source_id"]] = {
                "discovered_at": normalized_item["discovered_at"],
                "last_activity_at": item.get("updated_at") or item["published_at"],
            }
    normalized = {
        "schema_version": SCHEMA_VERSION,
        "date": snapshot["date"],
        "generated_at": snapshot["generated_at"],
        "since": snapshot["since"],
        "evidence_items": evidence_items,
        "attention": {"observations": []},
        "ingest_health": [
            {**health, "kind": health.get("kind") or "evidence"} for health in snapshot["health"]
        ],
        "producer_health": [],
        "discovery_state": discovery_state,
    }
    validate_snapshot(normalized, source=source)
    return normalized


def _evidence_rank(record):
    activity = _validate_time(
        record.get("updated_at") or record["published_at"],
        source="merged evidence",
        field="artifact activity",
    )
    return (
        activity,
        record["source"] in rubric.EVIDENCE_PRIMARY_SOURCES,
        record.get("event_kind") == "released",
        float(record.get("evidence_score") or 0),
        float(record.get("total_score") or 0),
    )


def _metrics_by_source(record: dict[str, Any]) -> dict[str, dict[str, float]]:
    """This record's metrics, split by the source that reported each value.

    A merged record already carries its per-source map; a plain record's
    metrics all belong to its own source. The maps are copied, so merging
    never mutates a record another snapshot still holds.
    """
    stored = record.get("metrics_by_source")
    if isinstance(stored, dict) and stored:
        return {str(source): dict(metrics or {}) for source, metrics in sorted(stored.items())}
    return {record["source"]: dict(record.get("metrics") or {})}


def _combined_metrics(by_source: dict[str, dict[str, float]]) -> dict[str, float]:
    """One value per metric, combined from the contributing sources (#841).

    Within a source the newer record already replaced that source's map, so
    the only merge left is across sources, where the combined value is the
    highest any source reported — the rule the old cross-source branch used.
    Max is commutative, so the result no longer depends on arrival order.
    """
    combined: dict[str, float] = {}
    for source in sorted(by_source):
        for metric in sorted(by_source[source]):
            value = by_source[source][metric]
            if metric not in combined or value > combined[metric]:
                combined[metric] = value
    return combined


def _absorbed_source_ids(previous: dict[str, Any], item: dict[str, Any]) -> list[str]:
    """Source ids of the same source that ``item`` stands for after a merge.

    Both rows' earlier absorptions carry over, and ``previous`` joins them when
    it is another record of the same source. The id ``item`` itself carries is
    never listed: its own page exists.
    """
    ids = set(item.get("absorbed_source_ids") or [])
    if previous.get("source") == item.get("source"):
        ids |= set(previous.get("absorbed_source_ids") or [])
        if previous.get("source_id"):
            ids.add(str(previous["source_id"]))
    ids.discard(str(item.get("source_id") or ""))
    return sorted(ids)


def merge_snapshots(existing: dict[str, Any], incoming: dict[str, Any]) -> dict[str, Any]:
    """Union two passes over the same UTC day into one snapshot.

    Issue #104: the radar runs twice a day and both passes write the same
    `data/snapshots/<date>.json`. Last-write-wins silently discarded whatever
    the earlier pass had already committed. On 2026-08-02 the two passes
    returned 62 and 68 items with only 41 shared, so the published day lost 21
    real records.

    The cause is fetch truncation, not a narrow lookback. GitHub saturates
    `max_items_per_source` on every pass and `sources.py` keeps the newest
    `[:limit]`, so older-but-still-in-window records fall off the back of one
    pass and not the other. Widening the window would not recover them; only
    unioning the passes on write does.

    Item identity uses every exact identifier transitively, the same rule daily
    dedup and the cumulative corpus already use. On a collision the incoming
    (newer) record wins within a source. Cross-source copies compare artifact
    activity and prefer primary release evidence when that activity is tied.
    Supplementary evidence is merged before affected scores are recomputed.
    Metrics are stored per contributing source and combined when the record is
    displayed or scored (#841), so a newer revision from one source cannot
    overwrite another source's measurement.
    """
    # A delayed retry can arrive after a newer pass. All "incoming wins"
    # decisions below must mean chronologically newer, not merely whichever
    # value happened to be passed as the second argument.
    existing_generated = _validate_time(
        existing["generated_at"], source="existing snapshot", field="generated_at"
    )
    incoming_generated = _validate_time(
        incoming["generated_at"], source="incoming snapshot", field="generated_at"
    )
    if incoming_generated < existing_generated:
        existing, incoming = incoming, existing

    all_items = [*existing["evidence_items"], *incoming["evidence_items"]]
    aliases = artifact_alias_map(all_items)
    merged_items: dict[str, Any] = {}
    for item in all_items:
        key = aliases[exact_artifact_key(item)]
        previous = merged_items.get(key)
        if previous is not None and (previous.get("source_tags") or item.get("source_tags")):
            item = {
                **item,
                "source_tags": sorted(
                    set(previous.get("source_tags") or []) | set(item.get("source_tags") or [])
                ),
            }
        if previous is not None and (
            previous["source"] != item["source"]
            or previous.get("contributing_sources")
            or item.get("contributing_sources")
        ):
            item = {
                **item,
                "contributing_sources": sorted(
                    {
                        previous["source"],
                        item["source"],
                        *(previous.get("contributing_sources") or []),
                        *(item.get("contributing_sources") or []),
                    }
                ),
            }
        if previous is not None:
            # A same-source row folded into another, such as an earlier
            # version of one Zenodo deposit seen in the same day (#1367),
            # leaves no row of its own, so its record page would vanish. Keep
            # its source id so the page builder can leave its address in place.
            absorbed = _absorbed_source_ids(previous, item)
            if absorbed or item.get("absorbed_source_ids"):
                item = {**item, "absorbed_source_ids": absorbed}
                if not absorbed:
                    item.pop("absorbed_source_ids")
        if previous is not None and (
            previous["source"] != item["source"] or len(item.get("contributing_sources") or []) > 1
        ):
            # Collection retries do not make the paper itself newer. At equal
            # artifact activity, primary evidence and the release envelope win
            # before scores influenced by mutable engagement measurements.

            cross_source = previous["source"] != item["source"]
            selected, other = (
                (previous, item)
                if cross_source and _evidence_rank(previous) > _evidence_rank(item)
                else (item, previous)
            )
            # Metrics are stored per contributing source and combined when the
            # record is displayed or scored (#841). A flat dict cannot tell
            # which source supplied a value, so a newer same-source revision
            # overwrote another source's measurement: a digest's citations of
            # 5000 was lost to a later arXiv revision reporting 12. Within a
            # source the newer record replaces that source's map; across
            # sources the combined value is the highest reported. This removes
            # the cross_source special case the old loop below used.
            by_source = _metrics_by_source(previous)
            incoming_by_source = _metrics_by_source(item)
            if not previous.get("metrics_by_source") and previous.get("contributing_sources"):
                # Legacy merged record, written before in-pass attribution
                # existed: its flat metrics mix its contributors, so
                # replacing the envelope source's map would drop the other
                # contributors' measurements. Union with the incoming
                # revision instead; the next pass that sees the other source
                # again re-attributes properly.
                for source, metrics in incoming_by_source.items():
                    combined_source = dict(by_source.get(source) or {})
                    for metric, value in metrics.items():
                        if metric not in combined_source or value > combined_source[metric]:
                            combined_source[metric] = value
                    by_source[source] = combined_source
            else:
                # Within a source the newer record replaces that source's
                # map; across sources the maps union. An incoming merged
                # record carries its own map, so update with it rather than
                # attributing its flat combined metrics to its envelope.
                by_source.update(incoming_by_source)
            by_source = dict(sorted(by_source.items()))
            merged = {
                **selected,
                "source_tags": item.get("source_tags") or [],
                "contributing_sources": item["contributing_sources"],
                "metrics": _combined_metrics(by_source),
                "metrics_by_source": by_source,
            }
            for field in ("authors", "organizations", "artifact_urls"):
                merged[field] = sorted(set(selected.get(field) or []) | set(other.get(field) or []))
            if selected.get("version_of") or other.get("version_of"):
                # Each entry stays keyed by the record it describes (#1367).
                merged["version_of"] = dict(
                    sorted(
                        {
                            **(other.get("version_of") or {}),
                            **(selected.get("version_of") or {}),
                        }.items()
                    )
                )
            if other["url"] != selected["url"] and other["url"] not in merged["artifact_urls"]:
                merged["artifact_urls"].append(other["url"])
            merged["rationale"] = list(selected.get("rationale") or [])
            for source in merged["contributing_sources"]:
                note = f"Also found via {source}"
                if source != selected["source"] and note not in merged["rationale"]:
                    merged["rationale"].append(note)
            # Only the current rubric can be replayed here. Historical score
            # versions retain their scores; their measured evidence still unions.
            if selected.get("score_version") == rubric.SCORING_VERSION:
                scored = RadarItem(
                    source=selected["source"],
                    source_id=selected["source_id"],
                    title=selected["title"],
                    url=selected["url"],
                    published_at=_validate_time(
                        selected["published_at"], source="merged evidence", field="published_at"
                    ),
                    authors=merged["authors"],
                    artifact_urls=merged["artifact_urls"],
                    metrics=merged["metrics"],
                    relevance_score=float(selected.get("relevance_score") or 0),
                    recency_score=float(selected.get("recency_score") or 0),
                )
                score_evidence_and_adoption(scored)
                for field in ("evidence_score", "adoption_score", "total_score"):
                    merged[field] = getattr(scored, field)
            item = merged
        elif previous is not None:
            # Two rows of one source joined by a shared identifier, such as
            # two versions of one Zenodo deposit carrying its concept DOI
            # (#1367). The newer row wins, but versions the earlier row held
            # are collected evidence: their DOIs and version_of entries are
            # kept, whether the earlier row was another record or this one
            # holding versions an earlier merge folded into it.
            own = {str(item.get("url") or ""), *(item.get("artifact_urls") or [])}
            carried = dict(previous.get("version_of") or {})
            if previous.get("source_id") != item.get("source_id"):
                kept = [previous.get("url"), *(previous.get("artifact_urls") or [])]
            else:
                kept = list(carried)
            links = [*(item.get("artifact_urls") or [])]
            for url in kept:
                if url and url not in own and url not in links:
                    links.append(url)
            version_of = {**carried, **(item.get("version_of") or {})}
            if links != list(item.get("artifact_urls") or []) or version_of:
                item = {**item, "artifact_urls": links}
                if version_of:
                    item["version_of"] = dict(sorted(version_of.items()))
        merged_items[key] = item
    evidence_items = list(merged_items.values())

    # Attention collection normally carries the previous pass forward, but a
    # successful feed can still return a narrower moving window. Persist the
    # explicit union so the canonical day matches the report and remains the
    # complete baseline for tomorrow's briefing. The newer observation wins
    # on collision because its engagement metrics are fresher.
    merged_attention: dict[str, Any] = {}
    for observation in (existing.get("attention") or {}).get("observations") or []:
        merged_attention[observation["observation_id"]] = observation
    for observation in (incoming.get("attention") or {}).get("observations") or []:
        merged_attention[observation["observation_id"]] = observation

    # The funnel counters (fetched, deduplicated, scored, eligible,
    # suppressed_*) each measure rows moving through one pass. They cannot be
    # reconstructed from the union, and summing them would double-count the
    # artifacts both passes saw, so they stay as the newer pass's numbers.
    #
    # That makes them a different scope from the file's contents, and the two
    # must not be read as one funnel. A pass that fetches nothing (an outage,
    # or a quiet day) merged onto a populated file would otherwise report
    # `fetched: 0` beside `published: 62`, which is not a small inaccuracy but
    # an impossible funnel a dashboard would render as fact. So `published`
    # moves out to `published_total`, which is about the file, and the
    # per-pass block keeps its own internally consistent `published`.
    selection = dict(incoming.get("selection") or {})
    existing_selection = existing.get("selection") or {}
    if selection or existing_selection:
        # A day has one active recommendation policy. If its threshold changes
        # between scheduled passes, recompute the union so first-pass-only
        # records cannot keep a badge produced by an obsolete threshold while
        # the dashboard explains the badge using the newer one.
        recommendation_score = selection.get("recommendation_score")
        if recommendation_score is not None:
            evidence_items = [
                {
                    **item,
                    "recommended": float(item.get("total_score") or 0)
                    >= float(recommendation_score),
                }
                for item in evidence_items
            ]
        # The one number that describes the file rather than a pass. Every
        # other counter here belongs to the pass named last in `merged_from`.
        selection["published_total"] = len(evidence_items)
        selection["merged_from"] = sorted(
            {
                *(existing_selection.get("merged_from") or [existing["generated_at"]]),
                incoming["generated_at"],
            }
        )

    # One UTC day holds exactly one briefing. The incoming pass produced its
    # briefing from the union this merge is producing, so it is the version
    # that describes the merged day. Fall back to the existing briefing only
    # when the incoming pass has none, so a day never loses one it already had.
    briefing = incoming.get("briefing") or existing.get("briefing")
    # Like the Q&A below, a fallback never replaces a real GPT briefing: a
    # same-day rerun that hit a rate limit must not discard the earlier pass's
    # synthesis and its model/usage metadata.
    existing_briefing = existing.get("briefing") or {}
    if (briefing or {}).get("generator") == "deterministic-fallback" and existing_briefing.get(
        "generator"
    ) not in (None, "deterministic-fallback"):
        briefing = existing_briefing
    # The Q&A mostly follows the same rule: the incoming pass answered from the
    # union, so it wins. The exception is a day that already has real answers
    # (status "generated") and the incoming pass only disabled/errored, e.g. a
    # transient failure on the second scheduled run: keep the existing answers
    # rather than overwriting them with a status object.
    incoming_questions = incoming.get("questions")
    existing_questions = existing.get("questions")
    if incoming_questions and incoming_questions.get("status") == "generated":
        day_questions = incoming_questions
    elif existing_questions and existing_questions.get("status") == "generated":
        day_questions = existing_questions
    else:
        day_questions = incoming_questions or existing_questions

    # Ranking signals follow the same union rule: a second pass that ran out
    # of request budget must not erase the counters the first pass observed.
    merged_benchmark_attention = merge_benchmark_attention(
        existing.get("benchmark_attention"), incoming.get("benchmark_attention")
    )

    merged = {
        **incoming,
        "evidence_items": evidence_items,
        "attention": {"observations": list(merged_attention.values())},
        # The union covers everything either pass looked at, so the earlier
        # `since` is the honest lower bound on the window it describes.
        "since": min(existing["since"], incoming["since"]),
    }
    if briefing:
        merged["briefing"] = briefing
    else:
        merged.pop("briefing", None)
    if merged_benchmark_attention:
        merged["benchmark_attention"] = merged_benchmark_attention
    else:
        merged.pop("benchmark_attention", None)
    if day_questions:
        merged["questions"] = day_questions
    else:
        merged.pop("questions", None)
    if selection or existing_selection:
        merged["selection"] = selection
    # The share block (issue #671) is written after the snapshot by
    # `benchmark-radar share`, so a pass never carries one. Keep the earlier
    # pass's block: its resolved creators are reused when the share step runs
    # again, and cards already posted that day stay as posted.
    if "share" not in incoming and existing.get("share"):
        merged["share"] = existing["share"]
    # `discovery_state` is cumulative by construction: the later pass loads
    # the earlier snapshot and carries the ledger forward.
    # `ingest_health` and `producer_health` are per-pass and are taken from the
    # incoming pass unmerged, because concatenating them would emit duplicate
    # `source` rows and corrupt the coverage_signature derived from them.
    return merged


def write_snapshot(run: RadarRun, snapshot_dir: Path) -> Path:
    snapshot = snapshot_for_run(run)
    path = snapshot_dir / f"{snapshot['date']}.json"
    if path.exists():
        # Issue #104: a second pass on the same UTC day must add to the day's
        # record, not replace it. A file we cannot read is not an empty day, so
        # fail rather than overwrite evidence that may still be recoverable.
        try:
            existing = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise SnapshotError(f"{path}: cannot read existing snapshot to merge: {error}") from (
                error
            )
        snapshot = merge_snapshots(normalize_snapshot(existing, source=str(path)), snapshot)
    validate_snapshot(snapshot)
    _write_json(path, snapshot)
    return path


def infer_zenodo_date_basis(item: dict[str, Any]) -> None:
    """Label a committed Zenodo sighting dated by its deposition's created time (#1166).

    Records fetched since #1151 carry ``published_basis``; older committed
    sightings do not, and their snapshots are not rewritten. Their date says
    which it was: a ``publication_date`` is a bare date and parses to exactly
    midnight, while the ``created`` fallback is a full timestamp. A Zenodo
    sighting with no basis and a time of day was therefore dated by
    ``created``. The depositor's value was not stored, so none is claimed;
    ``published_basis_inferred`` tells the renderers to say so.
    """
    if item.get("source") != "Zenodo" or item.get("published_basis"):
        return
    try:
        published = datetime.fromisoformat(str(item.get("published_at") or ""))
    except ValueError:
        return
    if (published.hour, published.minute, published.second, published.microsecond) == (0, 0, 0, 0):
        return
    item["published_basis"] = "created"
    item["published_basis_inferred"] = True


def load_snapshots(snapshot_dir: Path) -> list[dict[str, Any]]:
    snapshots: list[dict[str, Any]] = []
    for path in sorted(snapshot_dir.glob("*.json")):
        try:
            snapshot = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as error:
            raise SnapshotError(f"{path}: invalid JSON: {error}") from error
        snapshot = normalize_snapshot(snapshot, source=str(path))
        # Derived for this build only; the committed file is never rewritten.
        for item in snapshot.get("evidence_items") or []:
            infer_zenodo_date_basis(item)
        snapshots.append(snapshot)
    snapshots.sort(key=lambda value: (value["date"], value["generated_at"]))
    return snapshots


TREND_BASELINE_DAYS = 7


def _collection_context(day: dict[str, Any]) -> tuple[Any, tuple[str, ...], Any]:
    return (
        (day.get("selection") or {}).get("report_limit"),
        tuple(day.get("coverage_signature") or []),
        # The taxonomy that produced this day's categories (issue #72). Two days
        # classified under different rules are not comparable on a category
        # count, for the same reason two days collected under different report
        # limits are not: the number moved because the measurement changed.
        # PR #67 is the worked example -- it took cumulative `agentic` from 3 to
        # 78 without a single new benchmark, and a trend line spanning that
        # change would report a rules fix as a domain explosion.
        #
        # A day predating this field returns None, which compares equal to
        # other pre-field days and unequal to stamped ones. That is the honest
        # answer: unstamped days were classified by rules nobody recorded, so
        # they can be compared with each other but not asserted comparable to
        # a day whose rules are known.
        (day.get("selection") or {}).get("taxonomy_version"),
    )


def _attach_category_trends(days: list[dict[str, Any]]) -> None:
    """Add per-category deltas, baselines and cumulative totals to each day.

    "How many benchmarks landed today" is only half the question; the other
    half is which domain moved and by how much. Every figure here is a count of
    surfaced records, never a quality judgement.

    Only snapshots collected under the same report limit are compared. Raising
    the cap lifts every count at once, and presenting that as domain momentum
    would report a change in collection policy as a change in the field.

    Cumulative figures count distinct artifacts, not sightings. The scan window
    overlaps by design and some sources suppress repeats, so summing daily
    counts would re-count the same repository every day it stayed in range and
    grow steadily while nothing new was found.

    Identity joins every exact identifier a record carries, not just one
    preferred key or `source:source_id`. A DOI-plus-arXiv observation and a
    later arXiv-only observation are two sightings of the same artifact.

    Deltas, baselines and momentum are built from `category_counts_released`,
    not the raw `category_counts`: a version bump reannounced as "updated" is
    not new activity in the field, so it must not move the 30-day change the
    way a first "released" sighting does (issue #50).
    """
    seen: dict[str, set[str]] = {}
    seen_any: set[str] = set()
    # Identity as of each day: the same map artifact_alias_map would build
    # over every record seen so far, grown a day at a time so each record is
    # parsed once rather than once per later day (#1660).
    identity_so_far = ArtifactAliases()
    for index, day in enumerate(days):
        counts = day["category_counts_released"]
        identity_so_far.add(day["evidence_items"])
        aliases = identity_so_far.aliases()
        # A later observation can bridge identifiers previously thought to be
        # separate. Reconcile cumulative sets from this day forward without
        # leaking that later knowledge into already-published historical days.
        seen_any = {aliases.get(identity, identity) for identity in seen_any}
        seen = {
            category: {aliases.get(identity, identity) for identity in identities}
            for category, identities in seen.items()
        }
        for record in day["evidence_items"]:
            identity = aliases[exact_artifact_key(record)]
            seen_any.add(identity)
            for category in record["categories"]:
                seen.setdefault(category, set()).add(identity)
        cumulative = Counter({category: len(ids) for category, ids in seen.items()})
        context = _collection_context(day)
        comparable = [
            entry
            for entry in days[max(0, index - TREND_BASELINE_DAYS) : index]
            if _collection_context(entry) == context
        ]
        prior_day = days[index - 1] if index else None
        if prior_day is not None and _collection_context(prior_day) != context:
            prior_day = None
        previous = prior_day["category_counts_released"] if prior_day else {}
        trends = {}
        for category in sorted({*counts, *previous, *day["category_counts"]}):
            count = counts.get(category, 0)
            history = [entry["category_counts_released"].get(category, 0) for entry in comparable]
            baseline = round(sum(history) / len(history), 2) if history else None
            prior = previous.get(category, 0) if prior_day else None
            trends[category] = {
                "count": count,
                # The all-events figure this released-only count was drawn
                # from, so the UI can show how many re-announced updates were
                # set aside rather than silently dropping them.
                "total_count": day["category_counts"].get(category, 0),
                "previous": prior,
                "delta": None if prior is None else count - prior,
                "baseline": baseline,
                # Momentum compares today with its own recent average, so a
                # category is judged against its normal volume, not the corpus.
                "momentum": (
                    round((count - baseline) / baseline, 2) if baseline not in (None, 0) else None
                ),
                # Distinct artifacts seen in this category up to and including
                # today, so a repository lingering in the window counts once.
                "cumulative": cumulative[category],
                "comparable": prior_day is not None,
            }
        day["category_trends"] = trends
        day["cumulative_category_counts"] = dict(sorted(cumulative.items()))
        day["cumulative_evidence_count"] = len(seen_any)


def _same_file(left: Path, right: Path) -> bool:
    """Whether two paths name one file, comparing resolved forms.

    `Path.samefile` needs both to exist, and the whole point of this check is that
    one of them may not, so it compares resolved paths instead. `strict=False`
    keeps a nonexistent path comparable rather than raising.
    """
    return left.resolve(strict=False) == right.resolve(strict=False)


def _curated_layers(
    registry_path: Path | None,
    scores_path: Path | None,
) -> dict[str, Any]:
    """Build the three curated layers that share one registry read.

    A missing file is not an error: the daily radar's own collection is
    independent of these curated datasets, and a checkout without them should
    still publish a working dashboard. An *invalid* file is a different matter
    and is allowed to fail the build, because a silently-dropped layer would
    leave the previous version on the page with no indication it went stale.

    The registry is read once and passed to both consumers. Reading it twice
    would let the score layer's cross-check pass against a different revision of
    the file than the ranking was built from, which is exactly the disagreement
    the cross-check exists to prevent.
    """
    registry_file = registry_path or DEFAULT_REGISTRY_PATH
    registry = load_registry(registry_file) if registry_file.exists() else None
    leaderboard = adoption_rank(registry) if registry else None

    # The two curated files are a matched pair: every score cites a `source_id`
    # that must be a document in the registry beside it. Defaulting the score
    # file under a *custom* registry therefore pairs scores with a registry that
    # was never meant to hold them, and the provenance cross-check correctly
    # rejects it -- which broke `--model-cards` for every alternate registry that
    # does not happen to contain all nine default score sources.
    #
    # So the default score file is only assumed when the registry is also the
    # default one. A caller supplying a custom registry opts into scores
    # explicitly via `--benchmark-scores`, and gets a working adoption-only
    # rebuild otherwise.
    # Compared by path, not against None: the CLI always supplies a
    # `--model-cards` value (it has a default), so "the caller passed nothing"
    # and "the caller passed the default" have to be treated alike here.
    #
    # Resolved before comparing, because `--model-cards "$PWD/data/model_cards.yml"`
    # names the same file as the relative default and would otherwise be treated
    # as a custom registry, silently dropping scores and insights from a build
    # that should have carried them.
    scores_file = scores_path
    if scores_file is None and _same_file(registry_file, DEFAULT_REGISTRY_PATH):
        scores_file = DEFAULT_SCORES_PATH
    # The score layer cites `source_id`s that must exist in the registry, so it
    # is only built when the registry it cites is present. Publishing scores
    # whose provenance cannot be checked would break the one promise this
    # dataset makes about itself.
    progression = (
        score_progression(load_scores(scores_file), registry)
        if scores_file is not None and scores_file.exists() and registry
        else None
    )

    return {
        "model_card_leaderboard": leaderboard,
        "benchmark_score_progression": progression,
        "benchmark_insights": build_insights(leaderboard, progression),
    }


def kw_bench_layer(
    store_path: Path | None,
    *,
    tracks: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """The KW-Bench capability layer, or an explicit empty state.

    A missing store is normal before the first backfill and must not fail the
    build. The layer still publishes the rubric reference and a zeroed set of
    bars so the dashboard can describe the scale it is about to show rather
    than the key simply being absent.
    """
    if store_path is None or not store_path.exists():
        candidates = [{**track, "level": kw_bench.UNCLASSIFIED} for track in (tracks or [])]
        return {
            "shadow": True,
            "schema_version": kw_bench.CLASSIFICATION_SCHEMA_VERSION,
            "kw_bench_version": kw_bench.KW_BENCH_VERSION,
            "chart_levels": list(kw_bench.CHART_LEVELS),
            "level_counts": kw_bench.level_counts(candidates),
            "level_counts_released": kw_bench.level_counts(candidates, released_only=True),
            "coverage": kw_bench.coverage(candidates),
            "reference": kw_bench.kw_bench_reference(),
            "track_count": len(candidates),
        }
    return classification_layer(store_path, tracks=tracks)


def dashboard_data(
    snapshots: list[dict[str, Any]],
    *,
    registry_path: Path | None = None,
    scores_path: Path | None = None,
    kw_bench_store_path: Path | None = None,
    release_signals: ReleaseSignals | None = None,
) -> dict[str, Any]:
    days: list[dict[str, Any]] = []
    categories: set[str] = set()
    sources: set[str] = set()
    organizations: set[str] = set()
    event_kinds: set[str] = set()
    science_domains: set[str] = set()
    # A record whose own card declares it a copy of another dataset (#1232)
    # is left out only where the radar holds that original; the snapshots
    # stay as recorded, and each day counts what it hid as
    # `declared_copies_hidden` so the drop is visible.
    snapshots, hidden_copies = hide_copies_of_present_originals(snapshots)
    for snapshot in snapshots:
        # Snapshot schema v2 predates scoring-version metadata. Preserve those
        # historical 0-4 values explicitly so a current 0-100 label and formula
        # can never be shown beside arithmetic they did not produce.
        # `science_domains` is the other rebuild-time derivation besides
        # `organizations`: a routing tag replayed from stored title/summary so
        # every historical day lights up without rewriting any snapshot. It is
        # deliberately absent from attention observations, which are commentary
        # about records rather than benchmark evidence.
        evidence_items = [
            {
                **item,
                "score_version": int(item.get("score_version") or 1),
                "score_max": float(item.get("score_max") or 4.0),
                "organizations": organizations_for_item(item),
                "science_domains": science_domains_for_record(item),
            }
            for item in snapshot["evidence_items"]
        ]
        observations = snapshot["attention"]["observations"]
        category_counts = Counter(
            category for item in evidence_items for category in item["categories"]
        )
        # A record re-announced as "updated" (a new version of a paper, a
        # repository pushing again) is not new activity in the field the way a
        # first "released" sighting is. Trend deltas built from the mixed count
        # register a version bump as if it were a fresh benchmark landing.
        category_counts_released = Counter(
            category
            for item in evidence_items
            if item["event_kind"] == "released"
            for category in item["categories"]
        )
        source_counts = Counter(item["source"] for item in evidence_items)
        contributing_source_counts = Counter(
            source
            for item in evidence_items
            for source in {item["source"], *(item.get("contributing_sources") or [])}
        )
        event_counts = Counter(item["event_kind"] for item in evidence_items)
        attention_source_counts = Counter(item["source"] for item in observations)
        attention_event_counts = Counter(item["event_kind"] for item in observations)
        attention_new_count = sum(
            str(item["observed_at"]).startswith(snapshot["date"]) for item in observations
        )
        categories.update(category_counts)
        categories.update(
            category for item in observations for category in item.get("categories") or []
        )
        sources.update(source_counts)
        sources.update(attention_source_counts)
        organizations.update(
            organization
            for item in evidence_items
            for organization in item.get("organizations") or []
        )
        event_kinds.update(event_counts)
        event_kinds.update(attention_event_counts)
        science_domains.update(
            domain for item in evidence_items for domain in item["science_domains"]
        )
        evidence_health = [
            entry
            for entry in snapshot["ingest_health"]
            if entry.get("kind", "evidence") == "evidence"
        ]
        coverage_signature = sorted(
            f"{entry['source']}:{'ok' if entry['ok'] else 'failed'}" for entry in evidence_health
        )
        coverage_gaps = sorted(entry["source"] for entry in evidence_health if not entry["ok"])
        required_coverage_gaps = sorted(
            entry["source"]
            for entry in evidence_health
            if not entry["ok"] and entry["source"] in REQUIRED_SOURCES
        )
        days.append(
            {
                "date": snapshot["date"],
                "generated_at": snapshot["generated_at"],
                "since": snapshot["since"],
                "item_count": len(evidence_items),
                "evidence_count": len(evidence_items),
                "declared_copies_hidden": hidden_copies[snapshot["date"]],
                "category_counts": dict(sorted(category_counts.items())),
                "category_counts_released": dict(sorted(category_counts_released.items())),
                "source_counts": dict(sorted(source_counts.items())),
                "contributing_source_counts": dict(sorted(contributing_source_counts.items())),
                "event_kind_counts": dict(sorted(event_counts.items())),
                "evidence_items": evidence_items,
                "attention": {
                    "observations": observations,
                    "active_count": len(observations),
                    "new_count": attention_new_count,
                    "source_counts": dict(sorted(attention_source_counts.items())),
                    "event_kind_counts": dict(sorted(attention_event_counts.items())),
                },
                "ingest_health": snapshot["ingest_health"],
                "producer_health": snapshot["producer_health"],
                "selection": snapshot.get("selection") or {},
                # Empty object on days generated before the briefing was
                # persisted, or days where the call was skipped or failed. The
                # dashboard renders its own absent state from that.
                "briefing": snapshot.get("briefing") or {},
                # Where the day's published share images are (issue #671), or
                # an empty object for a day the share step never ran on. The
                # dashboard shows a Share control only where this names an image.
                "share": _share_images(snapshot.get("share")),
                # Same contract as `briefing`: an empty object means the opt-in
                # Q&A did not run for this day, which the dashboard renders as
                # its own absent state rather than as an empty answer set.
                "questions": snapshot.get("questions") or {},
                "coverage_complete": not coverage_gaps,
                "coverage_gaps": coverage_gaps,
                "coverage_signature": coverage_signature,
                # Required-source health only: unlike coverage_complete above,
                # this ignores optional sources missing an API key so it can
                # drive a "degraded" signal without firing on every run.
                "required_coverage_complete": not required_coverage_gaps,
                "required_coverage_gaps": required_coverage_gaps,
            }
        )
    _attach_category_trends(days)
    corpus = build_corpus(snapshots)
    last_successful = next(
        (day for day in reversed(days) if day["required_coverage_complete"]), None
    )
    papers = paper_institutions(release_signals) if release_signals else {}
    counts = institution_counts(papers)
    return {
        "schema_version": SCHEMA_VERSION,
        "latest_date": days[-1]["date"] if days else None,
        "snapshot_count": len(days),
        "generated_at": days[-1]["generated_at"] if days else None,
        # Distinct from `generated_at`: the most recent run where every
        # required source (arxiv, huggingface, github) reported `ok`, vs. the
        # most recent run at all. A stale-data banner needs both to tell "no
        # run happened" apart from "a run happened but a required connector
        # failed" (issue #53). Optional sources missing an API key do not
        # count against this.
        "last_successful_collection_at": (
            last_successful["generated_at"] if last_successful else None
        ),
        "degraded": not days[-1]["required_coverage_complete"] if days else False,
        "facets": {
            "dates": [day["date"] for day in days],
            "categories": sorted(categories),
            "sources": sorted(sources),
            "organizations": sorted(organizations),
            "event_kinds": sorted(event_kinds),
            "kinds": ["evidence", "attention"],
            # Routing facet for the upcoming AI-for-Science view; empty until
            # a corpus day declares a domain. Not a quality signal.
            "science_domains": sorted(science_domains),
        },
        "days": days,
        "corpus": corpus,
        # Issue #153, shadow mode. The KW-Bench L0-L5 capability layer is
        # published beside the taxonomy counts, not in place of them, so the
        # level distribution can be audited against the real corpus before the
        # visible chart switches over. The payload marks itself `shadow: true`;
        # the browser does not read it yet.
        "kw_bench": kw_bench_layer(
            kw_bench_store_path,
            tracks=derive_tracks(snapshots),
        ),
        "latest_releases_leaderboard": build_latest_releases_leaderboard(
            snapshots,
            registry_path=registry_path,
            signals=release_signals,
            institution_counts=counts if release_signals else None,
        ),
        # Issue #1120: institutions by the number of benchmark papers they
        # appear on, OpenAlex names only. Triage by a disclosed count, not a
        # grade of any institution.
        "institution_ranking": (
            institution_ranking(counts, paper_count=len(papers)) if release_signals else None
        ),
        # Curated and versioned in the repository rather than collected daily:
        # they answer "which benchmarks do vendors report", "how have the
        # readable scores moved", and "what do those two together say", which
        # are different questions from "what was released today" and move on a
        # different clock.
        **_curated_layers(registry_path, scores_path),
        # Keep every rubric required by the history. The browser selects by
        # each record's score_version, so a v1 score is never explained using
        # v2 arithmetic.
        "rubrics": {
            "1": legacy_rubric_reference(),
            "2": v2_rubric_reference(
                lookback_hours=(
                    (days[-1].get("selection") or {}).get("lookback_hours") or 48 if days else 48
                ),
            ),
            "3": v3_rubric_reference(
                lookback_hours=(
                    (days[-1].get("selection") or {}).get("lookback_hours") or 48 if days else 48
                ),
            ),
            "4": v4_rubric_reference(
                lookback_hours=(
                    (days[-1].get("selection") or {}).get("lookback_hours") or 48 if days else 48
                ),
            ),
            "5": v5_rubric_reference(
                lookback_hours=(
                    (days[-1].get("selection") or {}).get("lookback_hours") or 48 if days else 48
                ),
            ),
            "6": v6_rubric_reference(
                lookback_hours=(
                    (days[-1].get("selection") or {}).get("lookback_hours") or 48 if days else 48
                ),
            ),
            str(SCORING_VERSION): rubric_reference(
                lookback_hours=(
                    (days[-1].get("selection") or {}).get("lookback_hours") or 48 if days else 48
                ),
            ),
        },
        # Backward-compatible alias for the global information button.
        "rubric": rubric_reference(
            lookback_hours=(
                (days[-1].get("selection") or {}).get("lookback_hours") or 48 if days else 48
            ),
        ),
    }


def records_badge(dashboard: dict[str, Any]) -> str:
    """A Shields.io endpoint reporting how many records the corpus holds.

    This is the number that used to be hand-edited into the README ("4,000+
    records") and drifted out of date on every collection. Deriving it from the
    same dashboard bundle the leaderboard and feed are built from means the
    badge can only ever state what the corpus actually contains. `observation_count`
    is the count of records pulled in across every snapshot; a benchmark re-seen
    on a later day counts again, because the number describes crawled activity,
    not unique artifacts. A single number seen without context is the same
    misreading the leaderboard badge guards against, so the day count ships as
    the denominator.
    """
    corpus = dashboard["corpus"]
    days = dashboard.get("snapshot_count") or 0
    return (
        json.dumps(
            {
                "schemaVersion": 1,
                "label": "benchmark records collected",
                "message": f"{corpus['observation_count']} records · {days} days",
                "color": "blue",
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n"
    )


def _share_images(share: dict[str, Any] | None) -> dict[str, Any]:
    """Public image URLs for a snapshot's ``share`` block, keyed by card URL.

    The images themselves are rendered by the daily pipeline from this block,
    so the file names follow the card order. Keep the same creator and blurb
    fields beside each image so X captions do not lose the names in the PNG.
    """
    # Imported here because daily_top imports this module.
    from .creator_names import clean_creators
    from .daily_top import card_image_name, daily_image_url

    cards = [card for card in (share or {}).get("cards") or [] if card.get("url")]
    if not cards or not share or not share.get("date"):
        return {}
    day = str(share["date"])
    return {
        "top3_image": daily_image_url(day, "top3.png"),
        "cards": [
            {
                "url": str(card["url"]),
                "title": str(card.get("title") or ""),
                # Days written before the cleanup still carry duplicate and
                # LaTeX-escaped names; captions read these lists, the PNG
                # already rendered for that day does not change.
                **clean_creators(
                    list(card.get("authors") or []), list(card.get("affiliations") or [])
                ),
                "blurb": str(card.get("blurb") or ""),
                "image": daily_image_url(day, card_image_name(index)),
            }
            for index, card in enumerate(cards, start=1)
        ],
    }


def home_stats(dashboard: dict[str, Any], catalog: dict[str, int] | None = None) -> dict[str, int]:
    """The homepage tiles' numbers, each taken from what this build published (#438).

    Every value is a count another surface already states: the unified
    catalog's records, scores and scored records (/benchmarks/, /saturation/),
    the records badge's records and days, and the model-card leaderboard's
    cards and labs. The score totals come from the catalog, not from the
    model-card score progression, because the catalog also holds every
    registry and leaderboard score with its cited document; the progression
    alone undercounts them. A count this build does not have is left out, and
    the page hides that tile rather than show a guess.
    """
    catalog = catalog or {}
    corpus = dashboard.get("corpus") or {}
    cards = dashboard.get("model_card_leaderboard") or {}
    values = {
        "catalog_benchmarks": catalog.get("records"),
        "records": corpus.get("observation_count"),
        "days": dashboard.get("snapshot_count"),
        "model_cards": cards.get("model_card_count"),
        "labs": cards.get("organization_count"),
        "scores": catalog.get("scores"),
        "scored_benchmarks": catalog.get("scored_records"),
    }
    return {key: value for key, value in values.items() if isinstance(value, int) and value > 0}


def catalog_counts(index_path: Path) -> dict[str, int] | None:
    """The unified catalog's record count and score totals, or None without one.

    ``score_count`` is each record's number of score observations across every
    registered source, the same field the catalog pages report.
    """
    if not index_path.exists():
        return None
    index = json.loads(index_path.read_text(encoding="utf-8"))
    records = index.get("benchmarks") or []
    counts = [int(record.get("score_count") or 0) for record in records]
    count = index.get("count")
    return {
        "records": count if isinstance(count, int) else len(records),
        "scores": sum(counts),
        "scored_records": sum(1 for value in counts if value > 0),
    }


def dashboard_bootstrap(
    dashboard: dict[str, Any],
    *,
    payload_revision: str | None = None,
    catalog: dict[str, int] | None = None,
) -> dict[str, Any]:
    """Return the small payload needed for the first useful dashboard paint.

    The full bundle contains every historical observation and every corpus
    entity. Today and the model-card leaderboard need neither: they use the
    latest day, the curated leaderboard, its score progression, all supported
    latest-releases windows (only ~2.6 KB gzipped for all three), and corpus
    aggregate counts. Historical Today dates load per-day gzipped files and
    Explore loads its projected graph payload, so the browser never downloads
    ``radar.json`` (#1608).

    The score progression stays in this payload. It is what the leaderboard's
    score panel reads, and no view upgrades to another payload on the reader's
    way to that panel, so dropping it left the panel permanently empty.
    """
    corpus = dashboard.get("corpus") or {}
    bootstrap: dict[str, Any] = {
        **dashboard,
        "bootstrap": True,
        "days": (dashboard.get("days") or [])[-1:],
        "corpus": {"aggregates": corpus.get("aggregates") or {}},
    }
    if payload_revision is not None:
        bootstrap["payload_revision"] = payload_revision
    if dashboard.get("institution_ranking"):
        bootstrap["institution_ranking"] = dashboard["institution_ranking"]
    # Computed from the full corpus before it is trimmed above, so the
    # homepage's record count is the whole collection's, not the latest day's.
    bootstrap["home_stats"] = home_stats(dashboard, catalog)
    return bootstrap


_TREND_DAY_KEYS = (
    "attention",
    "category_counts",
    "category_counts_released",
    "category_trends",
    "coverage_complete",
    "coverage_gaps",
    "coverage_signature",
    "cumulative_category_counts",
    "cumulative_evidence_count",
    "date",
    "event_kind_counts",
    "evidence_count",
    "generated_at",
    "ingest_health",
    "item_count",
    "producer_health",
    "required_coverage_complete",
    "required_coverage_gaps",
    "selection",
    "since",
    "source_counts",
    "contributing_source_counts",
)


def dashboard_trends(
    dashboard: dict[str, Any],
    *,
    payload_revision: str | None = None,
    catalog: dict[str, int] | None = None,
) -> dict[str, Any]:
    """Return the chart payload for Trends, without daily evidence items.

    The Trends view plots counts, coverage, and source health across every
    committed scan. It does not read ``evidence_items``, briefing text, or the
    corpus graph. Those belong in ``radar.json`` for download, per-day files
    for historical Today, and ``radar-graph.json.gz`` for Explore.
    """
    corpus = dashboard.get("corpus") or {}
    result: dict[str, Any] = {
        **dashboard,
        "bootstrap": False,
        "days": [
            {key: day[key] for key in _TREND_DAY_KEYS if key in day}
            for day in dashboard.get("days") or []
        ],
        "corpus": {"aggregates": corpus.get("aggregates") or {}},
    }
    if payload_revision is not None:
        result["payload_revision"] = payload_revision
    # Trends and its Refresh button replace the page's data with this payload,
    # so it carries the homepage tiles' numbers too: a reader who refreshes
    # here and then returns to Today sees this build's totals, not the last.
    result["home_stats"] = home_stats(dashboard, catalog)
    return result


def dashboard_graph(dashboard: dict[str, Any]) -> dict[str, Any]:
    """Return the projected Explore relationship graph without observations.

    Preserves every entity ID and every typed edge in exact source order
    (including ``AUTHORED_BY`` for ``?entity=`` permalinks) while dropping
    ``corpus.observations`` and unused entity/edge attributes (#1608).
    """
    corpus = dashboard.get("corpus") or {}
    entities = [
        {
            "id": entity.get("id"),
            "type": entity.get("type"),
            "label": entity.get("label"),
            "url": entity.get("url"),
            "first_seen_at": entity.get("first_seen_at"),
            "last_seen_at": entity.get("last_seen_at"),
            "observation_count": entity.get("observation_count"),
            "latest_score": entity.get("latest_score"),
            "seen_day_count": len(entity.get("seen_days") or []),
        }
        for entity in corpus.get("entities") or []
    ]
    edges = [
        {
            "source": edge.get("source"),
            "target": edge.get("target"),
            "type": edge.get("type"),
        }
        for edge in corpus.get("edges") or []
    ]
    return {
        "schema_version": corpus.get("schema_version", 1),
        "entity_count": corpus.get("entity_count", len(entities)),
        "edge_count": corpus.get("edge_count", len(edges)),
        "observation_count": corpus.get("observation_count", 0),
        "entities": entities,
        "edges": edges,
    }


def dashboard_payload_revision(
    dashboard: dict[str, Any],
    graph: dict[str, Any] | None = None,
) -> str:
    """Return a deterministic content revision for browser split payloads (#1608).

    ``generated_at`` comes from the latest snapshot, so a historical correction
    (author links, record removal) can change an older day or the graph without
    changing ``generated_at``. Hashing the enriched days and projected graph
    guarantees cache busting and build-match validation across every edit.
    """
    hasher = hashlib.sha256()
    hasher.update(str(dashboard.get("generated_at") or "").encode("utf-8"))
    for day in dashboard.get("days") or []:
        hasher.update(_compact_json_bytes(day))
    projected = graph if graph is not None else dashboard_graph(dashboard)
    hasher.update(_compact_json_bytes(projected))
    return hasher.hexdigest()[:16]


def write_day_payloads(
    output: Path,
    dashboard: dict[str, Any],
    *,
    payload_revision: str,
) -> Path:
    """Write one deterministic gzipped payload per enriched snapshot day (#1608)."""
    days_dir = output.parent / "days"
    days_dir.mkdir(parents=True, exist_ok=True)
    written: set[str] = set()
    generated_at = dashboard.get("generated_at")
    for day in dashboard.get("days") or []:
        day_date = str(day.get("date") or "").strip()
        if not day_date:
            continue
        filename = f"{day_date}.json.gz"
        written.add(filename)
        _write_json_gz(
            days_dir / filename,
            {
                "schema_version": 2,
                "generated_at": generated_at,
                "payload_revision": payload_revision,
                "date": day_date,
                "day": day,
            },
        )
    for stale in days_dir.glob("*.json.gz"):
        if stale.name not in written:
            stale.unlink()
    return days_dir


def write_graph_payload(
    output: Path,
    dashboard: dict[str, Any],
    graph: dict[str, Any],
    *,
    payload_revision: str,
) -> Path:
    """Write the deterministic gzipped Explore relationship graph (#1608)."""
    graph_path = output.with_name(f"{output.stem}-graph.json.gz")
    _write_json_gz(
        graph_path,
        {
            "schema_version": 2,
            "generated_at": dashboard.get("generated_at"),
            "payload_revision": payload_revision,
            "corpus": graph,
        },
    )
    return graph_path


# Calendar-day windows the Today time-window control offers. app.js keeps the
# same table (TODAY_WINDOWS) and reads the file written for each one.
TODAY_WINDOW_DAYS = (30, 60, 90)


def _sighting_key(kind: str, item: dict[str, Any]) -> str:
    """Identify a record together with every field a Today filter reads.

    app.js filters first and then keeps each record's latest matching sighting
    (filteredObservations), so an older sighting is redundant only when a newer
    one is identical in the record identity and in all filter inputs: event
    kind, categories, organizations, producer, title, summary and source.
    Otherwise a record released yesterday and updated today would vanish under
    the Released filter.
    """
    if kind == "attention":
        fallback = f"{item.get('source')}\0{item.get('source_id')}"
        identity: Any = [kind, str(item.get("observation_id") or fallback)]
    else:
        identity = [kind, str(item.get("source")), str(item.get("source_id"))]
    inputs = [
        item.get("source"),
        item.get("event_kind"),
        item.get("categories"),
        item.get("organizations"),
        item.get("producer"),
        item.get("title"),
        item.get("summary"),
    ]
    return json.dumps([identity, inputs], sort_keys=True, ensure_ascii=False)


def dashboard_window(
    dashboard: dict[str, Any],
    window_days: int,
    *,
    payload_revision: str | None = None,
) -> dict[str, Any]:
    """Return what Today needs for a 30, 60 or 90 day window, without repeat rows.

    radar.json repeats a record on every day it was seen: the last 90 days hold
    42,489 evidence rows for 23,932 distinct records, and the file is 324 MB in
    memory because it also carries the corpus graph (issue #1058). A window view
    shows each record once, so a sighting that a newer one repeats exactly adds
    nothing. A sighting that differs from every newer one in anything a Today
    filter reads stays (see ``_sighting_key``), so each filtered view lists the
    rows it lists from radar.json.
    """
    days = dashboard.get("days") or []
    latest = str(dashboard.get("latest_date") or (days[-1]["date"] if days else ""))
    if not latest:
        empty: dict[str, Any] = {
            "schema_version": 2,
            "window_days": window_days,
            "generated_at": dashboard.get("generated_at"),
            "days": [],
        }
        if payload_revision is not None:
            empty["payload_revision"] = payload_revision
        return empty
    start = (date.fromisoformat(latest) - timedelta(days=window_days - 1)).isoformat()
    in_window = [day for day in days if start <= str(day["date"]) <= latest]
    seen: set[str] = set()
    kept: dict[str, dict[str, Any]] = {}
    for day in reversed(in_window):  # newest first, so the first sighting is the latest
        # Only a sighting on a newer day removes a row. Two rows for one record on
        # the same day both stay: app.js picks between them after sorting, and
        # picking here would choose differently.
        today: set[str] = set()
        evidence = []
        for item in day.get("evidence_items") or []:
            key = _sighting_key("evidence", item)
            if key not in seen:
                today.add(key)
                evidence.append(item)
        attention = []
        for item in (day.get("attention") or {}).get("observations") or []:
            key = _sighting_key("attention", item)
            if key not in seen:
                today.add(key)
                attention.append(item)
        seen |= today
        kept[str(day["date"])] = {
            "date": day["date"],
            "generated_at": day.get("generated_at"),
            "selection": day.get("selection"),
            # A few image links per day: an older item shared from a window
            # still finds the card its day published (#1019).
            "share": day.get("share") or {},
            "evidence_items": evidence,
            "attention": {"observations": attention},
        }
    result: dict[str, Any] = {
        "schema_version": 2,
        "window_days": window_days,
        # The page compares this with the bootstrap's own, so a window file from
        # another build is never mixed into the list.
        "generated_at": dashboard.get("generated_at"),
        "start_date": start,
        "latest_date": latest,
        "days": [kept[str(day["date"])] for day in in_window],
    }
    if payload_revision is not None:
        result["payload_revision"] = payload_revision
    return result


def dashboard_search_index(dashboard: dict[str, Any]) -> dict[str, Any]:
    """Return the compact latest-sighting payload used by archive-wide search."""
    latest: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for day in dashboard.get("days") or []:
        selection = day.get("selection") or {}
        entries = [(item, "evidence") for item in day.get("evidence_items") or []] + [
            (item, "attention") for item in (day.get("attention") or {}).get("observations") or []
        ]
        for item, kind in entries:
            observation = {
                **item,
                "recommendation_score": selection.get("recommendation_score"),
                "minimum_score": selection.get("minimum_score"),
                "snapshot_date": day["date"],
                "snapshot_generated_at": day.get("generated_at"),
                "observation_kind": kind,
            }
            if kind == "attention":
                observation["artifact_urls"] = (
                    [item["primary_artifact_url"]] if item.get("primary_artifact_url") else []
                )
                observation["organizations"] = [item["producer"]] if item.get("producer") else []
                key = ("attention", str(item.get("observation_id") or item.get("source_id")))
            else:
                share_card = next(
                    (
                        card
                        for card in (day.get("share") or {}).get("cards") or []
                        if card.get("url") == item.get("url")
                    ),
                    None,
                )
                if share_card and share_card.get("image"):
                    observation["share_image"] = share_card["image"]
                    observation["share_card"] = share_card
                threshold = selection.get("recommendation_score")
                if observation.get("recommended") is None:
                    observation["recommended"] = threshold is not None and float(
                        item.get("total_score") or 0
                    ) >= float(threshold)
                # Each Zenodo version keeps its own row, and so its own record
                # page; search shows a deposit as one result by grouping rows
                # on record_identity (search_index.record_key, #1367).
                key = ("evidence", f"{item.get('source')}\0{item.get('source_id')}")
            filter_key = json.dumps(
                [
                    key,
                    observation.get("event_kind"),
                    observation.get("categories"),
                    observation.get("organizations"),
                    observation.get("producer"),
                    observation.get("title"),
                    observation.get("summary"),
                ],
                ensure_ascii=False,
                sort_keys=True,
            )
            previous = latest.get((key[0], filter_key)) or []
            previous_date = previous[0]["snapshot_date"] if previous else ""
            if observation["snapshot_date"] > previous_date:
                latest[(key[0], filter_key)] = [observation]
            elif observation["snapshot_date"] == previous_date:
                latest.setdefault((key[0], filter_key), []).append(observation)
    searchable_fields = {
        "source",
        "source_id",
        "observation_id",
        "producer",
        "title",
        "summary",
        "url",
        "categories",
        "organizations",
        "event_kind",
        "published_at",
        # A Zenodo deposit is dated by when it was created; these say so.
        "published_basis",
        "published_source_value",
        "published_basis_inferred",
        # Links the record's author asked to add (#1465), shown under their labels.
        "author_links",
        # Whether the author corrected the title (#1843), the authors (#1880)
        # or the description, and the per-file licences the author gave (#1464).
        "title_corrected",
        "authors_corrected",
        "summary_corrected",
        "author_licenses",
        "author_licenses_source",
        "updated_at",
        "discovered_at",
        "observed_at",
        "metrics",
        "total_score",
        "recency_score",
        "score_version",
        "score_max",
        "relevance_score",
        "evidence_score",
        "adoption_score",
        "snapshot_date",
        "snapshot_generated_at",
        "observation_kind",
        "primary_artifact_url",
        "share_image",
        "share_card",
        "authors",
        "rationale",
        "watchlist",
        # Read by the result cards, so an index-backed hit must render the
        # same as a radar.json one: artifact links, the catalog card Share
        # uses, the recommended badge and the scan's cutoffs, GitHub-release
        # detection, Hacker News submissions, and the watchlist note.
        "artifact_urls",
        "catalog_slug",
        "catalog_card",
        "recommended",
        "recommendation_score",
        "minimum_score",
        "parser_version",
        "supporting_observations",
        "watchlist_note",
        "record_identity",
        "deposit_records",
    }
    observations = [
        {key: item[key] for key in searchable_fields if key in item}
        for items in latest.values()
        for item in items
    ]
    for observation in observations:
        # The page reads parser_version only to recognise a GitHub release;
        # every other value is about 70 KB of gzip that changes nothing shown.
        if not str(observation.get("parser_version") or "").startswith("github-releases/"):
            observation.pop("parser_version", None)
        # Only an expanded attention row lists its supporting submissions.
        if observation.get("observation_kind") != "attention":
            observation.pop("supporting_observations", None)
    return {
        "schema_version": 1,
        "generated_at": dashboard.get("generated_at"),
        "latest_date": dashboard.get("latest_date"),
        "observations": observations,
    }


def catalog_pages_by_url(index_path: Path) -> dict[str, str]:
    """Map each URL that exactly one catalog record cites as its source to that slug.

    A URL two records share names neither, and nothing is matched by name.
    """
    if not index_path.exists():
        return {}
    records = json.loads(index_path.read_text(encoding="utf-8")).get("benchmarks") or []
    slugs_by_url: dict[str, set[str]] = {}
    for record in records:
        url = str(record.get("source_url") or "")
        slug = str(record.get("slug") or "")
        if url and slug:
            slugs_by_url.setdefault(url, set()).add(slug)
    return {url: next(iter(slugs)) for url, slugs in slugs_by_url.items() if len(slugs) == 1}


def attach_catalog_cards(dashboard: dict[str, Any], index_path: Path) -> int:
    """Name the catalog record a Today item is, by exact URL, so it shares that card.

    A Today's radar item whose URL is exactly one catalog record's source URL
    is that benchmark, and every catalog record has a published share card
    (#1061). Sharing the record's card keeps the two cards from disagreeing.
    Only an exact, unique match counts: a URL two records share names neither,
    and nothing is matched by name. Returns how many items were tagged.
    """
    unique = catalog_pages_by_url(index_path)
    records = (
        json.loads(index_path.read_text(encoding="utf-8")).get("benchmarks") or [] if unique else []
    )
    cards = {
        record["slug"]: {
            "title": record.get("name") or record["slug"],
            "authors": list(record.get("authors") or []),
            "affiliations": list(record.get("institutions") or []),
            "blurb": record.get("description") or "",
            "publisher": record.get("publisher") or "",
        }
        for record in records
        if record.get("slug")
    }
    tagged = 0
    for day in dashboard.get("days") or []:
        for item in day.get("evidence_items") or []:
            slug = unique.get(str(item.get("url") or ""))
            if slug:
                item["catalog_slug"] = slug
                item["catalog_card"] = cards[slug]
                tagged += 1
    return tagged


def mark_zenodo_deposits(dashboard: dict[str, Any]) -> int:
    """Give each Zenodo version a ``record_identity`` naming its deposit (#1367).

    Archive search keeps one result per record. A record is otherwise keyed by
    source and source ID, so each version of one deposit was its own result.
    Records sharing a ``record_identity`` are one result, on the archive and
    search-index paths alike; `QueryService` groups by the same annotation.
    """
    return annotate_deposits(
        item for day in dashboard.get("days") or [] for item in day.get("evidence_items") or []
    )


def link_record_pages(dashboard: dict[str, Any], rows: list[dict[str, Any]]) -> None:
    """Give every item and search row the address of its record's page (#1450).

    An address can carry a hash that only the whole archive decides, so the
    browser reads it instead of working it out.
    """
    paths: dict[str, str] = {}
    for slug, row in assign_slugs(rows):
        paths[source_record_key(row)] = f"{RECORDS_PATH}{slug}/"
        # Each release of a repository shares its repository's page (#599).
        for key in row.get("folded_record_keys") or []:
            paths[key] = f"{RECORDS_PATH}{slug}/"
    for row in rows:
        row["record_path"] = paths[source_record_key(row)]
    for day in dashboard.get("days") or []:
        for item in day.get("evidence_items") or []:
            item["record_path"] = paths[source_record_key(item)]
        for item in (day.get("attention") or {}).get("observations") or []:
            item["record_path"] = paths[
                source_record_key({**item, "observation_kind": "attention"})
            ]


def rebuild_dashboard(
    snapshot_dir: Path,
    output: Path,
    *,
    feed_output: Path | None = None,
    registry_path: Path | None = None,
    scores_path: Path | None = None,
    kw_bench_store_path: Path | None = None,
    benchmark_shard_dir: Path = DEFAULT_SHARD_DIR,
    equivalences: list[dict[str, Any]] | None = None,
    release_signals: ReleaseSignals | None = None,
) -> dict[str, Any]:
    snapshots = load_snapshots(snapshot_dir)
    # Author-requested links, descriptions and licences (#1465, #1464) are
    # joined here, not in load_snapshots: the daily job loads snapshots before
    # it collects and writes the day's snapshot, and calls this only after, so
    # a bad record_links.yml can stop a rebuild but never the day's evidence.
    # Committed files are not changed.
    for snapshot in snapshots:
        for item in snapshot.get("evidence_items") or []:
            apply_author_corrections(item)
    value = dashboard_data(
        snapshots,
        registry_path=registry_path,
        scores_path=scores_path,
        kw_bench_store_path=kw_bench_store_path,
        release_signals=release_signals or load_release_signals(),
    )
    # normalize-catalog writes the index beside the shard directory.
    attach_catalog_cards(value, benchmark_shard_dir.parent / "benchmark-index.json")
    mark_zenodo_deposits(value)
    search_rows = dashboard_search_index(value)["observations"]
    link_record_pages(value, search_rows)
    # Compact JSON avoids ~150 MB of indentation whitespace on radar.json (#1608)
    # while preserving the complete schema for export-hf and external downloads.
    _write_json(output, value, indent=None)
    # The browser starts from radar-bootstrap.json and lazily fetches dedicated
    # view payloads (trends, windows, per-day gzipped files, gzipped graph, and
    # the sharded search index) so no browser path loads radar.json (#1608).
    graph = dashboard_graph(value)
    payload_revision = dashboard_payload_revision(value, graph)
    catalog = catalog_counts(benchmark_shard_dir.parent / "benchmark-index.json")
    bootstrap_path = output.with_name(f"{output.stem}-bootstrap{output.suffix}")
    _write_json(
        bootstrap_path,
        dashboard_bootstrap(value, payload_revision=payload_revision, catalog=catalog),
        indent=None,
    )
    trends_path = output.with_name(f"{output.stem}-trends{output.suffix}")
    _write_json(
        trends_path,
        dashboard_trends(value, payload_revision=payload_revision, catalog=catalog),
        indent=None,
    )
    for window_days in TODAY_WINDOW_DAYS:
        window_path = output.with_name(f"{output.stem}-window-{window_days}d{output.suffix}")
        _write_json(
            window_path,
            dashboard_window(value, window_days, payload_revision=payload_revision),
            indent=None,
        )
    write_day_payloads(output, value, payload_revision=payload_revision)
    write_graph_payload(output, value, graph, payload_revision=payload_revision)
    search_path = output.with_name(f"{output.stem}-search{output.suffix}")
    write_search_index(search_path, value, search_rows, payload_revision=payload_revision)
    # The record-count badge lives beside radar.json so it deploys with the same
    # dashboard build and can never report a corpus newer than the page it sits
    # on. It is the single self-describing "how much have we collected" signal
    # that a hyperlink citation wants, the same shape the leaderboard badge uses.
    badge_path = output.parent / "records-badge.json"
    badge_path.parent.mkdir(parents=True, exist_ok=True)
    badge_path.write_text(records_badge(value), encoding="utf-8")
    # The sitemap is a site-level discovery document, not dashboard data. When
    # this build also publishes the site-level feed, put the sitemap beside it
    # so robots.txt's /sitemap.xml URL resolves in the Pages artifact. Custom
    # data-only builds retain the local beside-output behavior.
    sitemap_output = (
        feed_output.with_name("sitemap.xml")
        if feed_output is not None
        else output.parent / "sitemap.xml"
    )
    # Saturation pages (#635) come from the same shards and the same rule
    # that writes them, so the sitemap lists exactly the pages that exist.
    benchmark_entries = benchmark_sitemap_entries(benchmark_shard_dir) + saturation_sitemap_entries(
        benchmark_shard_dir
    )
    # A data-only build writes no view pages, so it has no list of published
    # ones, and None asks for every view. That is right rather than empty: this
    # sitemap describes the deployed site, not this build's output directory,
    # the same way it lists benchmark pages this build did not write either.
    # The Pages build, which does write the pages, passes what it wrote.
    view_paths: list[str] | None = None
    blog_entries: list[tuple[str, str | None]] = []
    page_entries: list[tuple[str, str | None]] = []
    if feed_output is not None:
        app_pages = write_app_pages(value, sitemap_output.parent, equivalences)
        view_paths = app_pages["paths"]
        # /about/ and /media/ are prose, not views over the corpus, so they are
        # written from the shared chrome rather than from the dashboard
        # document. The nav links to them from every page this build writes, so
        # they are written unconditionally; only their sitemap date depends on
        # there being a corpus history to date it by.
        site_updated = site_lastmod(snapshots)
        about = write_about(sitemap_output.parent)
        page_entries = [(path, site_updated) for path in about["paths"]]
        # /faq/ states the README badge's record count, so it is dated like it.
        faq = write_faq(
            sitemap_output.parent,
            records=value["corpus"]["observation_count"],
            days=value.get("snapshot_count") or None,
        )
        page_entries.extend((path, site_updated) for path in faq["paths"])
        # /start/ walks a first visit through the views (#498).
        start = write_start(sitemap_output.parent)
        page_entries.extend((path, site_updated) for path in start["paths"])
        # /guides/swe/ and /logos.html are hand-written, but wear the shared
        # chrome like every other page (#1540), so they are written here too.
        write_standalone_pages(sitemap_output.parent)
        if (sitemap_output.parent / SWE_GUIDE_PATH.strip("/") / "index.html").is_file():
            page_entries.append((SWE_GUIDE_PATH, None))
        # /card/ is written by normalize-catalog with the benchmark pages (#1018).
        if (sitemap_output.parent / CARD_PAGE_PATH.strip("/") / "index.html").is_file():
            page_entries.append((CARD_PAGE_PATH, None))
        # /publications/ and /talks/ are written before the sitemap lists them.
        write_publications(sitemap_output.parent)
        page_entries.append((PUBLICATIONS_PATH, None))
        write_talks(sitemap_output.parent)
        page_entries.extend(talk_page_entries(sitemap_output.parent))
        # /showcase/ is the maintainer's own work, so it stays out of the nav,
        # the sitemap and the catalog search; it is reached by link (#1513).
        write_showcase(sitemap_output.parent)
        # /bfe/ reads the frozen v0.18.0 card census, not this build's registry, so
        # today's snapshot date says nothing about it; it is listed without lastmod.
        bfe = write_bfe(
            sitemap_output.parent,
            page_exists=lambda bid: (benchmark_shard_dir / f"{bid}.json").is_file(),
        )
        page_entries.extend((path, None) for path in bfe["paths"])
        # /fusion/ summarizes audited empirical results on frozen public snapshots,
        # so like /bfe/ and /talks/ it is listed without a daily snapshot lastmod.
        fusion = write_fusion(sitemap_output.parent)
        page_entries.extend((path, None) for path in fusion["paths"])
        # 404.html wears the same chrome; it is never listed in the sitemap.
        write_not_found(sitemap_output.parent)
        # The feed, blog and sitemap read the same published history as the
        # dashboard (#1232): a copy hidden from radar.json and search must not
        # reappear in a feed entry or a day's blog page. dashboard_data takes
        # the stored snapshots and filters them itself, so it can count what
        # each day hid; these consumers only need the filtered history.
        published, _ = hide_copies_of_present_originals(snapshots)
        write_feed(published, feed_output)
        catalog_index_path = benchmark_shard_dir.parent / "benchmark-index.json"
        if catalog_index_path.is_file():
            write_direction_feeds(
                json.loads(catalog_index_path.read_text(encoding="utf-8")),
                published,
                feed_output.parent / "feeds" / "directions",
                shard_dir=benchmark_shard_dir,
            )
        # One page per collection day, plus the blog's own feed. Built from the
        # same validated snapshots the dashboard is, in the same run, so a
        # brief can never describe a day the published corpus has moved past.
        blog = write_blog(
            published,
            sitemap_output.parent,
            catalog_pages=catalog_pages_by_url(benchmark_shard_dir.parent / "benchmark-index.json"),
            articles_dir=sitemap_output.parent.parent / "data" / "blog_posts",
        )
        blog_entries = blog["sitemap_entries"]
        # One page per record search can find, with its own sitemap index that
        # robots.txt names, so the main sitemap stays under its URL limit.
        write_record_pages(search_rows, sitemap_output.parent)
    write_sitemap(
        snapshots,
        sitemap_output,
        benchmark_entries,
        view_paths=view_paths,
        blog_entries=blog_entries,
        page_entries=page_entries,
    )
    return value


def rescore_snapshot_history(
    config: dict[str, Any],
    snapshot_dir: Path,
) -> dict[str, Any]:
    """Recompute stored taxonomy categories for every snapshot on disk.

    Snapshots are append-only and were never rewritten when the taxonomy
    changed, so a category added on day N stayed absent from days 1..N-1 and
    the dashboard divided a one-day numerator by a nine-day denominator. That
    alone published `agentic: 3` when re-scoring the same corpus yielded 16
    (issue #52); no keyword change can fix it, because the old days simply
    carry no such tag.

    Only `categories` and the "Matched:" rationale are rewritten. Scores,
    timestamps, selection counts and health are left exactly as recorded: they
    describe what the pipeline did on the day it ran, and rewriting them would
    turn an audit trail into a fiction. The consequence is that a re-scored
    record can carry a category its stored `total_score` never reflected,
    which is the honest trade -- the tag is a property of the artifact, the
    score is a property of the run.
    """
    taxonomy = config["taxonomy"]
    version = taxonomy_version(taxonomy)
    paths = sorted(snapshot_dir.glob("*.json"))
    before: Counter[str] = Counter()
    after: Counter[str] = Counter()
    changed = 0
    migrated: list[str] = []
    for path in paths:
        raw = json.loads(path.read_text(encoding="utf-8"))
        snapshot = normalize_snapshot(raw, source=str(path))
        # Normalizing a v1 document renames `items` to `evidence_items` and
        # synthesizes the v2-only blocks, which is a schema migration rather
        # than a rescore. `migrate` exists as its own command precisely so that
        # rewrite is a deliberate act, so report it instead of performing it
        # silently under a summary that reads "0 records changed".
        if int(raw.get("schema_version") or 0) != int(snapshot.get("schema_version") or 0):
            migrated.append(path.name)
        for record in snapshot.get("evidence_items") or []:
            previous = list(record.get("categories") or [])
            before.update(previous)
            haystack = f"{record.get('title', '')} {record.get('summary', '')}".lower()
            categories: list[str] = []
            matched: list[str] = []
            for category, terms in taxonomy.items():
                if isinstance(terms, dict):
                    hit = match_proximity_rule(haystack, terms)
                    matches = [hit] if hit else []
                else:
                    # Same matcher as the daily pipeline (pipeline.score_item):
                    # a bare substring test lets `corpora` match inside
                    # "incorporates", re-tagging the corpus differently than
                    # the run that produced it and making every `reclassified`
                    # marker describe a matcher difference rather than a rules
                    # change.
                    matches = [term for term in terms if match_phrase(haystack, term)]
                if matches:
                    categories.append(category)
                    matched.extend(str(term) for term in matches[:2])
            after.update(categories)
            if categories != previous:
                changed += 1
                # A rewritten category is a third kind of event, alongside
                # "released" and "updated" (issue #72). Without this marker a
                # reclassification is indistinguishable from a fresh sighting
                # once written: PR #67 moved cumulative `agentic` from 3 to 78
                # in a single command, and a reader had no way to tell that
                # from 75 agent benchmarks appearing. `event_kind` is left
                # alone deliberately -- it records what the *source* announced,
                # and rewriting it here would destroy that to describe
                # something the source never did.
                record["reclassified"] = {
                    "from": previous,
                    "to": list(categories),
                    # Which rules did the rewriting. Two reclassification
                    # passes under different taxonomies are different events,
                    # and only the version tells them apart.
                    "taxonomy_version": version,
                }
            else:
                # Cleared when a later pass leaves the categories alone.
                # `rescore` is idempotent and gets re-run routinely, so a marker
                # that is only ever written accumulates: a record reclassified
                # once would carry that claim forever, and a reader auditing a
                # trend would attribute today's count to a rules change that
                # happened weeks ago and has since settled. The marker has to
                # describe this pass or it describes nothing.
                record.pop("reclassified", None)
            record["categories"] = categories
            # Stamped on every record, not only the changed ones. A record
            # whose categories happened not to move was still evaluated by
            # these rules, and "classified by taxonomy X" is what makes a
            # cross-day category count comparable at all.
            record["taxonomy_version"] = version
            rationale = [
                reason
                for reason in record.get("rationale") or []
                if not str(reason).startswith("Matched:")
            ]
            if matched:
                rationale.insert(0, f"Matched: {', '.join(sorted(set(matched)))}")
            record["rationale"] = rationale
        # The snapshot's own selection block records the taxonomy its counts
        # were computed under, so a consumer reading aggregates rather than
        # individual records inherits the same provenance.
        selection = snapshot.get("selection")
        if isinstance(selection, dict):
            selection["taxonomy_version"] = version
        validate_snapshot(snapshot, source=str(path))
        _write_json(path, snapshot)
    return {
        "snapshots": len(paths),
        "records_changed": changed,
        "schema_migrated": migrated,
        "taxonomy_version": version,
        "before": dict(sorted(before.items())),
        "after": dict(sorted(after.items())),
    }


def migrate_snapshot_history(config: dict[str, Any], snapshot_dir: Path) -> list[dict[str, Any]]:
    paths = sorted(snapshot_dir.glob("*.json"))
    snapshots: list[dict[str, Any]] = []
    versions: list[int] = []
    for path in paths:
        raw = json.loads(path.read_text(encoding="utf-8"))
        versions.append(int(raw.get("schema_version") or 0))
        snapshot = normalize_snapshot(raw, source=str(path))
        _backfill_github_release_titles(snapshot)
        snapshots.append(snapshot)
    if snapshots and versions[-1] == 1:
        latest = snapshots[-1]
        observed_at = _validate_time(
            latest["generated_at"],
            source=str(paths[-1]),
            field="generated_at",
        )
        previous_attention = latest["discovery_state"].get("attention") or {}
        observations, ingest_health, producer_health, attention_state = fetch_attention_feeds(
            config.get("attention") or {},
            observed_at=observed_at,
            previous_state=previous_attention,
        )
        latest["attention"] = {
            "observations": [observation.to_dict() for observation in observations]
        }
        latest["ingest_health"] = [
            health for health in latest["ingest_health"] if health.get("kind") != "attention"
        ] + [health.to_dict() for health in ingest_health]
        latest["producer_health"] = [health.to_dict() for health in producer_health]
        latest["discovery_state"]["attention"] = attention_state
    for path, snapshot in zip(paths, snapshots, strict=True):
        validate_snapshot(snapshot, source=str(path))
        _write_json(path, snapshot)
    return snapshots


def _backfill_github_release_titles(snapshot: dict[str, Any]) -> int:
    """Reparse persisted bare-tag release titles with the current connector."""
    changed = 0
    for record in snapshot.get("evidence_items") or []:
        if record.get("source") != "GitHub Release":
            continue
        source_id = str(record.get("source_id") or "")
        if "@" not in source_id:
            continue
        repository, tag = source_id.rsplit("@", 1)
        if not repository or not tag:
            continue
        current = str(record.get("title") or "").strip()
        corrected = github_release_title(repository, tag, current)
        if corrected == current:
            continue
        record["title"] = corrected
        # This migration only reparses titles. It does not reinterpret legacy
        # counters under the /4 missing-metric contract.
        record["parser_version"] = "github-releases/3"
        changed += 1
    return changed
