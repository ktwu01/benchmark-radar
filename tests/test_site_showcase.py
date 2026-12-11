"""The /showcase/ page wears the shared chrome and stays off the menu (#1513, #1523)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from benchmark_radar.feed import SITE_URL
from benchmark_radar.site_showcase import (
    DOMAINS,
    FINE_PRINT,
    LICENSE_MAIL,
    PILOT_MAIL,
    READERS,
    READERS_LABEL,
    READERS_MERGED,
    READERS_README_NAMES,
    TRACK_RECORD,
    mailto,
    write_showcase,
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
    # The bio's contact line is its own address, as written; every offer uses the site one.
    body = re.sub(r'<section class="sc-about".*?</section>', "", body, flags=re.S)
    addresses = set(re.findall(r'href="mailto:([^"?]+)', body))
    assert addresses == {"k@benchmark-radar.org"}


def test_mail_templates_round_trip_through_the_url():
    """Subject and body survive percent-encoding, so the mail client opens prefilled."""
    for mail in (LICENSE_MAIL, PILOT_MAIL):
        url = urlsplit(mailto(mail))
        assert url.scheme == "mailto" and url.path == "k@benchmark-radar.org"
        query = parse_qs(url.query)
        assert query["subject"] == [mail.subject]
        assert query["body"] == [mail.body]


def test_showcase_links_each_template_and_no_other_address(showcase: str):
    for mail in (LICENSE_MAIL, PILOT_MAIL):
        assert mailto(mail).replace("&", "&amp;") in showcase
    assert "utexas" not in showcase.replace("ktwu@utexas.edu", "")


def test_every_claim_links_its_proof():
    for rec in TRACK_RECORD:
        assert rec.fact.source.startswith("https://") and rec.fact.as_of.strip()
        assert rec.links
    for _, _, proof in DOMAINS:
        assert proof
    for work in FINE_PRINT:
        assert work.scope.strip() and work.links
        for _, href in work.links:
            assert href.startswith("https://")


def test_structured_data_describes_a_service(showcase: str):
    blocks = re.findall(r'<script type="application/ld\+json">(.*?)</script>', showcase, re.S)
    types = {json.loads(block)["@type"] for block in blocks}
    assert "Service" in types and "ProfilePage" not in types


def test_live_figures_ship_a_true_fallback(showcase: str):
    """Every live slot is refreshed by showcase.js but already holds a value."""
    assert '<script src="/assets/showcase.js" defer></script>' in showcase
    slots = dict(re.findall(r'data-live="([^"]+)">([^<]*)<', showcase))
    assert {"records-round", "stars", "asof-date"} <= slots.keys()
    for value in slots.values():
        assert value.strip() and value.strip().lower() not in {"n/a", "…", "loading"}
    script = Path("site/assets/showcase.js").read_text(encoding="utf-8")
    for slot in slots:
        assert f'"{slot}"' in script
    assert Path("site/assets/showcase.css").is_file()


def test_readers_strip_shows_every_institution_once(tmp_path: Path):
    """One logo per institution: the README strip minus the documented merges."""
    files = [file for file, _ in READERS]
    names = [name for _, name in READERS]
    assert len(set(files)) == len(files) and len(set(names)) == len(names)
    merged_files = {file for file, _, _ in READERS_MERGED}
    logos = {path.name for path in Path("assets/researchers-logos").iterdir()}
    assert set(files) == logos - merged_files
    for _, _, parent in READERS_MERGED:
        assert parent in names
    readme = Path("README.md").read_text(encoding="utf-8")
    readme_alt = re.search(r'alt="Institutions whose researchers[^:]*: ([^"]+)"', readme).group(1)
    merged_names = {name for _, name, _ in READERS_MERGED}
    wall_names = {READERS_README_NAMES.get(name, name) for name in names}
    assert wall_names == set(readme_alt.split(", ")) - merged_names

    output = write_showcase(_site(tmp_path))
    page = output.read_text(encoding="utf-8")
    for file, name in READERS:
        assert (output.parent / "logos" / file).is_file()
        assert page.count(f'alt="{name}"') == 1
    lowered = READERS_LABEL.lower()
    assert not any(word in lowered for word in ("team", "trusted", "client", "partner"))


def test_featured_areas_link_no_closed_upstream_pr(showcase: str):
    """Upstream Terminal-Bench Science PR links appear only in the fine-print credits."""
    featured = showcase.split('<section class="sc-fine"')[0]
    assert "terminal-bench-science/pull/" not in featured


def test_buy_bar_starts_hidden_and_offers_both_asks(showcase: str):
    """Without the script the bar never shows; when it does, it carries both mail asks."""
    bar = re.search(r"<nav class=\"sc-buybar\"[^>]*>.*?</nav>", showcase, re.S).group(0)
    assert " hidden " in bar.split(">")[0] + " "
    for mail in (LICENSE_MAIL, PILOT_MAIL):
        assert mailto(mail).replace("&", "&amp;") in bar


def test_about_bio_is_on_the_page_with_its_own_contact(showcase: str):
    about = re.search(r'<section class="sc-about".*?</section>', showcase, re.S).group(0)
    assert "About Koutian Wu" in about
    assert "65,000+ AI benchmark records from 41 sources, 433 GitHub stars, 300+ users" in about
    assert 'href="mailto:ktwu@utexas.edu"' in about
    assert "k@benchmark-radar.org" not in about
