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


def _text_numbers(html_fragment: str) -> set[str]:
    text = re.sub(r"<[^>]+>", " ", html_fragment)
    return set(re.findall(r"[+−-]?\d+\.\d+%?", text))


def test_fusion_ships_bilingual_en_zh_with_exact_numeric_parity(fusion: str):
    assert 'data-lang-content="en"' in fusion
    assert 'data-lang-content="zh" lang="zh-Hans" hidden' in fusion
    chrome_i18n_match = re.search(
        r'<script type="application/json" id="chrome-i18n">(.*?)</script>', fusion, re.S
    )
    assert chrome_i18n_match is not None
    chrome_i18n = json.loads(chrome_i18n_match.group(1))
    assert "Fusion" in chrome_i18n

    en_block = fusion.split('data-lang-content="en"', 1)[1].split('data-lang-content="zh"', 1)[0]
    zh_block = fusion.split('data-lang-content="zh"', 1)[1]
    en_nums = _text_numbers(en_block)
    zh_nums = _text_numbers(zh_block)
    assert len(en_nums) >= 20
    assert en_nums == zh_nums


def test_fusion_rendered_figures_match_reproducible_audit_script(fusion: str):
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "audit_fusion_evidence", Path("scripts/audit_fusion_evidence.py")
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    audit = mod.run_audit()

    en_block = fusion.split('data-lang-content="en"', 1)[1].split('data-lang-content="zh"', 1)[0]
    zh_block = fusion.split('data-lang-content="zh"', 1)[1]
    computed_tokens = {
        f"{audit['saturation_spread']['saturated_median_top20_iqr']:.4f}",
        f"{audit['saturation_spread']['unsaturated_median_top20_iqr']:.4f}",
        f"{audit['tm_a_ksweep']['1']['mean_hijack_pct']:.1f}%",
        f"{audit['tm_a_ksweep']['7']['mean_hijack_pct']:.1f}%",
        f"{audit['tm_a_ksweep']['7']['dilution_null_hijack_pct']:.1f}%",
        f"{audit['tm_b_strategic']['+15pt']['mean']:.1f}%",
        f"{audit['tm_b_strategic']['+15pt']['trim']:.1f}%",
        f"{audit['tm_c_correlated']['3_of_7']['median']:.1f}%",
        f"{audit['clean_lobo_other14']['trim']['median_rho']:.4f}",
        f"{audit['clean_lobo_other14']['mean']['median_rho']:.4f}",
    }
    for token in computed_tokens:
        assert token in en_block, f"computed value {token} missing in EN"
        assert token in zh_block, f"computed value {token} missing in ZH"
    for bench_name in audit["dense7_benchmarks"]:
        assert bench_name in fusion
    assert str(audit["seed"]) in fusion


def test_fusion_publishes_inline_charts_limits_and_only_public_sources(fusion: str):
    assert fusion.count('<svg class="fusion-svg"') == 4  # 2 charts x (EN + ZH)
    assert 'class="fusion-limits"' in fusion
    assert "vendor-data-qc" not in fusion.lower()
    for internal_href in ("/saturation/", "/leaderboard/", "/bfe/", "/publications/"):
        assert f'href="{internal_href}"' in fusion
    assert "scripts/audit_fusion_evidence.py" in fusion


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
    assert str(len(fixture_index["benchmarks"])) in en_block
    assert str(len(fixture_index["benchmarks"])) in zh_block
    for source_label in ("CLAIRE Radar", "Artificial Analysis"):
        assert source_label in en_block
        assert source_label in zh_block
    assert "/data/benchmark-index.json" in en_block
    assert "/data/benchmark-index.json" in zh_block
