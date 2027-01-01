"""The /faq/ page (issue #1833)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from benchmark_radar.feed import SITE_URL
from benchmark_radar.site_faq import FAQ_PATH, write_faq

DASHBOARD = Path("site/index.html")
APP_JS = Path("site/assets/app.js")


def _site(tmp_path: Path) -> Path:
    site = tmp_path / "site"
    (site / "assets").mkdir(parents=True)
    (site / "index.html").write_text(DASHBOARD.read_text(encoding="utf-8"), encoding="utf-8")
    (site / "assets" / "app.js").write_text(APP_JS.read_text(encoding="utf-8"), encoding="utf-8")
    return site


def _faq(tmp_path: Path, **counts) -> str:
    site = _site(tmp_path)
    assert write_faq(site, **counts) == {"paths": [FAQ_PATH]}
    return (site / "faq" / "index.html").read_text(encoding="utf-8")


@pytest.fixture
def faq(tmp_path: Path) -> str:
    return _faq(tmp_path, records=12345, days=150)


def _schema(page: str, kind: str) -> dict:
    for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>', page, re.S):
        data = json.loads(block)
        if data.get("@type") == kind:
            return data
    raise AssertionError(f"no {kind} schema")


def test_faq_carries_its_own_head_metadata(faq: str):
    assert f'<link rel="canonical" href="{SITE_URL}{FAQ_PATH}">' in faq
    assert len(re.findall(r"<h1[ >]", faq)) == 1
    for placeholder in ("undefined", "NaN", ">None<", ">null<"):
        assert placeholder not in faq


def _block(page: str, language: str) -> str:
    match = re.search(rf'<div data-lang-content="{language}"[^>]*>(.*?)\n</div>', page, re.S)
    assert match, f"no {language} block"
    return match.group(1)


def _headings(block: str) -> list[str]:
    return re.findall(r"<section><h2>([^<]+)</h2>", block)


def test_every_question_on_the_page_is_in_the_structured_data(faq: str):
    questions = _headings(_block(faq, "en"))
    schema = _schema(faq, "FAQPage")
    assert questions
    assert [entry["name"] for entry in schema["mainEntity"]] == questions
    for entry in schema["mainEntity"]:
        answer = entry["acceptedAnswer"]["text"]
        assert answer and "<" not in answer


def test_the_chinese_faq_asks_the_same_questions_behind_the_toggle(faq: str):
    # The same contract as the blog and /fusion/: both languages in one page,
    # Chinese hidden until the header's toggle shows it (#1833).
    assert re.search(r'<div data-lang-content="zh" lang="zh-Hans" hidden>', faq)
    english, chinese = _headings(_block(faq, "en")), _headings(_block(faq, "zh"))
    assert len(chinese) == len(english)
    assert all(re.search(r"[\u4e00-\u9fff]", question) for question in chinese)
    assert '<h2 class="blog-title">' in _block(faq, "zh")


def _following_answers(page: str) -> list[str]:
    """The structured answer and both visible answers to the first question,
    which is where the build's record count appears."""
    first = re.compile(r"<section><h2>[^<]+</h2><p>(.*?)</p></section>", re.S)
    return [
        _schema(page, "FAQPage")["mainEntity"][0]["acceptedAnswer"]["text"],
        first.search(_block(page, "en")).group(1),
        first.search(_block(page, "zh")).group(1),
    ]


def test_the_record_count_comes_from_the_build(tmp_path: Path, faq: str):
    for answer in _following_answers(faq):
        numbers = re.findall(r"\d[\d,]*", answer)
        assert "12,345" in numbers and "150" in numbers, answer
    # With no corpus the count is left out, not filled with a guess.
    for answer in _following_answers(_faq(tmp_path / "empty")):
        assert not re.search(r"\d", answer), answer


def test_the_answers_link_to_the_pages_that_do_the_thing(faq: str):
    for href in (
        "/blog/",
        "/blog/zh/",
        "/cli/",
        "/publications/",
        "/library/",
        "https://github.com/ktwu01/benchmark-radar/issues/new?template=submit-benchmark.yml",
        "https://arxiv.org/abs/2609.11115",
        "https://arxiv.org/abs/2612.02337",
    ):
        assert f'href="{href}"' in faq


def test_the_footer_and_the_about_directory_link_to_the_faq(tmp_path: Path):
    assert 'href="/faq/"' in DASHBOARD.read_text(encoding="utf-8")
    from benchmark_radar.site_about import write_about

    site = _site(tmp_path)
    write_about(site)
    assert 'href="/faq/"' in (site / "about" / "index.html").read_text(encoding="utf-8")


def test_the_cli_walkthrough_sits_under_the_find_benchmarks_answer(faq: str):
    from benchmark_radar.site_video import CLI_TUTORIAL

    for language, question in (
        ("en", "How do I find benchmarks for a research direction?"),
        ("zh", "我想找某个研究方向的 benchmark"),
    ):
        section = re.search(
            rf"<section><h2>{re.escape(question)}</h2>(.*?)</section>", _block(faq, language), re.S
        )
        assert section, question
        assert f'<img src="{CLI_TUTORIAL.thumbnail}"' in section.group(1)
        # YouTube is blocked in mainland China: the Chinese card opens Bilibili,
        # and each card links to the other platform.
        youtube_player = f'data-youtube-id="{CLI_TUTORIAL.youtube_id}"' in section.group(1)
        assert youtube_player == (language == "en")
        assert f'href="{CLI_TUTORIAL.bilibili_url}"' in section.group(1)
        assert f'href="{CLI_TUTORIAL.watch_url}"' in section.group(1)
    # The player is not on the page until a click: no iframe, nothing fetched from YouTube.
    assert "<iframe" not in faq
    assert faq.count('class="video-embed"') == 2
    assert Path("site", CLI_TUTORIAL.thumbnail.lstrip("/")).is_file()


def test_the_walkthrough_ships_as_video_structured_data(faq: str):
    video = _schema(faq, "VideoObject")
    assert video["contentUrl"] == "https://www.youtube.com/watch?v=yKLfTTwv-CU"
    assert video["sameAs"] == ["https://www.bilibili.com/video/BV1hr2YzjEHi/"]
    assert video["thumbnailUrl"] == f"{SITE_URL}/assets/video/cli-tutorial.jpg"
    assert video["uploadDate"] == "2026-12-31"
    assert video["inLanguage"] == "zh-Hans"
    assert video["creator"] == {"@type": "Person", "name": "Junjie Zhou"}
