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
    assert "utexas" not in showcase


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
    assert {"records", "records-round", "stars", "asof", "asof-date"} <= slots.keys()
    for value in slots.values():
        assert value.strip() and value.strip().lower() not in {"n/a", "…", "loading"}
    script = Path("site/assets/showcase.js").read_text(encoding="utf-8")
    for slot in slots:
        assert f'"{slot}"' in script
    assert Path("site/assets/showcase.css").is_file()


def test_readers_strip_shows_every_institution_once_to_screen_readers(tmp_path: Path):
    """All logos from the README strip, named once; the loop copy is aria-hidden."""
    logos = {path.name for path in Path("assets/researchers-logos").iterdir()}
    assert {file for file, _ in READERS} == logos
    readme_alt = re.search(
        r'alt="Institutions whose researchers[^:]*: ([^"]+)"',
        Path("README.md").read_text(encoding="utf-8"),
    ).group(1)
    assert sorted(name for _, name in READERS) == sorted(readme_alt.split(", "))

    output = write_showcase(_site(tmp_path))
    page = output.read_text(encoding="utf-8")
    for file, name in READERS:
        assert (output.parent / "logos" / file).is_file()
        assert page.count(f'alt="{name}"') == 1
    lowered = READERS_LABEL.lower()
    assert not any(word in lowered for word in ("team", "trusted", "client", "partner"))
