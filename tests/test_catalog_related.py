"""Tests for the unified related-benchmark system (issue #1507)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from benchmark_radar.catalog_identity import load_identity
from benchmark_radar.catalog_related import (
    RELATED_LIMIT,
    VARIANT_RELATION_LABELS,
    build_related_map,
    relation_label,
)
from benchmark_radar.catalog_shards import write_shards
from benchmark_radar.site_pages import SITE_URL, write_benchmark_pages


def _record(
    key: str,
    slug: str,
    name: str,
    *,
    source: str = "opencompass_hub",
    categories: list[str] | None = None,
    artifacts: list[dict] | None = None,
) -> dict:
    return {
        "key": key,
        "slug": slug,
        "name": name,
        "source": source,
        "categories": categories or [],
        "artifacts": artifacts or [],
        "description": {"en": f"{name} evaluates language models."},
    }


def test_reviewed_variants_preserve_metadata_and_outrank_suggestions(tmp_path: Path) -> None:
    shared_paper = [
        {"kind": "paper", "id": "arxiv:1704.04683", "url": "https://arxiv.org/abs/1704.04683"}
    ]
    records = [
        _record(
            "opencompass:516",
            "race-high",
            "RACE(High)",
            categories=["reasoning"],
            artifacts=shared_paper,
        ),
        _record(
            "opencompass:517",
            "race-middle",
            "RACE(Middle)",
            categories=["reasoning"],
            artifacts=shared_paper,
        ),
        *[
            _record(
                f"opencompass:extra-{i}",
                f"extra-bench-{i}",
                f"Extra Bench {i}",
                categories=["reasoning"],
            )
            for i in range(10)
        ],
    ]
    identity_path = tmp_path / "identity.yml"
    identity_path.write_text(
        """schema_version: 1
equivalent: []
variants:
  - of: opencompass:516
    key: opencompass:517
    relation: split_sibling
    anchors: [arxiv:1704.04683, gh:qizhex/race_ar_baselines]
    note: Two difficulty splits of RACE, not one benchmark.
    reviewed_by: ktwu01
    reviewed_at: 2026-08-18
""",
        encoding="utf-8",
    )

    identity = load_identity(records, identity_path)
    related_map = build_related_map(records, identity)

    high_related = related_map["opencompass:516"]
    assert len(high_related) == RELATED_LIMIT
    # Reviewed link leads with full review metadata intact, and is never duplicated.
    first = high_related[0]
    assert first == {
        "key": "opencompass:517",
        "slug": "race-middle",
        "name": "RACE(Middle)",
        "source": "opencompass_hub",
        "basis": "reviewed",
        "relation": "variant:split_sibling",
        "anchors": ["arxiv:1704.04683", "gh:qizhex/race_ar_baselines"],
        "note": "Two difficulty splits of RACE, not one benchmark.",
        "reviewed_by": "ktwu01",
        "reviewed_at": "2026-08-18",
    }
    assert [entry["slug"] for entry in high_related].count("race-middle") == 1
    assert all(entry["basis"] == "suggested" for entry in high_related[1:])

    # Reverse direction keeps the same review metadata under variant:of.
    middle_first = related_map["opencompass:517"][0]
    assert middle_first["slug"] == "race-high"
    assert middle_first["basis"] == "reviewed"
    assert middle_first["relation"] == "variant:of"
    assert middle_first["note"] == "Two difficulty splits of RACE, not one benchmark."
    assert middle_first["reviewed_by"] == "ktwu01"
    assert middle_first["reviewed_at"] == "2026-08-18"
    assert middle_first["anchors"] == ["arxiv:1704.04683", "gh:qizhex/race_ar_baselines"]


def test_equivalent_siblings_are_excluded_from_suggested_related(tmp_path: Path) -> None:
    shared_paper = [
        {"kind": "paper", "id": "arxiv:2009.03300", "url": "https://arxiv.org/abs/2009.03300"}
    ]
    records = [
        _record(
            "model-reports:mmlu",
            "mmlu",
            "MMLU",
            source="model_reports",
            categories=["knowledge"],
            artifacts=shared_paper,
        ),
        _record(
            "opencompass:498",
            "mmlu-2",
            "MMLU",
            source="opencompass_hub",
            categories=["knowledge"],
            artifacts=shared_paper,
        ),
        _record(
            "opencompass:999",
            "arc-challenge",
            "ARC-Challenge",
            source="opencompass_hub",
            categories=["knowledge"],
        ),
    ]
    identity_path = tmp_path / "identity.yml"
    identity_path.write_text(
        """schema_version: 1
equivalent:
  - group_id: mmlu
    basis: reviewer_asserted
    members: [model-reports:mmlu, opencompass:498]
    anchors: [arxiv:2009.03300]
    reviewed_by: ktwu01
    reviewed_at: 2026-08-20
variants: []
""",
        encoding="utf-8",
    )

    identity = load_identity(records, identity_path)
    related_map = build_related_map(records, identity)

    slugs = [entry["slug"] for entry in related_map["model-reports:mmlu"]]
    assert "mmlu-2" not in slugs
    assert slugs == ["arc-challenge"]


def test_one_benchmark_is_listed_once_across_its_sources(tmp_path: Path) -> None:
    paper = [{"kind": "paper", "url": "https://arxiv.org/abs/2403.07974"}]
    records = [
        _record("llm-stats:lcb-v6", "lcb-v6", "LCB v6", categories=["code"], artifacts=paper),
        _record("llm-stats:lcb", "lcb", "LCB", categories=["code"], artifacts=paper),
        _record("opencompass:lcb", "lcb-2", "LCB", categories=["code"], artifacts=paper),
        _record("llm-stats:evalbench", "evalbench", "EvalBench", categories=["code"]),
        _record("opencompass:evalbench", "evalbench-2", "EvalBench", categories=["code"]),
    ]
    identity_path = tmp_path / "identity.yml"
    identity_path.write_text(
        """schema_version: 1
equivalent:
  - group_id: lcb
    basis: reviewer_asserted
    members: [llm-stats:lcb, opencompass:lcb]
    anchors: [arxiv:2403.07974]
    reviewed_by: ktwu01
    reviewed_at: 2026-08-22
  - group_id: evalbench
    basis: reviewer_asserted
    members: [llm-stats:evalbench, opencompass:evalbench]
    anchors: [arxiv:2403.07975]
    reviewed_by: ktwu01
    reviewed_at: 2026-08-22
variants:
  - of: llm-stats:lcb
    key: llm-stats:lcb-v6
    relation: version_split
    reviewed_by: ktwu01
    reviewed_at: 2026-08-22
""",
        encoding="utf-8",
    )

    identity = load_identity(records, identity_path)
    related_map = build_related_map(records, identity)
    related = related_map["llm-stats:lcb-v6"]

    # The reviewed record stays, and neither it nor a suggestion brings along
    # another source's record of the same benchmark.
    assert related[0]["slug"] == "lcb"
    assert [entry["name"] for entry in related] == ["LCB", "EvalBench"]

    # The variant was reviewed for one source's record. The other source's
    # record of that benchmark lists it with the same review.
    variant = related_map["llm-stats:lcb"][0]
    assert variant["basis"] == "reviewed"
    assert variant["reviewed_by"] == "ktwu01"
    assert related_map["opencompass:lcb"][0] == variant


def test_reviewed_variants_are_never_evicted_by_suggestion_limit(tmp_path: Path) -> None:
    parent = _record("opencompass:parent", "parent-bench", "Parent Bench", categories=["coding"])
    variants = [
        _record(f"opencompass:v{i}", f"variant-{i}", f"Variant {i}", categories=["coding"])
        for i in range(RELATED_LIMIT + 2)
    ]
    records = [parent, *variants]
    variant_yaml = "\n".join(
        f"  - of: opencompass:parent\n    key: opencompass:v{i}\n    relation: split_sibling"
        for i in range(RELATED_LIMIT + 2)
    )
    identity_path = tmp_path / "identity.yml"
    identity_path.write_text(
        f"schema_version: 1\nequivalent: []\nvariants:\n{variant_yaml}\n",
        encoding="utf-8",
    )

    identity = load_identity(records, identity_path)
    related = build_related_map(records, identity)["opencompass:parent"]
    assert len(related) == RELATED_LIMIT + 2
    assert all(entry["basis"] == "reviewed" for entry in related)


def test_shards_and_static_pages_share_one_related_presentation(tmp_path: Path) -> None:
    records = [
        _record("opencompass:1206", "mmbench", "MMBench", categories=["multimodal"]),
        _record(
            "llm-stats:mmbench-v1.1",
            "mmbench-v1-1",
            "MMBench-v1.1",
            source="llm_stats",
            categories=["multimodal"],
        ),
        _record("opencompass:2000", "mmstar", "MMStar", categories=["multimodal"]),
    ]
    identity_path = tmp_path / "identity.yml"
    identity_path.write_text(
        """schema_version: 1
equivalent: []
variants:
  - of: opencompass:1206
    key: llm-stats:mmbench-v1.1
    relation: version_refinement
    note: MMBench-v1.1 <rebalanced> revision of MMBench.
    reviewed_by: ktwu01
    reviewed_at: 2026-08-22
""",
        encoding="utf-8",
    )

    identity = load_identity(records, identity_path)
    shard_dir = tmp_path / "shards"
    write_shards(records, identity=identity, series=[], observations=[], output_dir=shard_dir)

    shard = json.loads((shard_dir / "mmbench.json").read_text(encoding="utf-8"))
    assert [entry["slug"] for entry in shard["related"]] == ["mmbench-v1-1", "mmstar"]
    assert shard["related"][0]["basis"] == "reviewed"
    assert shard["related"][1]["basis"] == "suggested"

    pages_dir = tmp_path / "pages"
    write_benchmark_pages(shard_dir, pages_dir)
    page = (pages_dir / "mmbench" / "index.html").read_text(encoding="utf-8")

    # Reviewed variant renders before automatic suggestions, with attribution,
    # escaped note, and no duplicate link (without pinning heading/class copy).
    pos_variant = page.index(f'href="{SITE_URL}/benchmarks/mmbench-v1-1/"')
    pos_suggested = page.index(f'href="{SITE_URL}/benchmarks/mmstar/"')
    assert pos_variant < pos_suggested
    assert "ktwu01" in page
    assert "2026-08-22" in page
    assert "MMBench-v1.1 &lt;rebalanced&gt; revision of MMBench." in page
    assert "<rebalanced>" not in page
    assert page.count(f'href="{SITE_URL}/benchmarks/mmbench-v1-1/"') == 1


def test_a_malformed_artifact_link_does_not_stop_the_shards(tmp_path: Path) -> None:
    broken = {"kind": "website", "url": "https://[broken/path"}
    paper = {"kind": "paper", "url": "https://arxiv.org/abs/1704.04683"}
    records = [
        _record("opencompass:1", "alpha", "Alpha", artifacts=[broken, paper]),
        _record("opencompass:2", "beta", "Beta", artifacts=[broken, paper]),
        _record("opencompass:3", "gamma", "Gamma", artifacts=[broken]),
    ]
    identity_path = tmp_path / "identity.yml"
    identity_path.write_text("schema_version: 1\nequivalent: []\nvariants: []\n", encoding="utf-8")
    identity = load_identity(records, identity_path)
    shard_dir = tmp_path / "shards"
    write_shards(records, identity=identity, series=[], observations=[], output_dir=shard_dir)

    related = {
        path.stem: [entry["slug"] for entry in json.loads(path.read_text("utf-8"))["related"]]
        for path in shard_dir.glob("*.json")
    }
    assert related == {"alpha": ["beta"], "beta": ["alpha"], "gamma": []}


def test_relation_labels_cover_every_variant_type() -> None:
    relations = (
        "variant:split_sibling",
        "variant:framework_sibling",
        "variant:introduced_in",
        "variant:version_refinement",
        "variant:auto_judge_harness",
        "variant:version_split",
        "variant:of",
        "variant:related",
        "shared_artifact",
        "shared_category",
    )
    for relation in relations:
        label = relation_label(relation)
        assert isinstance(label, str) and label.strip()
        assert "variant:" not in label
        assert "_" not in label


def test_dashboard_and_static_pages_use_the_same_relation_labels() -> None:
    script = Path("site/assets/app.js").read_text(encoding="utf-8")
    dashboard = dict(re.findall(r'"(variant:\w+)": t\("([^"]+)"\)', script))
    assert dashboard == VARIANT_RELATION_LABELS


@pytest.mark.parametrize("of, key", [("harness", "suite"), ("suite", "harness")])
def test_a_harness_and_its_benchmark_are_not_swapped(tmp_path: Path, of: str, key: str) -> None:
    # identity.yml lists Arena-Hard-Auto, the harness, as `of`. A label naming
    # only the harness called Arena Hard, the benchmark, a harness.
    records = [
        _record("opencompass:harness", "harness", "Judge"),
        _record("opencompass:suite", "suite", "Suite"),
    ]
    identity_path = tmp_path / "identity.yml"
    identity_path.write_text(
        f"""schema_version: 1
equivalent: []
variants:
  - of: opencompass:{of}
    key: opencompass:{key}
    relation: auto_judge_harness
""",
        encoding="utf-8",
    )
    identity = load_identity(records, identity_path)
    shard_dir, pages_dir = tmp_path / "shards", tmp_path / "pages"
    write_shards(records, identity=identity, series=[], observations=[], output_dir=shard_dir)
    write_benchmark_pages(shard_dir, pages_dir)

    def label_on(slug: str) -> str:
        page = (pages_dir / slug / "index.html").read_text(encoding="utf-8")
        return re.search(r'<li class="related-reviewed">.*?<span[^>]*>(.*?)</span>', page).group(1)

    for slug in (of, key):
        label = label_on(slug)
        assert ("harness" in label) == ("benchmark" in label), (
            f"{slug} page names one role: {label}"
        )


def test_trace_reports_stale_shard_related_links(tmp_path: Path) -> None:
    from test_query_surfaces import _add_claire_record, _catalog, _identity_rules, _trace_stages

    from benchmark_radar.query import QueryService

    paths = _catalog(tmp_path)
    key = "claire-radar:agent-workbench"
    _identity_rules(tmp_path)
    added = _add_claire_record(paths, tmp_path, siblings=[])

    # Overwrite shard with an empty related list while a peer shares its category.
    shard_path = paths.shards / f"{added['slug']}.json"
    shard = json.loads(shard_path.read_text(encoding="utf-8"))
    assert shard["related"], "fixture shard should start with a suggested peer"
    shard["related"] = []
    shard_path.write_text(json.dumps(shard), encoding="utf-8")

    payload = QueryService(paths).trace(key)
    enrichment = _trace_stages(payload)["enrichment"]
    assert enrichment["output"]["related"] == []
    assert any(change["field"] == "related" for change in enrichment["changes"])
