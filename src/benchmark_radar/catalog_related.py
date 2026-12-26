"""Unified benchmark-to-benchmark relations: reviewed variants plus automatic suggestions (#1507).

Previously, related benchmarks lived in two disconnected mechanisms:
1. Hand-reviewed `variants` in ``data/catalog/identity.yml`` (cross-linked in
   ``shard["siblings"]`` without their review metadata and invisible to static
   benchmark pages' ``_related_section``).
2. Automatic neighbour ranking inside ``site_pages.py`` (invisible to shards,
   ``QueryService``, and the dashboard detail panel).

This module is the single source of truth for benchmark-to-benchmark relations
across shards, static benchmark pages, ``QueryService``, and the dashboard UI:

- **Reviewed layer first (``basis: "reviewed"``):** every ``variant:*`` link
  declared in ``data/catalog/identity.yml`` survives with its review metadata
  (``anchors``, ``note``, ``reviewed_by``, ``reviewed_at``) intact and always
  takes precedence over automatic suggestions. Reviewed entries are never
  evicted by ``RELATED_LIMIT``. A variant reviewed for one source's record of a
  benchmark is also listed on its reviewed ``equivalent`` records.
- **Automatic suggestion layer (``basis: "suggested"``):** fills remaining
  slots up to ``RELATED_LIMIT`` by shared non-monorepo artifacts first, then
  inverse-frequency topical category overlap, with a stable SHA-256 tie-break
  so links spread evenly across large categories (#673). Self-links, reviewed
  variants (already listed first), and reviewed ``equivalent`` siblings (the
  same benchmark, shown separately in "Reported by") are excluded from
  suggestions, and so is another source's record of a benchmark already in the
  list, so nothing duplicates.

BFE design decision (#1507): ``data/bfe/`` is a frozen, paper-sourced label
table (210 benchmarks at v0.18.0, model-labelled and not human-audited, joined
only by exact ``model-reports:<id>`` key). BFE stays on the catalog page's
unified related-benchmark system rather than maintaining a separate relation
file or feeding un-audited BFE levels into automatic similarity ranking.
"""

from __future__ import annotations

import hashlib
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

from .catalog_identity import IdentityIndex

RELATED_LIMIT = 8

# Artifact kinds eligible for shared-artifact neighbour suggestions.
_ARTIFACT_KINDS = ("paper", "repo", "dataset", "website")

# Tags that describe a record's status rather than what it tests. Two pages that
# are both "Unsupported" in OpenCompass share nothing a reader came looking for.
# "uncategorized" is the placeholder domain of not-yet-curated model-card imports
# (#1506): it is never printed as a label, and sharing it makes no two pages related.
NON_TOPICAL_CATEGORIES = frozenset(
    {
        "uncategorized",
        "Unsupported",
        "不支持",
        "Open-Source",
        "开源收录",
        "Official",
        "官方自建",
        "Co-Built",
        "合作共建",
        "Supported",
        "支持",
    }
)

# Repository URLs that host multiple distinct benchmark projects. Sharing a
# container monorepo does not indicate that two benchmarks are related.
CONTAINER_MONOREPOS = frozenset(
    {
        "https://github.com/google-research/google-research",
    }
)

VARIANT_RELATION_LABELS: dict[str, str] = {
    "variant:split_sibling": "related split",
    "variant:framework_sibling": "same framework",
    "variant:introduced_in": "introduced in the same paper",
    "variant:version_refinement": "revised version",
    # Names both roles: identity.yml may list either one as `of`.
    "variant:auto_judge_harness": "benchmark and its harness",
    "variant:version_split": "release window",
    "variant:of": "related variant",
    "variant:related": "related benchmark",
}

SUGGESTED_RELATION_LABELS: dict[str, str] = {
    "shared_artifact": "shared resource",
    "shared_category": "same category",
}


def relation_label(relation: str) -> str:
    """Human-readable label for a reviewed variant or automatic suggestion relation."""
    if relation in VARIANT_RELATION_LABELS:
        return VARIANT_RELATION_LABELS[relation]
    if relation in SUGGESTED_RELATION_LABELS:
        return SUGGESTED_RELATION_LABELS[relation]
    clean = relation.removeprefix("variant:")
    return clean.replace("_", " ")


def tie_break(slug: str, other: str) -> str:
    """A stable per-page order among equally related neighbours (#673).

    Sorting ties by name made every page in a category link to the same
    alphabetical head, so a few hundred pages took every link and over 90% of
    pages had none. A digest of the pair is reproducible across builds yet
    spreads equal candidates evenly.
    """
    return hashlib.sha256(f"{slug}\x00{other}".encode()).hexdigest()


def http_url(value: Any) -> str | None:
    """The link when it is a well-formed http(s) URL, else None."""
    if not isinstance(value, str) or not value.strip():
        return None
    clean = value.strip()
    try:
        parsed = urlsplit(clean)
    except ValueError:
        return None
    return clean if parsed.scheme in {"http", "https"} and parsed.netloc else None


def _artifact_urls(record: dict[str, Any]) -> list[str]:
    """Deduplicated http/https artifact URLs on a record, excluding container monorepos."""
    urls: list[str] = []
    seen: set[str] = set()
    for kind in _ARTIFACT_KINDS:
        for artifact in record.get("artifacts") or []:
            if not isinstance(artifact, dict) or artifact.get("kind") != kind:
                continue
            url = http_url(artifact.get("url"))
            if not url or url in seen or url in CONTAINER_MONOREPOS:
                continue
            seen.add(url)
            urls.append(url)
    return urls


def topical_categories(record: dict[str, Any]) -> list[str]:
    return sorted(
        {
            str(item)
            for item in (record.get("categories") or [])
            if str(item) and str(item) not in NON_TOPICAL_CATEGORIES
        }
    )


def _record_descriptor(record: dict[str, Any]) -> dict[str, str]:
    return {
        "key": str(record.get("key") or ""),
        "slug": str(record.get("slug") or ""),
        "name": str(record.get("name") or record.get("slug") or ""),
        "source": str(record.get("source") or ""),
    }


@dataclass(frozen=True)
class RelatedIndex:
    """Pre-indexed artifact and topical-category inverted maps for suggestion ranking."""

    by_category: dict[str, tuple[dict[str, str], ...]] = field(default_factory=dict)
    by_artifact: dict[str, tuple[dict[str, str], ...]] = field(default_factory=dict)
    # slug -> its reviewed siblings, for the records that have any.
    siblings: dict[str, tuple[dict[str, Any], ...]] = field(default_factory=dict)

    def equivalents(self, slug: str) -> set[str]:
        """The other records reviewed as the same benchmark."""
        return {
            str(sibling["slug"])
            for sibling in self.siblings.get(slug, ())
            if sibling.get("relation") == "equivalent" and sibling.get("slug")
        }


def build_related_index(
    records: Iterable[dict[str, Any]],
    siblings_by_key: Mapping[str, Iterable[dict[str, Any]]],
) -> RelatedIndex:
    """Build the suggestion index in one pass over catalog records."""
    siblings: dict[str, tuple[dict[str, Any], ...]] = {}
    by_category: dict[str, list[dict[str, str]]] = defaultdict(list)
    by_artifact: dict[str, list[dict[str, str]]] = defaultdict(list)
    for record in records:
        slug = record.get("slug")
        name = record.get("name")
        if not isinstance(slug, str) or not slug or not isinstance(name, str) or not name.strip():
            continue
        desc = _record_descriptor(record)
        if own := tuple(siblings_by_key.get(desc["key"], ())):
            siblings[slug] = own
        for category in topical_categories(record):
            by_category[category].append(desc)
        for url in _artifact_urls(record):
            by_artifact[url].append(desc)
    return RelatedIndex(
        by_category={category: tuple(members) for category, members in by_category.items()},
        by_artifact={
            url: tuple(members) for url, members in by_artifact.items() if len(members) > 1
        },
        siblings=siblings,
    )


def _reviewed_entry(sibling: dict[str, Any]) -> dict[str, Any]:
    """Promote a reviewed ``variant:*`` sibling into a unified related-benchmark entry."""
    entry: dict[str, Any] = {
        "key": str(sibling.get("key") or ""),
        "slug": str(sibling.get("slug") or ""),
        "name": str(sibling.get("name") or sibling.get("slug") or ""),
        "source": str(sibling.get("source") or ""),
        "basis": "reviewed",
        "relation": str(sibling.get("relation") or "variant:related"),
    }
    if sibling.get("anchors"):
        entry["anchors"] = [str(anchor) for anchor in sibling["anchors"]]
    if sibling.get("note"):
        entry["note"] = str(sibling["note"])
    if sibling.get("reviewed_by"):
        entry["reviewed_by"] = str(sibling["reviewed_by"])
    if sibling.get("reviewed_at"):
        entry["reviewed_at"] = str(sibling["reviewed_at"])
    return entry


def related_for_record(
    record: dict[str, Any],
    siblings: Iterable[dict[str, Any]],
    index: RelatedIndex,
    *,
    limit: int = RELATED_LIMIT,
) -> list[dict[str, Any]]:
    """Resolve one record's unified related benchmarks: reviewed first, then suggestions."""
    slug = str(record.get("slug") or "")
    own = [sibling for sibling in siblings if isinstance(sibling, dict)]
    # The same benchmark from another source is shown in "Reported by", not
    # suggested as a different related benchmark.
    same = [
        str(sibling["slug"])
        for sibling in own
        if sibling.get("relation") == "equivalent" and sibling.get("slug")
    ]
    # What was reviewed for another source's record holds for this benchmark.
    inherited = [sibling for other in same for sibling in index.siblings.get(other, ())]
    listed: set[str] = {slug, *same}
    reviewed: list[dict[str, Any]] = []
    for sibling in [*own, *inherited]:
        other = str(sibling.get("slug") or "")
        if not other or other in listed:
            continue
        if str(sibling.get("relation") or "").startswith("variant:"):
            reviewed.append(_reviewed_entry(sibling))
            listed |= {other, *index.equivalents(other)}

    remaining = max(0, limit - len(reviewed))
    if remaining == 0:
        return reviewed

    shared_artifacts: dict[str, int] = defaultdict(int)
    descriptors: dict[str, dict[str, str]] = {}
    for url in _artifact_urls(record):
        for desc in index.by_artifact.get(url, ()):
            other = desc["slug"]
            if other in listed:
                continue
            shared_artifacts[other] += 1
            descriptors[other] = desc

    overlap: dict[str, float] = defaultdict(float)
    for category in topical_categories(record):
        members = index.by_category.get(category, ())
        if not members:
            continue
        weight = 1.0 / len(members)
        for desc in members:
            other = desc["slug"]
            if other in listed:
                continue
            overlap[other] += weight
            descriptors[other] = desc

    if not descriptors:
        return reviewed

    ranked = sorted(
        descriptors,
        key=lambda other: (
            -shared_artifacts.get(other, 0),
            -overlap.get(other, 0.0),
            tie_break(slug, other),
        ),
    )
    suggested: list[dict[str, Any]] = []
    for other in ranked:
        if len(suggested) == remaining:
            break
        if other in listed:
            continue
        # The best-ranked record of a benchmark stands for its other sources.
        listed |= index.equivalents(other)
        desc = descriptors[other]
        relation = "shared_artifact" if shared_artifacts.get(other, 0) > 0 else "shared_category"
        suggested.append(
            {
                "key": desc["key"],
                "slug": desc["slug"],
                "name": desc["name"],
                "source": desc["source"],
                "basis": "suggested",
                "relation": relation,
            }
        )
    return reviewed + suggested


def build_related_map(
    records: list[dict[str, Any]],
    identity: IdentityIndex,
    *,
    limit: int = RELATED_LIMIT,
) -> dict[str, list[dict[str, Any]]]:
    """Compute the unified related-benchmark list for every catalog record."""
    index = build_related_index(records, identity.siblings_by_key)
    return {
        record["key"]: related_for_record(
            record,
            identity.siblings_for(record["key"]),
            index,
            limit=limit,
        )
        for record in records
    }
