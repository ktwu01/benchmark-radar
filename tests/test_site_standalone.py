"""Hand-written pages wear the shared site chrome (issue #1540)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from benchmark_radar.feed import SITE_URL
from benchmark_radar.site_standalone import (
    PAGES_SOURCE_DIR,
    STANDALONE_PAGES,
    write_standalone_pages,
)

DASHBOARD = Path("site/index.html")
APP_JS = Path("site/assets/app.js")


def _site(tmp_path: Path) -> Path:
    site = tmp_path / "site"
    (site / "assets").mkdir(parents=True)
    (site / "index.html").write_text(DASHBOARD.read_text(encoding="utf-8"), encoding="utf-8")
    (site / "assets" / "app.js").write_text(APP_JS.read_text(encoding="utf-8"), encoding="utf-8")
    return site


@pytest.fixture
def pages(tmp_path: Path) -> dict[str, str]:
    site = _site(tmp_path)
    write_standalone_pages(site)
    return {
        "/guides/swe/": (site / "guides/swe/index.html").read_text(encoding="utf-8"),
        "/logos.html": (site / "logos.html").read_text(encoding="utf-8"),
    }


@pytest.mark.parametrize("path", [page.path for page in STANDALONE_PAGES])
def test_every_standalone_page_carries_the_masthead_footer_and_cite_link(pages, path):
    page = pages[path]
    assert '<header class="masthead">' in page
    assert '<nav class="view-nav"' in page
    assert "<footer>" in page
    footer = re.search(r"<footer>.*?</footer>", page, re.S).group(0)
    assert 'href="/cite/"' in footer
    assert page.count("<h1>") == 1


def test_a_footer_change_on_the_dashboard_reaches_the_guide(tmp_path: Path):
    """The chrome is read from site/index.html at build time, not pasted in."""
    site = _site(tmp_path)
    dashboard = (site / "index.html").read_text(encoding="utf-8")
    marker = '<a href="/footer-probe/">Probe</a>'
    anchor = '<a href="/talks/" data-i18n="Talks">'
    changed = dashboard.replace(anchor, marker + anchor, 1)
    assert changed != dashboard
    (site / "index.html").write_text(changed, encoding="utf-8")
    write_standalone_pages(site)
    assert marker in (site / "guides/swe/index.html").read_text(encoding="utf-8")


def test_guide_keeps_its_canonical_and_logos_stays_out_of_search(pages):
    assert f'<link rel="canonical" href="{SITE_URL}/guides/swe/">' in pages["/guides/swe/"]
    assert '<meta name="robots" content="noindex">' in pages["/logos.html"]


@pytest.mark.parametrize("page", STANDALONE_PAGES, ids=lambda page: page.path)
def test_source_styles_never_reach_the_shared_chrome(page):
    """An unscoped `header` or `footer` rule in a source would restyle the masthead."""
    source = (PAGES_SOURCE_DIR / page.source).read_text(encoding="utf-8")
    for block in re.findall(r"<style>(.*?)</style>", source, re.S):
        block = re.sub(r"/\*.*?\*/", "", block, flags=re.S)
        for selectors in re.findall(r"([^{}]+)\{", block):
            for selector in selectors.split(","):
                assert selector.strip().startswith(f".{page.view_class}"), selector
