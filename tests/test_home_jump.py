"""The homepage section jump bar (issue #438)."""

from __future__ import annotations

import re
from pathlib import Path

DASHBOARD = Path("site/index.html")
APP = Path("site/assets/app.js")


def _jump_bar(page: str) -> str:
    match = re.search(r'<nav class="home-jump"[^>]*>(.*?)</nav>', page, re.S)
    assert match, "the homepage has no section jump bar"
    return match.group(0)


def test_every_jump_link_points_at_a_section_of_the_today_sidebar():
    page = DASHBOARD.read_text(encoding="utf-8")
    targets = re.findall(r'<a href="#([^"]+)"', _jump_bar(page))
    assert targets
    start = page.index('id="today-briefing-pane"')
    end = page.index("</section>", page.index('id="corpus-totals-panel"'))
    sidebar = page[start:end]
    for target in targets:
        assert f'id="{target}"' in sidebar, target


def test_the_bar_and_its_links_start_hidden_until_the_data_says_what_is_shown():
    bar = _jump_bar(DASHBOARD.read_text(encoding="utf-8"))
    assert re.match(r"<nav [^>]*\bhidden\b", bar)
    links = re.findall(r"<a [^>]*>", bar)
    assert links and all(re.search(r"\bhidden\b", link) for link in links)


def test_every_jump_label_switches_language():
    bar = _jump_bar(DASHBOARD.read_text(encoding="utf-8"))
    app = APP.read_text(encoding="utf-8")
    keys = re.findall(r'data-i18n(?:-aria)?="([^"]+)"', bar)
    assert keys
    for key in keys:
        assert re.search(rf'^\s*(?:"{re.escape(key)}"|{re.escape(key)}):\s*"', app, re.M), key
