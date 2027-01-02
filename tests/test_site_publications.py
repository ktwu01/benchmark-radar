"""The generated /publications/ showcase page carries the shared site chrome (#1928)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
import yaml

from benchmark_radar.citation import apa_citation, bibtex_citation
from benchmark_radar.feed import SITE_URL
from benchmark_radar.site_publications import (
    PUBLICATIONS,
    SCORE_SOURCE_LINKS,
    write_publications,
)

DASHBOARD = Path("site/index.html")
APP_JS = Path("site/assets/app.js")
CFF = Path("CITATION.cff")


def _site(tmp_path: Path) -> Path:
    site = tmp_path / "site"
    (site / "assets").mkdir(parents=True)
    (site / "index.html").write_text(DASHBOARD.read_text(encoding="utf-8"), encoding="utf-8")
    (site / "assets" / "app.js").write_text(APP_JS.read_text(encoding="utf-8"), encoding="utf-8")
    return site


@pytest.fixture
def publications(tmp_path: Path) -> str:
    return write_publications(_site(tmp_path)).read_text(encoding="utf-8")


def test_publications_carries_the_dashboard_masthead_and_footer(publications: str):
    assert '<nav class="view-nav"' in publications
    assert "<footer" in publications
    assert f'<link rel="canonical" href="{SITE_URL}/publications/">' in publications
    assert publications.count("<h1>") == 1
    assert '<dialog id="cite-dialog"' not in publications


def test_a_nav_change_on_the_dashboard_reaches_publications(tmp_path: Path):
    """The chrome is read from site/index.html at build time, not pasted in."""
    site = _site(tmp_path)
    dashboard = (site / "index.html").read_text(encoding="utf-8")
    marker = '<a href="/nav-probe/">Probe</a>'
    footer_pubs = '<a href="/publications/" data-i18n="Publications">'
    changed = dashboard.replace(footer_pubs, marker + footer_pubs, 1)
    assert changed != dashboard
    (site / "index.html").write_text(changed, encoding="utf-8")
    assert marker in write_publications(site).read_text(encoding="utf-8")


def test_publications_marks_its_own_nav_entry_active(publications: str):
    active = set(re.findall(r'<a class="nav-active"[^>]*href="([^"]+)"', publications))
    assert active == {"/publications/"}
    header = re.search(r'<nav class="view-nav".*?</nav>', publications, re.S).group(0)
    assert 'aria-current="page" href="/publications/"' in header


def test_publications_lists_all_works_with_committed_title_thumbnails(publications: str):
    cards = re.findall(r'<li class="talk publication"[^>]*>.*?</li>', publications, re.S)
    assert len(cards) == 4
    hrefs = re.findall(r'href="([^"]+)"', publications)
    assert any(href == "https://bigbenchtheory.com/" for href in hrefs)
    for pub, card in zip(PUBLICATIONS, cards, strict=True):
        assert Path("site", pub.image.lstrip("/")).is_file(), pub.image
        assert f'<img src="{pub.image}"' in card
        assert pub.href in card
        assert f'data-pub-copy="{pub.slug}-bibtex" hidden' in card
        assert f'data-pub-copy="{pub.slug}-apa" hidden' in card
        assert f'<pre id="{pub.slug}-bibtex">' in card
        assert f'<pre id="{pub.slug}-apa">' in card


def test_primary_report_citations_and_highwire_tags_match_citation_cff(publications: str):
    cff = yaml.safe_load(CFF.read_text(encoding="utf-8"))["preferred-citation"]
    authors = [f"{a['family-names']}, {a['given-names']}" for a in cff["authors"]]
    assert re.findall(r'<meta name="citation_author" content="([^"]+)">', publications) == authors
    assert f'<link rel="cite-as" href="{cff["url"]}">' in publications
    assert bibtex_citation() in publications
    assert apa_citation().replace("&", "&amp;") in publications


def test_publications_declares_collection_page_and_breadcrumb_schema(publications: str):
    blocks = [
        json.loads(block)
        for block in re.findall(
            r'<script type="application/ld\+json">(.*?)</script>', publications, re.DOTALL
        )
    ]
    types = {block["@type"] for block in blocks}
    assert types == {"CollectionPage", "BreadcrumbList"}
    page = next(block for block in blocks if block["@type"] == "CollectionPage")
    assert len(page["hasPart"]) == 4


def test_publications_credits_its_score_sources_and_keeps_github_referrer(publications: str):
    """LLM Stats grants reuse with visible credit and a link back; repo links omit noreferrer."""
    for name, url in SCORE_SOURCE_LINKS:
        assert f'href="{url}"' in publications, f"{name} lost its link back"
        assert f">{name}</a>" in publications
    assert "lab model reports" in publications
    assert 'href="/talks/"' in publications
    assert 'href="/media/"' in publications
    repo_links = [
        tag
        for tag in re.findall(r"<a\b[^>]*>", publications)
        if 'href="https://github.com/ktwu01/benchmark-radar' in tag
    ]
    assert repo_links
    for link in repo_links:
        assert "noreferrer" not in link


def test_publications_is_byte_deterministic(tmp_path: Path):
    first = write_publications(_site(tmp_path / "a")).read_bytes()
    second = write_publications(_site(tmp_path / "b")).read_bytes()
    assert first == second
