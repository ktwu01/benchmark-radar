"""The generated /fusion/ section carries shared chrome, EN+ZH content, and audited evidence."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from benchmark_radar.feed import SITE_URL
from benchmark_radar.site_fusion import FUSION_PATH, write_fusion

DASHBOARD = Path("site/index.html")
APP_JS = Path("site/assets/app.js")


def _site(tmp_path: Path) -> Path:
    site = tmp_path / "site"
    (site / "assets").mkdir(parents=True)
    (site / "index.html").write_text(DASHBOARD.read_text(encoding="utf-8"), encoding="utf-8")
    (site / "assets" / "app.js").write_text(APP_JS.read_text(encoding="utf-8"), encoding="utf-8")
    return site


@pytest.fixture
def fusion(tmp_path: Path) -> str:
    result = write_fusion(_site(tmp_path))
    assert result["paths"] == [FUSION_PATH]
    return Path(result["file"]).read_text(encoding="utf-8")


def test_fusion_carries_shared_chrome_canonical_and_single_h1(fusion: str):
    assert '<nav class="view-nav"' in fusion
    assert "<footer" in fusion
    assert f'<link rel="canonical" href="{SITE_URL}/fusion/">' in fusion
    assert fusion.count("<h1") == 1
    assert '<link rel="stylesheet" href="/assets/fusion.css">' in fusion
    assert Path("site/assets/fusion.css").is_file()


def test_fusion_marks_its_own_nav_entry_active(fusion: str):
    active = set(re.findall(r'<a class="nav-active"[^>]*href="([^"]+)"', fusion))
    assert active == {"/fusion/"}
    header = re.search(r'<nav class="view-nav".*?</nav>', fusion, re.S).group(0)
    assert 'aria-current="page" href="/fusion/"' in header


def test_nav_change_on_dashboard_reaches_fusion(tmp_path: Path):
    site = _site(tmp_path)
    dashboard = (site / "index.html").read_text(encoding="utf-8")
    marker = '<a href="/nav-probe/">Probe</a>'
    anchor = '<a href="/fusion/" data-i18n="Fusion">'
    changed = dashboard.replace(anchor, marker + anchor, 1)
    assert changed != dashboard
    (site / "index.html").write_text(changed, encoding="utf-8")
    assert marker in Path(write_fusion(site)["file"]).read_text(encoding="utf-8")


def test_fusion_ships_bilingual_en_zh_with_matching_audited_numbers(fusion: str):
    assert 'data-lang-content="en"' in fusion
    assert 'data-lang-content="zh" lang="zh-Hans" hidden' in fusion
    chrome_i18n_match = re.search(
        r'<script type="application/json" id="chrome-i18n">(.*?)</script>', fusion, re.S
    )
    assert chrome_i18n_match is not None
    chrome_i18n = json.loads(chrome_i18n_match.group(1))
    assert chrome_i18n.get("Fusion") == "融合"

    en_block = fusion.split('data-lang-content="en"', 1)[1].split('data-lang-content="zh"', 1)[0]
    zh_block = fusion.split('data-lang-content="zh"', 1)[1]
    # Core audited numbers must match identically across EN and ZH.
    for number in (
        "+0.0423",
        "+0.1769",
        "0.0181",
        "70.8%",
        "21.2%",
        "10.8%",
        "28.6%",
        "0.0%",
        "0.8566",
        "0.8415",
        "58.8%",
        "0.0315",
        "0.0612",
        "0.900",
        "0.876",
        "0.062",
        "+0.572",
        "+0.489",
        "0.0467",
        "0.0469",
        "25.6%",
    ):
        assert number in en_block, f"missing {number} in EN"
        assert number in zh_block, f"missing {number} in ZH"


def test_fusion_publishes_inline_charts_limits_and_only_public_sources(fusion: str):
    assert fusion.count('<svg class="fusion-svg"') == 4  # 2 charts x (EN + ZH)
    assert 'class="fusion-limits"' in fusion
    assert "vendor-data-qc" not in fusion.lower()
    for internal_href in ("/saturation/", "/leaderboard/", "/bfe/", "/cite/"):
        assert f'href="{internal_href}"' in fusion
    assert "scripts/audit_fusion_evidence.py" in fusion
    assert "20261221" in fusion
    for bench_name in ("GPQA Diamond", "SciCode", "AA-LCR", "CritPt", "IFBench"):
        assert bench_name in fusion


def test_fusion_accounts_for_full_unified_catalog_when_index_exists(tmp_path: Path):
    site = _site(tmp_path)
    (site / "data").mkdir(parents=True)
    fixture_index = {
        "benchmarks": [
            {"source": "claire_radar", "score_count": 0, "scored_models": []},
            {"source": "claire_radar", "score_count": 0, "scored_models": []},
            {
                "source": "artificial_analysis",
                "score_count": 250,
                "scored_models": [f"m{i}" for i in range(120)],
            },
            {
                "source": "model_reports",
                "score_count": 15,
                "scored_models": [f"m{i}" for i in range(12)],
            },
        ]
    }
    (site / "data" / "benchmark-index.json").write_text(json.dumps(fixture_index), encoding="utf-8")
    rendered = Path(write_fusion(site)["file"]).read_text(encoding="utf-8")
    en_block = rendered.split('data-lang-content="en"', 1)[1].split('data-lang-content="zh"', 1)[0]
    zh_block = rendered.split('data-lang-content="zh"', 1)[1]
    assert "4 benchmark records across 3 sources" in en_block
    assert "4 条统一目录 benchmark 记录（3 个来源）" in zh_block
    for source_label in ("CLAIRE Radar", "Artificial Analysis"):
        assert source_label in en_block
        assert source_label in zh_block
    assert "/data/benchmark-index.json" in en_block
    assert "/data/benchmark-index.json" in zh_block
