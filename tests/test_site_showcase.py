"""The /showcase/ page wears the shared chrome and stays off the menu (issue #1513)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from benchmark_radar.feed import SITE_URL
from benchmark_radar.site_showcase import CONTRIBUTED, LED, write_showcase

DASHBOARD = Path("site/index.html")
APP_JS = Path("site/assets/app.js")


def _site(tmp_path: Path) -> Path:
    site = tmp_path / "site"
    (site / "assets").mkdir(parents=True)
    (site / "index.html").write_text(DASHBOARD.read_text(encoding="utf-8"), encoding="utf-8")
    (site / "assets" / "app.js").write_text(APP_JS.read_text(encoding="utf-8"), encoding="utf-8")
    return site


@pytest.fixture
def showcase(tmp_path: Path) -> str:
    return write_showcase(_site(tmp_path)).read_text(encoding="utf-8")


def test_showcase_carries_the_dashboard_masthead_and_footer(showcase: str):
    assert '<header class="masthead">' in showcase
    assert '<nav class="view-nav"' in showcase
    assert "<footer" in showcase
    assert f'<link rel="canonical" href="{SITE_URL}/showcase/">' in showcase
    assert showcase.count("<h1>") == 1


def test_showcase_is_not_in_the_menu(showcase: str):
    """It is reached by link: no nav entry points at it or is marked active by it."""
    assert 'href="/showcase/"' not in showcase
    assert "nav-active" not in re.search(r'<nav class="view-nav".*?</nav>', showcase, re.S).group(0)
    assert "/showcase/" not in DASHBOARD.read_text(encoding="utf-8")


def test_showcase_has_one_contact_address(showcase: str):
    body = re.search(r'<main id="main-content".*?</main>', showcase, re.S).group(0)
    addresses = set(re.findall(r'href="mailto:([^"?]+)', body))
    assert addresses == {"k@benchmark-radar.org"}


def test_every_entry_states_scope_and_links_its_proof():
    for work in (*LED, *CONTRIBUTED):
        assert work.scope.strip()
        assert work.links
        for _, href in work.links:
            assert href.startswith("https://")
        for fact in work.facts:
            assert fact.source.startswith("https://") and fact.as_of.strip()


def test_led_and_contributed_tiers_do_not_overlap():
    assert not {work.name for work in LED} & {work.name for work in CONTRIBUTED}


def test_live_figures_are_filled_from_published_files(showcase: str):
    assert '<script src="/assets/showcase.js" defer></script>' in showcase
    for slot in ("benchmarks", "artifacts", "days", "asof"):
        assert f'data-live="{slot}"' in showcase
    assert Path("site/assets/showcase.js").is_file()
    assert Path("site/assets/showcase.css").is_file()
