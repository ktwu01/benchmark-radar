from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any


@dataclass(slots=True)
class RadarItem:
    source: str
    source_id: str
    title: str
    url: str
    published_at: datetime
    updated_at: datetime | None = None
    # What published_at is dated by, and the source's own value when it was
    # replaced (#1016). Zenodo records it: "publication_date" when the
    # uploader's value dates the record, "created" when the deposition's
    # created time stands in because that value was in the future or
    # unreadable (#907, #1013). "activity" marks a record whose source gave no
    # publication date, or only a year, so its latest activity stands in, and "month" one
    # whose source gave only the month, so its first day stands in. Other
    # sources leave both unset.
    published_basis: str | None = None
    published_source_value: str | None = None
    discovered_at: datetime | None = None
    retrieved_at: datetime | None = None
    # Digest activity drives collection without replacing publication provenance.
    digest_activity_at: str | None = None
    summary: str = ""
    event_kind: str = "discovered"
    authors: list[str] = field(default_factory=list)
    organizations: list[str] = field(default_factory=list)
    artifact_urls: list[str] = field(default_factory=list)
    # A version's deposit as its source states it: the record's own DOI URL ->
    # its "all versions" concept DOI URL (Zenodo's conceptdoi, DataCite's
    # IsVersionOf). Keyed by the record it describes, so a same-day merge that
    # absorbs another record keeps that record's entry under its own DOI and
    # never reads it as the survivor's deposit (#1367).
    version_of: dict[str, str] = field(default_factory=dict)
    metrics: dict[str, float] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict, repr=False)
    parser_version: str = "radar-item/1"
    raw_payload_hash: str = ""
    categories: list[str] = field(default_factory=list)
    # Theme tags a curated source attached itself, namespaced by that source
    # (e.g. `xbsleepy:planning`). Kept apart from `categories`, which only ever
    # holds the local taxonomy's keyword matches: retention and the
    # unclassified counts read `categories`, and a source must not be able to
    # classify itself into the corpus.
    source_tags: list[str] = field(default_factory=list)
    # Corroborating discovery sources preserved when copies merge. The primary
    # source and unique-record counts remain independent of this provenance.
    contributing_sources: list[str] = field(default_factory=list)
    # Metrics split by the source that reported each value, populated when
    # copies of one artifact merge in a pass (#841). The snapshot merge
    # replaces one source's map wholesale, so without this a later revision
    # from the envelope source drops every other contributor's measurement
    # it omits. Empty for unmerged records; `to_dict` omits it then.
    metrics_by_source: dict[str, dict[str, float]] = field(default_factory=dict)
    evidence_score: float = 0.0
    relevance_score: float = 0.0
    recency_score: float = 0.0
    adoption_score: float = 0.0
    total_score: float = 0.0
    score_version: int = 2
    score_max: float = 100.0
    # Presentation metadata only. Eligibility is determined independently by
    # taxonomy/watchlist and explicit suppression rules.
    recommended: bool = False
    suppression_reasons: list[str] = field(default_factory=list)
    rationale: list[str] = field(default_factory=list)
    # Set when the record matches a named artifact on the configured
    # watchlist. Routing metadata only: it never alters a score.
    watchlist: str | None = None
    watchlist_note: str = ""

    @property
    def canonical_key(self) -> str:
        return f"{self.source}:{self.source_id}".lower()

    def to_dict(self) -> dict[str, Any]:
        if not self.raw_payload_hash:
            payload = self.raw or {
                "source": self.source,
                "source_id": self.source_id,
                "title": self.title,
                "url": self.url,
                "published_at": self.published_at.isoformat(),
                "updated_at": self.updated_at.isoformat() if self.updated_at else None,
                "summary": self.summary,
                "authors": self.authors,
                "metrics": self.metrics,
            }
            encoded = json.dumps(
                payload,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
                default=str,
            ).encode()
            self.raw_payload_hash = f"sha256:{hashlib.sha256(encoded).hexdigest()}"
        value = asdict(self)
        value["published_at"] = self.published_at.astimezone(UTC).isoformat()
        value["updated_at"] = (
            self.updated_at.astimezone(UTC).isoformat() if self.updated_at else None
        )
        value["discovered_at"] = (
            self.discovered_at.astimezone(UTC).isoformat() if self.discovered_at else None
        )
        value["retrieved_at"] = (
            self.retrieved_at.astimezone(UTC).isoformat() if self.retrieved_at else None
        )
        value.pop("raw", None)
        if not value["metrics_by_source"]:
            value.pop("metrics_by_source")
        # Only Zenodo versions carry it; other records keep their shape.
        if not value["version_of"]:
            value.pop("version_of")
        return value


@dataclass(slots=True)
class SourceHealth:
    source: str
    ok: bool
    item_count: int = 0
    error: str | None = None
    kind: str = "evidence"
    # How this run actually collected records ("API", "RSS", ...). Derived
    # from what ran, not a static per-source guess, since connectors like
    # arXiv fall back from API to RSS mid-run (issue #174).
    method: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class ProducerHealth:
    producer: str
    source: str
    ok: bool
    item_count: int = 0
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class AttentionObservation:
    observation_id: str
    producer: str
    source: str
    source_id: str
    title: str
    url: str
    published_at: datetime
    discovered_at: datetime
    observed_at: datetime
    summary: str = ""
    event_kind: str = "discussed"
    authors: list[str] = field(default_factory=list)
    primary_artifact_url: str | None = None
    metrics: dict[str, float] = field(default_factory=dict)
    categories: list[str] = field(default_factory=list)
    rationale: list[str] = field(default_factory=list)
    supporting_observations: list[dict[str, Any]] = field(default_factory=list)
    quality_scored: bool = False

    def to_dict(self) -> dict[str, Any]:
        value = asdict(self)
        for key in ("published_at", "discovered_at", "observed_at"):
            value[key] = getattr(self, key).astimezone(UTC).isoformat()
        return value


@dataclass(slots=True)
class RadarRun:
    generated_at: datetime
    since: datetime
    items: list[RadarItem]
    health: list[SourceHealth]
    attention: list[AttentionObservation] = field(default_factory=list)
    attention_ingest_health: list[SourceHealth] = field(default_factory=list)
    producer_health: list[ProducerHealth] = field(default_factory=list)
    discovery_state: dict[str, Any] = field(default_factory=dict)
    # Per-stage record counts (fetched → deduplicated → scored → eligible →
    # retained) so the gap between "228 found" and what ships is visible.
    selection: dict[str, Any] = field(default_factory=dict)
    # Canonical plain-text bullets for the day. Metadata proves whether they
    # came from a real OpenAI Responses call and preserves model, usage, input
    # breadth, and citations without mixing those fields into reader prose.
    daily_briefing: list[str] | None = None
    daily_briefing_metadata: dict[str, Any] = field(default_factory=dict)
    # The day's grouped Q&A, each answer carrying the statistic IDs it cites so
    # published numbers come from the registry rather than from model prose.
    # None when the Q&A did not run; it is opt-in and never blocks a snapshot.
    daily_questions: dict[str, Any] | None = None
    # The ranking signals observed for released artifacts this pass, in the
    # `benchmark_attention` shape `snapshots.validate_snapshot` enforces. None
    # when the collector is disabled, so an absent block means "not collected"
    # rather than "nothing had attention".
    benchmark_attention: dict[str, Any] | None = None


# parser_version of a hand-reviewed arXiv row from data/arxiv_backfill.yml
# (#585). The paper is first observed on its backfill day but was published
# long before, so nothing that presents a record as new today may pick it.
REVIEWED_BACKFILL_PARSER = "arxiv-backfill/1"


def is_reviewed_backfill(record: RadarItem | dict[str, Any]) -> bool:
    """Whether a record or snapshot row came from the reviewed arXiv backfill."""
    value = (
        record.get("parser_version")
        if isinstance(record, dict)
        else getattr(record, "parser_version", "")
    )
    return str(value or "").split("/", 1)[0] == REVIEWED_BACKFILL_PARSER.split("/", 1)[0]


def digest_evidence_version(item: RadarItem) -> str:
    """Stable material digest evidence, excluding collection-time and engagement metadata."""
    material = {
        "title": item.title,
        "url": item.url,
        "summary": item.summary,
        "published": item.published_at.isoformat(),
        "updated": item.updated_at.isoformat() if item.updated_at else None,
        "authors": sorted(item.authors),
        "links": sorted(item.artifact_urls),
        "tags": sorted(item.source_tags),
    }
    return hashlib.sha256(json.dumps(material, sort_keys=True).encode()).hexdigest()
