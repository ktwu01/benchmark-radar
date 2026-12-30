"""The generated /talks/ index carries the shared site chrome (issue #1466)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from benchmark_radar.feed import SITE_URL
from benchmark_radar.site_talks import TALKS, write_talks

DASHBOARD = Path("site/index.html")
APP_JS = Path("site/assets/app.js")
RECORDING = "https://www.youtube.com/watch?v=1J4scKjeUoI"


def _site(tmp_path: Path) -> Path:
    site = tmp_path / "site"
    (site / "assets").mkdir(parents=True)
    (site / "index.html").write_text(DASHBOARD.read_text(encoding="utf-8"), encoding="utf-8")
    (site / "assets" / "app.js").write_text(APP_JS.read_text(encoding="utf-8"), encoding="utf-8")
    return site


@pytest.fixture
def talks(tmp_path: Path) -> str:
    return write_talks(_site(tmp_path)).read_text(encoding="utf-8")


def test_talks_carries_the_dashboard_masthead_and_footer(talks: str):
    assert '<nav class="view-nav"' in talks
    assert "<footer" in talks
    assert f'<link rel="canonical" href="{SITE_URL}/talks/">' in talks
    assert talks.count("<h1>") == 1


def test_a_nav_change_on_the_dashboard_reaches_talks(tmp_path: Path):
    """The chrome is read from site/index.html at build time, not pasted in."""
    site = _site(tmp_path)
    dashboard = (site / "index.html").read_text(encoding="utf-8")
    marker = '<a href="/nav-probe/">Probe</a>'
    footer_talks = '<a href="/talks/" data-i18n="Talks">'
    changed = dashboard.replace(footer_talks, marker + footer_talks, 1)
    assert changed != dashboard
    (site / "index.html").write_text(changed, encoding="utf-8")
    assert marker in write_talks(site).read_text(encoding="utf-8")


def test_talks_marks_its_own_nav_entry_active(talks: str):
    active = set(re.findall(r'<a class="nav-active"[^>]*href="([^"]+)"', talks))
    assert active == {"/talks/"}
    header = re.search(r'<nav class="view-nav".*?</nav>', talks, re.S).group(0)
    assert 'aria-current="page" href="/talks/"' in header


def test_cohere_talk_links_the_recording_first_and_drops_luma(talks: str):
    cards = re.findall(r'<li class="talk">.*?</li>', talks, re.S)
    cohere = next(card for card in cards if "/talks/cohere-labs-2026/" in card)
    links = re.findall(r'<div class="talk-links">(.*?)</div>', cohere, re.S)[0]
    first = re.match(r'<a href="([^"]+)"[^>]*>([^<]+)</a>', links)
    assert first and first.groups() == (RECORDING, "Recording")
    assert "luma.com" not in talks
    assert "Sign up on Luma" not in talks


def test_ez_2027_talk_is_listed_first_with_deck_and_companion_links(talks: str):
    cards = re.findall(r'<li class="talk">.*?</li>', talks, re.S)
    assert len(cards) >= 2
    first_card = cards[0]
    assert "/talks/ez-2027/" in first_card
    assert "谁来给AI出考题 4525" in first_card
    assert "https://ai-benchmark-book.com/zh-CN/" in first_card
    assert "https://benchmarkfirstexam.com/" in first_card


def test_every_listed_deck_is_committed():
    for talk in TALKS:
        deck = Path("site/talks") / talk.slug
        html = (deck / "index.html").read_text(encoding="utf-8")
        assert (deck / "assets" / "title.jpg").is_file()
        for src in re.findall(r'src="(assets/[^"]+)"', html):
            assert (deck / src).is_file(), f"Missing asset {src} in {deck}"


def test_writing_talks_keeps_the_deck_folders(tmp_path: Path):
    site = _site(tmp_path)
    deck = site / "talks" / "venue-2026" / "index.html"
    deck.parent.mkdir(parents=True)
    deck.write_text("deck", encoding="utf-8")
    write_talks(site)
    assert deck.read_text(encoding="utf-8") == "deck"
