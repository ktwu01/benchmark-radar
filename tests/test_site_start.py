"""The /start/ page (issue #498)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from benchmark_radar.feed import SITE_URL
from benchmark_radar.site_start import START_PATH, write_start

DASHBOARD = Path("site/index.html")
APP_JS = Path("site/assets/app.js")


def _site(tmp_path: Path) -> Path:
    site = tmp_path / "site"
    (site / "assets").mkdir(parents=True)
    (site / "index.html").write_text(DASHBOARD.read_text(encoding="utf-8"), encoding="utf-8")
    (site / "assets" / "app.js").write_text(APP_JS.read_text(encoding="utf-8"), encoding="utf-8")
    return site


@pytest.fixture
def start(tmp_path: Path) -> str:
    site = _site(tmp_path)
    assert write_start(site) == {"paths": [START_PATH]}
    return (site / "start" / "index.html").read_text(encoding="utf-8")


def _block(page: str, language: str) -> str:
    match = re.search(rf'<div data-lang-content="{language}"[^>]*>(.*?)\n</div>', page, re.S)
    assert match, f"no {language} block"
    return match.group(1)


def _hrefs(block: str) -> list[str]:
    return re.findall(r'<section><h2>[^<]+</h2><p>.*?href="([^"]+)"', block)


def test_start_carries_its_own_head_metadata(start: str):
    assert f'<link rel="canonical" href="{SITE_URL}{START_PATH}">' in start
    assert len(re.findall(r"<h1[ >]", start)) == 1
    for placeholder in ("undefined", "NaN", ">None<", ">null<"):
        assert placeholder not in start


VIEWS = ("/leaderboard/", "/saturation/", "/library/", "/models/", "/trends/", "/cli/")


def test_every_main_view_has_a_step_that_opens_it(start: str):
    english = _block(start, "en")
    for path in ("/", *VIEWS):
        assert f'href="{path}"' in english, path
    # Each view is linked from the dashboard's navigation too, so a step never
    # points at a page the site does not have.
    dashboard = DASHBOARD.read_text(encoding="utf-8")
    for path in VIEWS:
        assert f'href="{path}"' in dashboard, path


def test_the_chinese_guide_has_the_same_steps_behind_the_toggle(start: str):
    assert re.search(r'<div data-lang-content="zh" lang="zh-Hans" hidden>', start)
    english, chinese = _block(start, "en"), _block(start, "zh")
    assert _hrefs(chinese) == _hrefs(english)
    headings = re.findall(r"<section><h2>([^<]+)</h2>", chinese)
    assert headings and all(re.search(r"[\u4e00-\u9fff]", heading) for heading in headings)


def test_the_footer_and_the_about_directory_link_to_start(tmp_path: Path):
    assert f'href="{START_PATH}"' in DASHBOARD.read_text(encoding="utf-8")
    from benchmark_radar.site_about import write_about

    site = _site(tmp_path)
    write_about(site)
    about = (site / "about" / "index.html").read_text(encoding="utf-8")
    assert f'href="{START_PATH}"' in about
