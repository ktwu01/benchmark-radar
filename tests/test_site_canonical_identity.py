"""Reviewed equivalent pages share one canonical URL (issue #1105)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from test_site_pages import _generated_pages, _page_text, _shard

from benchmark_radar.feed import SITE_URL
from benchmark_radar.site_pages import benchmark_page_urls


def _siblings(shard: dict, *pairs: tuple[dict, str]) -> dict:
    shard["siblings"] = [
        {
            "key": other["record"]["key"],
            "slug": other["record"]["slug"],
            "name": other["record"]["name"],
            "source": other["record"]["source"],
            "relation": relation,
        }
        for other, relation in pairs
    ]
    return shard


def test_reviewed_equivalent_pages_share_one_canonical_and_sitemap_entry(tmp_path):
    # Issue #1105: pages a reviewer marked `equivalent` point search engines
    # at one primary, which lists every source record; pages that only share
    # a name, or are `variant`s, stay their own canonical.
    plain = _shard("mmlu", "MMLU", source="opencompass_hub")
    suffixed = _shard("mmlu-4", "MMLU", source="llm_stats")
    third = _shard("mmlu-3", "MMLU", source="artificial_analysis")
    variant = _shard("mmlu-pro", "MMLU-Pro", source="llm_stats")
    same_name = _shard("mmlu-2", "MMLU", source="model_reports")
    _siblings(plain, (suffixed, "equivalent"), (third, "equivalent"), (variant, "variant"))
    _siblings(suffixed, (plain, "equivalent"))
    _siblings(third, (plain, "equivalent"))
    _siblings(variant, (plain, "variant"))
    output = _generated_pages(tmp_path, plain, suffixed, third, variant, same_name)

    def canonical(slug: str) -> str:
        return re.search(r'rel="canonical" href="([^"]+)"', _page_text(output, slug)).group(1)

    primary = f"{SITE_URL}/benchmarks/mmlu/"
    assert canonical("mmlu") == canonical("mmlu-4") == canonical("mmlu-3") == primary
    assert f'<meta property="og:url" content="{primary}">' in _page_text(output, "mmlu-4")
    assert canonical("mmlu-pro") == f"{SITE_URL}/benchmarks/mmlu-pro/"
    assert canonical("mmlu-2") == f"{SITE_URL}/benchmarks/mmlu-2/"

    urls = benchmark_page_urls(tmp_path / "shards")
    assert primary in urls and f"{SITE_URL}/benchmarks/mmlu-2/" in urls
    assert f"{SITE_URL}/benchmarks/mmlu-4/" not in urls
    assert f"{SITE_URL}/benchmarks/mmlu-3/" not in urls

    # Found by its markup, not its heading, so rewording the heading breaks
    # nothing here; what is checked is which records the section lists.
    def reported_by(slug: str) -> list[str] | None:
        section = re.search(
            r'<section class="reported-by">(.*?)</section>', _page_text(output, slug), re.S
        )
        return section and re.findall(r'href="/benchmarks/([^"/]+)/"', section.group(1))

    assert sorted(reported_by("mmlu")) == ["mmlu", "mmlu-3", "mmlu-4"]
    assert reported_by("mmlu-4") is None
    assert reported_by("mmlu-pro") is None


def test_published_catalog_has_one_sitemap_url_per_reviewed_group():
    # Issue #1105, item 5, over the catalog normalize-catalog wrote.
    shard_dir = Path("site/data/benchmarks")
    if not any(shard_dir.glob("*.json")):
        pytest.skip("run `benchmark-radar normalize-catalog` first")
    from benchmark_radar.site_pages import _load_shard, identity_primaries

    loaded = [_load_shard(path) for path in sorted(shard_dir.glob("*.json"))]
    urls = set(benchmark_page_urls(shard_dir))
    groups = identity_primaries(loaded)
    assert groups
    for primary, members in groups.items():
        assert [m for m in members if f"{SITE_URL}/benchmarks/{m}/" in urls] == [primary]
