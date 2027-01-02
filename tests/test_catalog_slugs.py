"""Tests for deterministic write-once SEO benchmark slugs (#1537)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from benchmark_radar.bfe import load_bfe, site_payload
from benchmark_radar.catalog import CatalogError
from benchmark_radar.catalog_slugs import (
    DEFAULT_SLUGS_PATH,
    MAX_SLUG_LENGTH,
    RESERVED_SLUGS,
    apply_benchmark_slugs,
    benchmark_slug,
    load_benchmark_slugs,
    resolve_benchmark_slugs,
    write_benchmark_slugs,
)


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("TCS-BENCH", "tcs-bench"),
        ("GPQA Diamond", "gpqa-diamond"),
        ("SWE_bench_Verified", "swe-bench-verified"),
        ("τ-bench", "tau-bench"),
        ("τ²-Bench Telecom", "tau2-bench-telecom"),
        ("τ³-Banking", "tau3-banking"),
        ("Φ-Bench", "phi-bench"),
        ("π-SUB", "pi-sub"),
        (r"M$^3$R-Bench", "m3r-bench"),
        (r"$\tau$-Rec", "tau-rec"),
        ("LëtzCross", "letzcross"),
        ("Humanity's Last Exam", "humanitys-last-exam"),
        ("Humanity’s Last Exam", "humanitys-last-exam"),
        ("HumanEval+", "humaneval-plus"),
        ("WMT24++", "wmt24-plus-plus"),
        ("OJBench (C++)", "ojbench-c-plus-plus"),
        ("X+Slides", "x-plus-slides"),
        ("MBPP ++ base version", "mbpp-plus-plus-base-version"),
        ("V*", "v-star"),
        ("Translation en→Set1 COMET22", "translation-en-to-set1-comet22"),
        ("AIME 2025", "aime-2025"),
        ("Terminal-Bench 2.0", "terminal-bench-2-0"),
        # Paper subtitles (>= 5 words after ": ") are dropped; short split qualifiers stay.
        (
            "SWE-bench: Can Language Models Resolve Real-World GitHub Issues?",
            "swe-bench",
        ),
        (
            "τ^τ-Bench: An Environment for End-To-End, Realistic Agent Construction",
            "tau-tau-bench",
        ),
        ("OpenAI-MRCR: 2 needle 128k", "openai-mrcr-2-needle-128k"),
        ("Election: issue-contingent bias benchmark", "election-issue-contingent-bias-benchmark"),
        # Reserved route names get disambiguated instead of colliding with site paths.
        ("Index", "index-benchmark"),
        ("Search", "search-benchmark"),
        ("Models", "models-benchmark"),
    ],
)
def test_benchmark_slug_rules(name: str, expected: str) -> None:
    assert benchmark_slug(name) == expected


def test_benchmark_slug_caps_length_at_hyphen_boundary() -> None:
    name = (
        "Explanation Stability of Test-Time Adaptation in Computational Pathology "
        "Across Multiple Clinical Centers"
    )
    slug = benchmark_slug(name)
    assert len(slug) <= MAX_SLUG_LENGTH
    assert slug == "explanation-stability-of-test-time-adaptation-in"


def test_persisted_slug_is_immutable_across_title_change_and_earlier_arrival() -> None:
    """#1537 review invariant: a new record with an earlier date/arXiv id never steals a slug."""
    persisted = {"source:existing": "alpha-bench"}
    records = [
        {
            "key": "source:existing",
            "name": "Alpha-Bench Renamed Totally Different",
            "released": "2026-08-01",
            "artifacts": [],
        },
        {
            "key": "source:earlier-arxiv",
            "name": "Alpha-Bench",
            "released": "2024-01-01",
            "artifacts": [{"kind": "paper", "url": "https://arxiv.org/abs/2401.00001"}],
        },
    ]
    resolved = resolve_benchmark_slugs(records, persisted)
    assert resolved["source:existing"] == "alpha-bench"
    assert resolved["source:earlier-arxiv"] == "alpha-bench-2"


def test_retired_key_keeps_its_slug_reserved() -> None:
    """Removing a benchmark from a crawl must not let a later homonym take over its URL."""
    persisted = {"source:retired": "omega-bench"}
    records = [{"key": "source:newcomer", "name": "Omega-Bench", "artifacts": []}]
    resolved = resolve_benchmark_slugs(records, persisted)
    assert resolved["source:newcomer"] == "omega-bench-2"


def test_a_new_record_does_not_take_an_old_address_that_forwards_elsewhere() -> None:
    """#1871: a live slug wins over a redirect, so it would move saved links."""
    records = [{"key": "huggingface-hub-stats:cais/hle", "name": "hle", "artifacts": []}]
    resolved = resolve_benchmark_slugs(records, {}, reserved=["hle"])
    assert resolved["huggingface-hub-stats:cais/hle"] == "hle-2"


def test_migration_ordering_prefers_paper_then_earliest_and_protects_natural_numbered_slugs() -> (
    None
):
    records = [
        {
            "key": "llm-stats:arc-agi",
            "name": "ARC-AGI",
            "released": "2019-11-05",
            "artifacts": [],
        },
        {
            "key": "model-reports:arc_agi",
            "name": "ARC-AGI",
            "released": "2019-11-05",
            "artifacts": [{"kind": "paper", "url": "https://arxiv.org/abs/1911.01547"}],
        },
        {
            "key": "model-reports:arc_agi_2",
            "name": "ARC-AGI-2",
            "released": "2025-03-24",
            "artifacts": [],
        },
    ]
    resolved = resolve_benchmark_slugs(records, {})
    assert resolved["model-reports:arc_agi"] == "arc-agi"
    assert resolved["model-reports:arc_agi_2"] == "arc-agi-2"
    assert resolved["llm-stats:arc-agi"] == "arc-agi-3"


def test_load_benchmark_slugs_rejects_duplicates_and_unsafe_values(tmp_path: Path) -> None:
    dup = tmp_path / "dup.yml"
    dup.write_text("schema_version: 1\nbenchmarks:\n  a: foo\n  b: foo\n", encoding="utf-8")
    with pytest.raises(CatalogError, match="duplicate slug"):
        load_benchmark_slugs(dup)

    unsafe = tmp_path / "unsafe.yml"
    unsafe.write_text("schema_version: 1\nbenchmarks:\n  a: ../escape\n", encoding="utf-8")
    with pytest.raises(CatalogError, match="unsafe benchmark slug"):
        load_benchmark_slugs(unsafe)

    reserved = tmp_path / "reserved.yml"
    reserved.write_text("schema_version: 1\nbenchmarks:\n  a: sitemap\n", encoding="utf-8")
    with pytest.raises(CatalogError, match="reserved route word"):
        load_benchmark_slugs(reserved)


def test_write_and_apply_benchmark_slugs_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "benchmark_slugs.yml"
    write_benchmark_slugs({"b:2": "beta-bench", "a:1": "alpha-bench"}, path)
    loaded = load_benchmark_slugs(path)
    assert loaded == {"a:1": "alpha-bench", "b:2": "beta-bench"}
    applied = apply_benchmark_slugs(
        [{"key": "a:1", "slug": "old-a"}, {"key": "b:2", "slug": "old-b"}],
        loaded,
    )
    assert [row["slug"] for row in applied] == ["alpha-bench", "beta-bench"]


def test_committed_registry_and_catalog_have_clean_unique_slugs() -> None:
    registry = load_benchmark_slugs(DEFAULT_SLUGS_PATH)
    assert registry["arxiv:2608.09538"] == "tcs-bench"
    assert registry["model-reports:arc_agi_2"] == "arc-agi-2"

    index_path = Path("site/data/benchmark-index.json")
    if not index_path.exists():
        pytest.skip("benchmark-index.json not built")
    index = json.loads(index_path.read_text(encoding="utf-8"))["benchmarks"]
    opaque_prefixes = (
        "claire-radar-",
        "llm-stats-",
        "opencompass-",
        "artificial-analysis-",
        "benchmark-saturation-",
    )
    slugs = [row["slug"] for row in index]
    assert len(slugs) == len(set(slugs))
    for row in index:
        slug = row["slug"]
        if row["key"] in registry:
            assert registry[row["key"]] == slug
        assert len(slug) <= MAX_SLUG_LENGTH
        assert "_" not in slug
        assert slug not in RESERVED_SLUGS
        assert not slug.startswith(opaque_prefixes), (
            f"opaque slug left behind: {row['key']} -> {slug}"
        )


def test_swe_guide_and_bfe_links_resolve_to_published_shards() -> None:
    shard_dir = Path("site/data/benchmarks")
    index_path = Path("site/data/benchmark-index.json")
    if not shard_dir.is_dir() or not index_path.is_file():
        pytest.skip("catalog shards not built")

    swe_html = Path("src/benchmark_radar/pages/guides/swe.html").read_text(encoding="utf-8")
    swe_slugs = sorted(set(re.findall(r"/benchmarks/([a-z0-9_-]+)/", swe_html)))
    assert swe_slugs
    missing_swe = [slug for slug in swe_slugs if not (shard_dir / f"{slug}.json").is_file()]
    assert missing_swe == []

    index = json.loads(index_path.read_text(encoding="utf-8"))["benchmarks"]
    report_slugs = {
        row["key"].removeprefix("model-reports:"): row["slug"]
        for row in index
        if row["key"].startswith("model-reports:")
    }
    payload = site_payload(
        load_bfe(),
        lambda slug: (shard_dir / f"{slug}.json").is_file(),
        slug_for=lambda bid: report_slugs.get(bid, bid),
    )
    linked = [row["page"] for row in payload["benchmarks"] if row["page"]]
    assert len(linked) == len(payload["benchmarks"])
    for page in linked:
        slug = page.removeprefix("/benchmarks/").rstrip("/")
        assert (shard_dir / f"{slug}.json").is_file()


def test_former_slugs_come_from_the_frozen_map_and_former_keys():
    # Issue #1106: the page a record had before #1537 (frozen map, by key) and
    # before #1589 (its former key) are its former slugs; each forwards to it.
    from benchmark_radar.catalog_slugs import apply_benchmark_slugs, legacy_benchmark_slugs

    legacy = {"opencompass:498": "opencompass-498-mmlu", "arxiv:2610.07423": "arxiv-2610-07423"}
    records = apply_benchmark_slugs(
        [
            {"key": "opencompass:498"},
            {"key": "arxiv:2610.07423", "former_keys": ["claire-radar:2610.07423"]},
            {"key": "model-reports:gpqa"},
            {"key": "llm-stats:gpqa"},
        ],
        {
            "opencompass:498": "mmlu",
            "arxiv:2610.07423": "2d-fet-bench",
            "model-reports:gpqa": "gpqa",
            "llm-stats:gpqa": "gpqa-2",
        },
        {**legacy, "llm-stats:gpqa": "gpqa", "model-reports:gpqa": "gpqa"},
    )
    assert records[0]["former_slugs"] == ["opencompass-498-mmlu"]
    assert records[1]["former_slugs"] == ["arxiv-2610-07423", "claire-radar-2610-07423"]
    assert "former_slugs" not in records[2]  # its slug did not change
    # llm-stats:gpqa's old slug is now model-reports:gpqa's live page: left alone.
    assert legacy_benchmark_slugs(records) == {
        "opencompass-498-mmlu": "opencompass:498",
        "arxiv-2610-07423": "arxiv:2610.07423",
        "claire-radar-2610-07423": "arxiv:2610.07423",
    }


def test_the_legacy_map_names_only_keys_whose_slug_changed():
    from benchmark_radar.catalog_slugs import load_benchmark_slugs, load_legacy_benchmark_slugs

    legacy = load_legacy_benchmark_slugs()
    current = load_benchmark_slugs()
    assert legacy and all(current.get(key) != slug for key, slug in legacy.items())
    assert legacy["opencompass:498"] == "opencompass-498-mmlu"
