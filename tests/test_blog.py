"""The blog publishes one page per committed snapshot, and only from snapshots."""

import copy
import json
import re
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from benchmark_radar.blog import LATEST_POST_LIMIT, blog_feed_tree, build_posts, write_blog
from benchmark_radar.blog_content import (
    _QUESTION_ZH,
    KIND_BRIEF,
    KIND_EVIDENCE,
    KIND_NO_CHANGE,
    build_post,
)
from benchmark_radar.blog_shell import (
    _TODAY_HREFS,
    BLOG_ARCHIVE_PATH,
    BLOG_FEED_PATH,
    BLOG_PATH,
    BLOG_ZH_FEED_PATH,
    BLOG_ZH_PATH,
    extract_site_chrome,
    parse_zh_table,
)
from benchmark_radar.feed import SITE_URL
from benchmark_radar.site_shell import SHARE_CARD_META, esc

# The blog chrome is extracted from the committed dashboard source, so the
# tests exercise the real site/index.html rather than a hand-written fixture
# that could drift from what ships.
SITE_DIR = Path(__file__).resolve().parents[1] / "site"
DASHBOARD_HTML = (SITE_DIR / "index.html").read_text(encoding="utf-8")
APP_JS = (SITE_DIR / "assets" / "app.js").read_text(encoding="utf-8")


def write_blog_with_chrome(snapshots, tmp_path):
    return write_blog(snapshots, tmp_path, dashboard_html=DASHBOARD_HTML, app_js=APP_JS)


SNAPSHOT_DIR = Path(__file__).resolve().parents[1] / "data" / "snapshots"


def _snapshot(day: str) -> dict:
    return json.loads((SNAPSHOT_DIR / f"{day}.json").read_text(encoding="utf-8"))


def _snapshot_days() -> list[str]:
    return sorted(path.stem for path in SNAPSHOT_DIR.glob("*.json"))


def _text(html: str) -> str:
    return " ".join(re.sub(r"<[^>]+>", " ", html).split())


class _ReadableText(HTMLParser):
    # An HTML parser, not a regex, decides where a script ends: a regex such
    # as <script.*?</script> misses "</script >" and uppercase tags.
    def __init__(self) -> None:
        super().__init__()
        self.chunks: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag in {"script", "style"}:
            self._skip += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style"} and self._skip:
            self._skip -= 1

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.chunks.append(data)


def _readable_text(html: str) -> str:
    """Page text a reader sees, without script or style contents."""
    parser = _ReadableText()
    parser.feed(html)
    parser.close()
    return " ".join(" ".join(parser.chunks).split())


def _briefed(status: str | None = None) -> dict:
    """A snapshot carrying a complete stored briefing and one question answer."""
    return {
        "date": "2026-08-30",
        "generated_at": "2026-08-30T02:00:00+00:00",
        "evidence_items": [
            {
                "title": "A new evaluation suite",
                "source": "arXiv",
                "url": "https://arxiv.org/abs/2608.00001",
            },
            {"title": "No link here", "source": "GitHub Release"},
        ],
        "attention": {"observations": [{"id": "A1"}]},
        "briefing": {
            "status": status,
            "bullets": ["Agentic artifacts rose to 26% of the captured feed."],
            "bullets_zh": ["智能体成果占捕获信息流的 26%。"],
            "caveat": "The feed is keyword-filtered.",
            "caveat_zh": "该信息流经过关键词筛选。",
            "model": "gpt-5.6-sol",
            "input": {"coverage": {"evidence_injected": 1, "corpus_evidence_records": 2}},
            "citations": [
                {
                    "title": "A new evaluation suite",
                    "source": "arXiv",
                    "url": "https://arxiv.org/abs/2608.00001",
                }
            ],
        },
        "questions": {
            "groups": [
                {
                    "title": "What arrived today",
                    "answers": [
                        {
                            "question": "What is new?",
                            "question_zh": "有什么新内容？",
                            "signal": "One suite landed.",
                            "signal_zh": "出现了一个新套件。",
                            "plain_english": "A single benchmark appeared.",
                            "plain_chinese": "出现了一个 benchmark。",
                            "takeaway": "Watch the next few days.",
                            "counter_view": "One day is not a trend.",
                            "confidence": "medium",
                            "sufficient_evidence": False,
                            "cited_stats": [
                                {"label": "artifacts today", "value": 1, "unit": "count"}
                            ],
                            "cited_evidence": [
                                {
                                    "title": "A new evaluation suite",
                                    "source": "arXiv",
                                    "url": "https://arxiv.org/abs/2608.00001",
                                }
                            ],
                        }
                    ],
                }
            ]
        },
    }


def _legacy() -> dict:
    """An early snapshot from before briefings were stored."""
    return {
        "date": "2026-07-23",
        "generated_at": "2026-07-23T02:00:00+00:00",
        "attention": {"observations": []},
        "evidence_items": [
            {"title": f"Record {index}", "source": "arXiv", "url": f"https://example.org/{index}"}
            for index in range(25)
        ],
    }


# --- one page per snapshot, whatever kind of day it was -------------------


def test_every_committed_snapshot_gets_exactly_one_post():
    days = _snapshot_days()
    posts = build_posts([_snapshot(day) for day in days])
    assert [post.slug for post in posts] == sorted(days, reverse=True)


def test_committed_history_covers_all_three_kinds_of_day():
    kinds = {post.kind for post in build_posts([_snapshot(day) for day in _snapshot_days()])}
    assert kinds == {KIND_BRIEF, KIND_NO_CHANGE, KIND_EVIDENCE}


def test_no_material_insight_day_is_published_as_its_own_report():
    post = build_post(_briefed(status="no_material_insight"))
    assert post.kind == KIND_NO_CHANGE
    assert "Agentic artifacts rose" in _text(post.body_en)


def test_missing_calendar_days_get_no_page():
    """A gap in collection stays a gap; an empty post would be an invented day."""
    posts = build_posts([_snapshot("2026-08-08"), _snapshot("2026-08-10")])
    assert [post.slug for post in posts] == ["2026-08-10", "2026-08-08"]


def test_duplicate_snapshot_dates_are_rejected():
    with pytest.raises(ValueError, match="duplicate snapshot dates"):
        build_posts([_briefed(), _briefed()])


# --- what each kind of day is allowed to claim ----------------------------


def test_briefed_day_renders_every_stored_field():
    body = _text(build_post(_briefed(status="insight")).body_en)
    assert "Agentic artifacts rose" in body
    assert "What is new?" in body
    assert "medium confidence" in body
    assert "Not enough evidence" in body
    assert "artifacts today: 1" in body
    assert "Takeaway: Watch the next few days." in body
    assert "Another reading: One day is not a trend." in body
    assert "Briefing model: gpt-5.6-sol" in body
    assert "It read 1 of 2 records." in body
    assert "The feed is keyword-filtered." in body


def test_legacy_day_is_labelled_a_deterministic_summary_not_a_briefing():
    post = build_post(_legacy())
    body = _text(post.body_en)
    assert post.kind == KIND_EVIDENCE
    assert "No briefing was stored for this day" in body
    assert "deterministic summary of the 25 evidence records" in body
    assert "not a synthesized briefing" in body
    assert "Daily briefing" not in body


def test_legacy_day_shows_the_first_ten_stored_records():
    body = build_post(_legacy()).body_en
    listed = re.findall(r"Record \d+", body)
    assert listed == [f"Record {index}" for index in range(10)]


def test_partial_briefing_never_invents_a_model_or_coverage():
    """2026-08-05 stored bullets with no generator metadata; say so, do not guess."""
    body = _text(build_post(_snapshot("2026-08-05")).body_en)
    assert "without recording the model that produced it" in body
    assert "Briefing model:" not in body
    assert "0 of 0" not in body


def test_a_source_url_that_is_not_http_is_dropped():
    snapshot = _briefed()
    snapshot["briefing"]["citations"] = [{"title": "Bad", "url": "javascript:alert(1)"}]
    snapshot["questions"]["groups"][0]["answers"][0]["cited_evidence"] = []
    assert all(url.startswith("https://") for _, _, url in build_post(snapshot).sources)


# --- bilingual behavior ---------------------------------------------------


def test_stored_chinese_is_published_with_a_toggle():
    post = build_post(_briefed(status="insight"))
    assert post.body_zh is not None
    assert "智能体成果占捕获信息流的 26%" in post.body_zh
    assert "该信息流经过关键词筛选" in post.body_zh


def test_a_day_without_stored_chinese_publishes_english_body_with_the_toggle(tmp_path):
    post = build_post(_legacy())
    assert post.body_zh is None and post.title_zh is None
    write_blog_with_chrome([_legacy()], tmp_path)
    page = (tmp_path / "blog" / "2026-07-23" / "index.html").read_text(encoding="utf-8")
    # No invented translation: the body ships English-only. The toggle stays,
    # because the chrome itself is translatable on every page.
    assert 'data-lang-content="zh"' not in page
    assert 'data-lang-content="en"' in page
    assert 'id="lang-toggle"' in page


def test_the_toggle_is_on_every_blog_page_like_the_dashboard(tmp_path):
    write_blog_with_chrome([_briefed(status="insight"), _legacy()], tmp_path)
    for slug in ("", "archive/", "2026-08-30/", "2026-07-23/"):
        page = (tmp_path / "blog" / slug / "index.html").read_text(encoding="utf-8")
        assert page.count('id="lang-toggle"') == 1, f"missing toggle on /blog/{slug}"
    translated = (tmp_path / "blog" / "2026-08-30" / "index.html").read_text(encoding="utf-8")
    assert 'data-lang-content="zh"' in translated and 'data-lang-content="en"' in translated


# --- the published tree ---------------------------------------------------


def test_write_blog_publishes_index_archive_feed_and_one_page_per_day(tmp_path):
    snapshots = [_snapshot(day) for day in _snapshot_days()]
    report = write_blog_with_chrome(snapshots, tmp_path)
    blog = tmp_path / "blog"
    assert report["post_count"] == len(snapshots)
    assert (blog / "index.html").exists()
    assert (blog / "archive" / "index.html").exists()
    assert (blog / "feed.xml").exists()
    for snapshot in snapshots:
        assert (blog / str(snapshot["date"]) / "index.html").exists()


def test_the_landing_page_shows_the_latest_days_and_the_archive_shows_all(tmp_path):
    snapshots = [_snapshot(day) for day in _snapshot_days()]
    write_blog_with_chrome(snapshots, tmp_path)
    latest = (tmp_path / "blog" / "index.html").read_text(encoding="utf-8")
    archive = (tmp_path / "blog" / "archive" / "index.html").read_text(encoding="utf-8")
    assert latest.count('class="blog-card"') == LATEST_POST_LIMIT
    assert archive.count('class="blog-card"') == len(snapshots)
    for snapshot in snapshots:
        assert f"{BLOG_PATH}{snapshot['date']}/" in archive


def test_blog_document_links_stay_on_the_serving_host(tmp_path):
    write_blog_with_chrome([_briefed(), _legacy()], tmp_path)
    latest = (tmp_path / "blog" / "index.html").read_text(encoding="utf-8")
    archive = (tmp_path / "blog" / "archive" / "index.html").read_text(encoding="utf-8")
    assert f'href="{BLOG_ARCHIVE_PATH}"' in latest
    assert f'href="{BLOG_PATH}"' in archive
    for post in build_posts([_briefed(), _legacy()]):
        assert f'href="{post.path}"' in latest
        assert f'href="{post.path}"' in archive
        assert f'href="{post.canonical}"' not in latest
        assert f'href="{post.canonical}"' not in archive


def test_a_rebuild_removes_pages_for_days_that_left_the_history(tmp_path):
    write_blog_with_chrome([_briefed(), _legacy()], tmp_path)
    assert (tmp_path / "blog" / "2026-08-30" / "index.html").exists()
    write_blog_with_chrome([_legacy()], tmp_path)
    assert not (tmp_path / "blog" / "2026-08-30").exists()
    assert (tmp_path / "blog" / "2026-07-23" / "index.html").exists()


def test_rebuilding_is_deterministic_and_never_mutates_the_snapshot(tmp_path):
    snapshots = [_snapshot(day) for day in _snapshot_days()]
    original = copy.deepcopy(snapshots)
    write_blog_with_chrome(snapshots, tmp_path / "first")
    write_blog_with_chrome(snapshots, tmp_path / "second")
    assert snapshots == original
    for page in sorted((tmp_path / "first" / "blog").rglob("*")):
        if page.is_file():
            twin = tmp_path / "second" / "blog" / page.relative_to(tmp_path / "first" / "blog")
            assert page.read_bytes() == twin.read_bytes()


# --- metadata a search engine and a reader both depend on -----------------


def test_each_page_carries_its_own_canonical_and_blogposting_schema(tmp_path):
    write_blog_with_chrome([_briefed(status="insight")], tmp_path)
    page = (tmp_path / "blog" / "2026-08-30" / "index.html").read_text(encoding="utf-8")
    canonical = f"{SITE_URL}{BLOG_PATH}2026-08-30/"
    assert f'<link rel="canonical" href="{canonical}">' in page
    posting = next(payload for payload in _schemas(page) if payload.get("@type") == "BlogPosting")
    assert posting["url"] == canonical
    assert posting["datePublished"] == "2026-08-30"
    assert posting["citation"] == ["https://arxiv.org/abs/2608.00001"]
    assert posting["inLanguage"] == ["en", "zh-Hans"]


def test_each_page_declares_the_full_share_card(tmp_path):
    # Issue #891: a shared blog link asks for the same large card as the homepage.
    write_blog_with_chrome([_briefed(status="insight")], tmp_path)
    page = (tmp_path / "blog" / "2026-08-30" / "index.html").read_text(encoding="utf-8")
    assert SHARE_CARD_META in page
    for tag in SHARE_CARD_META.splitlines():
        assert tag in DASHBOARD_HTML


def _schemas(page: str) -> list[dict]:
    return [
        json.loads(block.replace("<\\/", "</"))
        for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>', page, re.S)
    ]


def test_posting_references_name_their_type_so_they_resolve_off_the_homepage(tmp_path):
    """A bare `@id` resolves nowhere but the page defining it, which Search Console rejects."""
    write_blog_with_chrome([_briefed()], tmp_path)
    page = (tmp_path / "blog" / "2026-08-30" / "index.html").read_text(encoding="utf-8")
    posting = next(p for p in _schemas(page) if p.get("@type") == "BlogPosting")
    assert posting["isPartOf"]["@type"] == "Blog"
    assert posting["isPartOf"]["url"] == f"{SITE_URL}{BLOG_PATH}"
    assert posting["publisher"]["@type"] == "Organization"
    assert posting["publisher"]["@id"] == f"{SITE_URL}/#organization"


def test_each_page_carries_a_breadcrumb_back_to_the_blog(tmp_path):
    write_blog_with_chrome([_briefed()], tmp_path)
    page = (tmp_path / "blog" / "2026-08-30" / "index.html").read_text(encoding="utf-8")
    crumb = next(p for p in _schemas(page) if p.get("@type") == "BreadcrumbList")
    assert [item["item"] for item in crumb["itemListElement"]] == [
        f"{SITE_URL}/",
        f"{SITE_URL}{BLOG_PATH}",
        f"{SITE_URL}{BLOG_PATH}2026-08-30/",
    ]


def test_sitemap_entries_cover_the_blog_and_date_each_brief_individually(tmp_path):
    snapshots = [_snapshot(day) for day in _snapshot_days()]
    report = write_blog_with_chrome(snapshots, tmp_path)
    entries = report["sitemap_entries"]
    paths = [path for path, _ in entries]
    assert paths[:2] == [BLOG_PATH, BLOG_ARCHIVE_PATH]
    english = [path for path in paths if not path.startswith(BLOG_ZH_PATH)]
    chinese = [path for path in paths if path.startswith(BLOG_ZH_PATH)]
    assert len(english) == len(snapshots) + 2
    # Every translated day also has its /blog/zh/ page, plus the zh index pair.
    assert report["zh_post_count"] > 0
    assert len(chinese) == report["zh_post_count"] + 2
    by_path = dict(entries)
    assert by_path["/blog/2026-07-23/"] == "2026-07-23"
    assert by_path["/blog/2026-09-01/"] == "2026-09-01"


def test_the_blog_feed_lists_every_post_and_is_self_describing():
    posts = build_posts([_snapshot(day) for day in _snapshot_days()])
    channel = blog_feed_tree(posts).getroot().find("channel")
    links = [item.find("link").text for item in channel.findall("item")]
    assert links == [post.canonical for post in posts]
    self_link = channel.find("{http://www.w3.org/2005/Atom}link")
    assert self_link.get("href") == SITE_URL + BLOG_FEED_PATH


def test_the_blog_feed_is_written_into_the_published_tree(tmp_path):
    snapshots = [_snapshot(day) for day in _snapshot_days()]
    write_blog_with_chrome(snapshots, tmp_path)
    channel = ET.parse(tmp_path / "blog" / "feed.xml").getroot().find("channel")
    assert len(channel.findall("item")) == len(snapshots)


def _cited_day() -> dict:
    """The newest snapshot whose briefing cites evidence by ID."""
    for day in reversed(_snapshot_days()):
        snapshot = _snapshot(day)
        citations = (snapshot.get("briefing") or {}).get("citations") or []
        if any(citation.get("id") for citation in citations):
            return snapshot
    raise AssertionError("no committed snapshot cites evidence by ID")


def test_cited_evidence_keeps_the_id_the_prose_refers_to():
    snapshot = _cited_day()
    citations = snapshot["briefing"]["citations"]
    body = build_post(snapshot).body_en
    for citation in citations:
        identifier = citation.get("id")
        if not identifier:
            continue
        assert f'<span class="blog-cite-id">{identifier}</span>' in body


def test_cited_ids_are_not_replaced_by_list_position():
    """A briefing can cite E011 without listing ten earlier records."""
    snapshot = _cited_day()
    identifiers = [
        citation["id"] for citation in snapshot["briefing"]["citations"] if citation.get("id")
    ]
    positions = [f"E{index:03d}" for index in range(1, len(identifiers) + 1)]
    if identifiers == positions:
        pytest.skip("this day's citation IDs happen to match their list positions")
    body = build_post(snapshot).body_en
    assert identifiers[-1] in body


def test_cited_statistics_show_the_registry_id():
    for day in reversed(_snapshot_days()):
        snapshot = _snapshot(day)
        stats = [
            stat
            for _, answer in _stored_answers(snapshot)
            for stat in answer.get("cited_stats") or []
            if stat.get("id")
        ]
        if not stats:
            continue
        body = build_post(snapshot).body_en
        for stat in stats:
            assert f'<span class="blog-cite-id">{stat["id"]}</span>' in body
        return
    pytest.skip("no committed snapshot cites a statistic by ID")


def _stored_answers(snapshot: dict) -> list[tuple[str, dict]]:
    return [
        (str(group.get("title") or ""), answer)
        for group in (snapshot.get("questions") or {}).get("groups") or []
        for answer in group.get("answers") or []
    ]


def test_a_chinese_brief_translates_the_fixed_question_prompts():
    for day in reversed(_snapshot_days()):
        snapshot = _snapshot(day)
        answers = _stored_answers(snapshot)
        post = build_post(snapshot)
        if not answers or post.body_zh is None:
            continue
        translated = [
            (title, answer)
            for title, answer in answers
            if title in _QUESTION_ZH or str(answer.get("question")) in _QUESTION_ZH
        ]
        assert translated, f"{day} stores no prompt the dashboard translates"
        for title, answer in translated:
            for english in (title, str(answer.get("question"))):
                if english in _QUESTION_ZH:
                    assert _QUESTION_ZH[english] in post.body_zh
                    assert f"<h3>{english}</h3>" not in post.body_zh
        return
    pytest.skip("no committed snapshot pairs stored answers with a translation")


def test_question_translations_match_the_dashboard_table():
    """One prompt cannot read one way on the dashboard and another on the blog."""
    app_js = (Path(__file__).resolve().parents[1] / "site" / "assets" / "app.js").read_text(
        encoding="utf-8"
    )
    for english, chinese in _QUESTION_ZH.items():
        match = re.search(rf'"{re.escape(english)}":\s*\n?\s*"([^"]+)"', app_js)
        assert match, f"the dashboard does not translate {english!r}"
        assert match.group(1) == chinese


def _nav_targets(fragment: str) -> list[str]:
    """Href sequence of a section nav; the SPA's Today button maps to ``/``."""
    nav = re.search(r'<nav class="view-nav".*?</nav>', fragment, re.S).group(0)
    targets = []
    for match in re.finditer(r"<(a|button)\b([^>]*)>", nav):
        tag, attrs = match.group(1), match.group(2)
        href = re.search(r'href="([^"]*)"', attrs)
        if tag == "a":
            assert href, f"nav anchor without href: {match.group(0)!r}"
            targets.append(href.group(1))
        else:
            view = re.search(r'data-view="([^"]*)"', attrs)
            assert view and view.group(1) in _TODAY_HREFS, attrs
            targets.append(_TODAY_HREFS[view.group(1)])
    return targets


def test_blog_nav_lists_the_same_sections_in_the_same_order_as_the_dashboard(tmp_path):
    # The nav is extracted from site/index.html, not restated; this fails
    # loudly if the extractor breaks or the dashboard grows a section the
    # blog silently stops carrying.
    dashboard_targets = _nav_targets(DASHBOARD_HTML)
    assert dashboard_targets, "the extractor found no nav in site/index.html"
    write_blog_with_chrome([_briefed(), _legacy()], tmp_path)
    page = (tmp_path / "blog" / "2026-08-30" / "index.html").read_text(encoding="utf-8")
    assert _nav_targets(page) == dashboard_targets
    assert 'class="nav-active" aria-current="page" href="/blog/"' in page


def test_blog_index_leads_with_one_title_without_repeating_its_metadata(tmp_path):
    write_blog_with_chrome([_briefed(), _legacy()], tmp_path)
    page = (tmp_path / "blog" / "index.html").read_text(encoding="utf-8")
    hero = re.search(r'<header class="blog-hero">.*?</header>', page, re.S).group(0)
    assert hero.count("<h1") == 1
    assert "Daily brief" not in hero
    assert "One page per collection day" not in hero
    assert "collection days" not in hero


def test_a_brief_states_the_day_once_and_opens_on_its_own_text(tmp_path):
    """The heading is the hero. Everything that echoed it is gone.

    The kind, the date and the opening paragraph were each printed twice: an
    eyebrow above a title that begins with the same words, a date line under a
    title that ends with the same date, a fixed tag row repeating the kind a
    third time, and a lede that was the first briefing paragraph clipped
    mid-sentence a screen above the full version of itself.
    """
    from benchmark_radar.blog_lead import ABOUT

    write_blog_with_chrome([_briefed()], tmp_path)
    page = (tmp_path / "blog" / "2026-08-30" / "index.html").read_text(encoding="utf-8")
    hero = re.search(r'<header class="blog-hero">.*?</header>', page, re.S).group(0)
    assert hero.count("<h1") == 1
    for echo in ('class="eyebrow"', 'class="blog-lede"', 'class="blog-meta"', "<time"):
        assert echo not in hero, echo

    post = build_post(_briefed())
    # The summary is still written, for the search result and the feed. It is
    # the page it summarizes that does not need a preview of itself, so its
    # opening words are now read once, in the paragraph they were clipped from.
    assert f'<meta name="description" content="{esc(post.description)}"' in page
    # A short day's description ends with what every brief is (#1107),
    # which the page does not repeat; the day's own words are read once.
    opening = post.description.split("…")[0].split(ABOUT[:30])[0].strip()
    assert len(opening) > 40
    read = _readable_text(page)
    assert read.count(opening) == 1
    # The date survives for machines, which is the reader the date line served.
    posting = next(payload for payload in _schemas(page) if payload.get("@type") == "BlogPosting")
    assert posting["datePublished"] == post.published


def test_a_blog_card_is_a_title_and_what_the_day_found(tmp_path):
    """Two elements per card, and only one of them repeats across the list."""
    write_blog_with_chrome([_briefed(), _legacy()], tmp_path)
    page = (tmp_path / "blog" / "index.html").read_text(encoding="utf-8")
    card = re.search(r'<article class="blog-card">.*?</article>', page, re.S).group(0)
    post = build_post(_briefed())
    assert f'<h2><a href="{post.path}">{esc(post.title)}</a></h2>' in card
    assert f"<p>{esc(post.description)}</p>" in card
    # The title already carries both, so neither is printed beside it.
    assert "<time" not in card
    assert "blog-chip" not in card


def test_dashboard_and_blog_share_the_reduced_chrome_contract(tmp_path):
    write_blog_with_chrome([_briefed()], tmp_path)
    page = (tmp_path / "blog" / "2026-08-30" / "index.html").read_text(encoding="utf-8")
    for document in (DASHBOARD_HTML, page):
        header = re.search(r'<header class="masthead".*?</header>', document, re.S).group(0)
        assert document.count('<nav class="view-nav"') == 1
        assert '<nav class="view-nav"' in header
        numbered = []
        for anchor in re.finditer(r"<a\b([^>]*)>(.*?)</a>", header, re.S):
            if "data-count" not in anchor.group(2):
                continue
            badge_id = re.search(r'id="([^"]+)"', anchor.group(1))
            assert badge_id
            numbered.append(badge_id.group(1))
        assert numbered == ["badge-stars"]


def test_blog_fetches_only_the_star_count_like_the_dashboard():
    script = (SITE_DIR / "assets" / "blog.js").read_text(encoding="utf-8")
    assert "repo.stargazers_count" in script
    assert "repo.forks_count" not in script
    assert "api.github.com/search/issues" not in script


def test_every_brief_carries_the_footer_email_signup(tmp_path):
    """The blog has no app.js, so the signup must work as a plain form post."""
    write_blog_with_chrome([_briefed()], tmp_path)
    page = (tmp_path / "blog" / "2026-08-30" / "index.html").read_text(encoding="utf-8")
    footer = page.split("<footer>", 1)[1].split("</footer>", 1)[0]
    assert '<form class="email-signup-form"' in footer
    assert 'method="post"' in footer
    assert 'name="email_address"' in footer
    assert "build-meta" not in footer


def test_a_missing_dashboard_source_fails_visibly(tmp_path):
    with pytest.raises(FileNotFoundError, match="dashboard source"):
        write_blog([_briefed()], tmp_path)


def test_the_extractor_fails_loudly_when_the_dashboard_changes_shape():
    with pytest.raises(ValueError, match="masthead"):
        extract_site_chrome("<html><body><p>no header here</p></body></html>")


def test_a_page_cannot_claim_a_section_the_dashboard_does_not_link_to():
    """The active entry is marked from the real nav, so it has to be in one.

    Both rows count: the masthead and the footer's link columns.
    A path in neither would leave the page with no current entry at all, which
    is the shape a silent miss takes, so it stops the build instead.
    """
    dashboard = Path("site/index.html").read_text(encoding="utf-8")
    marker = 'class="nav-active" aria-current="page"'
    for path in ("/trends/", "/publications/", "/about/", "/blog/", "/media/"):
        assert marker in extract_site_chrome(dashboard, active_path=path).header, path
    for path in ("/benchmarks/",):
        assert marker in extract_site_chrome(dashboard, active_path=path).footer, path
    with pytest.raises(ValueError, match="no longer links to"):
        extract_site_chrome(dashboard, active_path="/nowhere/")


def test_the_chrome_i18n_table_is_baked_from_app_js_for_chinese_readers(tmp_path):
    write_blog_with_chrome([_briefed()], tmp_path)
    page = (tmp_path / "blog" / "2026-08-30" / "index.html").read_text(encoding="utf-8")
    match = re.search(
        r'<script type="application/json" id="chrome-i18n">(.*?)</script>', page, re.S
    )
    assert match, "the baked chrome-i18n table is missing"
    table = json.loads(match.group(1))
    # Same reviewed strings the dashboard applies: the contact label, the
    # toggle states, and the badge aria templates.
    zh = parse_zh_table(APP_JS)
    for key in (
        "Accept",
        "Decline",
        "analytics-consent-text",
        "Contact",
        "Switch to English",
        "Star this repository on GitHub. {count} stars",
    ):
        assert table[key] == zh[key], key
    assert {key: zh[key] for key in table} == table


def _run_blog_language_harness(mode: str, target_lang: str, remember: bool = True) -> dict:
    import shutil
    import subprocess

    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    args = [
        node,
        "tests/render_blog_language_harness.mjs",
        mode,
        target_lang,
    ]
    if remember:
        args.append("remember")
    result = subprocess.run(args, capture_output=True, text=True, check=True)
    return json.loads(result.stdout)


def test_client_language_switch_keeps_untranslated_body_visible_while_translating_chrome():
    # When a post has no Chinese body translation, switching to Chinese must translate
    # the chrome (navbar, badges, footer) and update toggle state without hiding the English body.
    res = _run_blog_language_harness("untranslated", "zh")
    assert res["htmlLang"] == "zh-CN"
    assert res["enHidden"] is False
    assert res["zhHidden"] is None
    assert res["toggleAriaPressed"] == "true"
    assert res["toggleLabel"] == "EN"
    assert res["storedLang"] == "zh"
    assert res["contactText"] == "联系作者"


def test_an_english_related_post_opens_in_english_for_a_reader_who_saved_chinese():
    # The plain address would follow the saved choice and open in Chinese (#1590).
    saved = _run_blog_language_harness("related-saved", "en")
    assert saved["relatedHrefOnLoad"] == "/blog/other/?lang=en"

    # Without that choice the address stays plain, so each post keeps one address.
    plain = _run_blog_language_harness("untranslated", "zh")
    assert plain["relatedHrefOnLoad"] == "/blog/other/"
    # Choosing Chinese on a post without a translation leaves its English list shown.
    assert plain["relatedHref"] == "/blog/other/?lang=en"
    # The choice can also change in another tab, or before a reader comes back.
    for event in ("storage", "pageshow"):
        assert plain[f"relatedHrefOn_{event}"] == ["/blog/other/", "/blog/other/?lang=en"]


def test_client_language_switch_toggles_translated_body_between_en_and_zh():
    # When a post has both en and zh translations, switching to Chinese shows zh and hides en;
    # switching to English shows en and hides zh.
    zh_res = _run_blog_language_harness("translated", "zh")
    assert zh_res["htmlLang"] == "zh-CN"
    assert zh_res["enHidden"] is True
    assert zh_res["zhHidden"] is False
    assert zh_res["toggleAriaPressed"] == "true"
    assert zh_res["toggleLabel"] == "EN"
    assert zh_res["storedLang"] == "zh"
    assert zh_res["contactText"] == "联系作者"

    en_res = _run_blog_language_harness("translated", "en")
    assert en_res["htmlLang"] == "en"
    assert en_res["enHidden"] is False
    assert en_res["zhHidden"] is True
    assert en_res["toggleAriaPressed"] == "false"
    assert en_res["toggleLabel"] == "中"
    assert en_res["storedLang"] == "en"
    assert en_res["contactText"] == "Contact"


def test_client_malformed_chrome_i18n_logs_error_without_throwing():
    # If the baked chrome-i18n payload fails to parse, it logs with console.error,
    # keeps the page functional in English, and does not throw.
    res = _run_blog_language_harness("malformed-json", "zh")
    assert any("Failed to parse #chrome-i18n payload" in err for err in res["consoleErrors"])
    assert res["contactText"] == "Contact"


@pytest.mark.parametrize("mode", ["consent-query", "consent-saved"])
def test_deferred_consent_translates_and_preserves_privacy_link(mode):
    result = _run_blog_language_harness(mode, "zh")["consentResult"]
    assert result["labels"] == ["接受", "拒绝"]
    assert '<a href="https://privacy.microsoft.com/privacystatement">' in result["markup"]
    assert "隐私声明" in result["markup"]
    assert result["englishLabels"] == ["Accept", "Decline"]
    assert ">Privacy</a>" in result["englishMarkup"]


def test_translated_markup_cannot_add_elements_or_link_targets():
    """CodeQL #2: a translation string must not become arbitrary page markup."""
    markup = _run_blog_language_harness("consent-hostile", "zh")["consentResult"]["markup"]
    # The <img> and <script> stay literal text. The translated link relabels the
    # English page's privacy link; its javascript: href and onclick are ignored.
    assert markup == (
        '允许分析？&lt;img src=x onerror="alert(1)"&gt;'
        '<a href="https://privacy.microsoft.com/privacystatement">隐私声明</a>'
        "&lt;script&gt;alert(1)&lt;/script&gt;"
    )


def test_a_bilingual_brief_serves_one_h1(tmp_path):
    """#1066: both languages ship in one page; only the shown title is the h1."""
    write_blog_with_chrome([_briefed()], tmp_path)
    page = (tmp_path / "blog" / "2026-08-30" / "index.html").read_text(encoding="utf-8")
    assert page.count("<h1") == 1
    assert '<h1 class="blog-title">' in page
    assert '<h2 class="blog-title" lang="zh-Hans">' in page


def test_a_day_is_titled_after_its_lead_benchmark():
    """#593, #1107: the title leads with the date and topic, then names the
    day's lead benchmark and how many more picks there are, within 60
    characters; a day without a share block keeps its dated title."""
    from benchmark_radar.blog_lead import TITLE_LIMIT, _lead_titles, dated_title

    def day(*titles):
        return {"share": {"cards": [{"title": title} for title in titles]}}

    dated, dated_zh = dated_title("2026-11-03")
    lead = "MemHarmBench: Evaluating Cross-Session Prompt Injection in Memory-Persistent AI Agents"
    english, chinese = _lead_titles(day(lead, "b", "c", "d", "e"), "2026-11-03")
    assert english.startswith(dated + ": ") and english.endswith(" +4")
    assert "MemHarmBench" in english and len(english) <= TITLE_LIMIT
    assert chinese.startswith(dated_zh) and "MemHarmBench" in chinese
    # A single pick has no count.
    alone = _lead_titles(day(lead), "2026-11-03")[0]
    assert alone.startswith(dated) and "MemHarmBench" in alone and "+" not in alone
    # A repository title names the repository, as the Today card does.
    assert "ChartAct" in _lead_titles(day("chartact-benchmark/ChartAct", "x"), "2026-10-25")[0]
    # LaTeX and markup are stripped from the name.
    tex = _lead_titles(day("V$^3$AST-Bench: Video Benchmarks", "x"), "2026-10-27")[0]
    assert "V3AST-Bench" in tex and "$" not in tex and "^" not in tex
    # A math symbol in a name is written out, not dropped with its markup.
    for card, name in (
        ("$\\Delta\\tau$-Bench: x", "Δτ-Bench"),
        ("$\\tau$-Rec-Books: x", "τ-Rec-Books"),
        ("$\\mu$-Bench: x", "μ-Bench"),
    ):
        greek = _lead_titles(day(card, "x"), "2026-10-27")
        assert name in greek[0] and name in greek[1] and "\\" not in greek[0]
    # A bare repository slug does not lead when a later pick has a proper name.
    named = _lead_titles(day("owner/kusaal-wikipedia-benchmark", "AgentBench: x"), "2026-08-22")[0]
    assert "AgentBench" in named and "kusaal" not in named
    # A name that cannot fit whole is never clipped: a later pick that fits
    # leads instead, and with no such pick the title is the date and topic.
    long = "A very long benchmark title without any clause break " * 2
    assert "ShortBench" in _lead_titles(day(long, "ShortBench: y"), "2026-11-03")[0]
    assert _lead_titles(day(long), "2026-11-03")[0] == dated
    # An earlier pick that fits only without its count still leads: picks are
    # tried in order, each with the count and then without it.
    fits_alone = "Training Data Size Matters"
    earlier = _lead_titles(day(fits_alone, "Short", "c", "d", "e", "f", "g"), "2026-09-13")[0]
    assert fits_alone in earlier and "Short" not in earlier and "+" not in earlier
    # An underscore-joined repository name is a slug, not a proper name.
    slugs = _lead_titles(day("agent-eval-platform", "owner/logic_conflict"), "2026-09-27")[0]
    assert "agent-eval-platform" in slugs and "logicconflict" not in slugs
    assert "logic_conflict" in _lead_titles(day("owner/logic_conflict"), "2026-09-27")[0]
    # A one-word lower-case repository is a slug too; a later proper name leads.
    repo = _lead_titles(day("devashish-1305/repo2bench", "Era by Eon", "c"), "2026-09-26")[0]
    assert "Era by Eon" in repo and "repo2bench" not in repo
    # So is one with a release version.
    for release in ("NVIDIA/garak v0.17.1", "UKGovernmentBEIS/inspect_ai 0.3.278"):
        versioned = _lead_titles(day(release, "DialFork", "c"), "2026-10-17")[0]
        assert "DialFork" in versioned and "garak" not in versioned and "inspect" not in versioned
    # A slug leads when no proper name fits.
    long_name = "Benchmarking LLM Judges for Voice-Agent Evaluation"
    fallback = _lead_titles(day(long_name, "open-compass/opencompass 0.5.4"), "2026-08-27")[0]
    assert fallback.startswith(dated_title("2026-08-27")[0])
    assert "opencompass 0.5.4" in fallback and fallback.endswith("+1")
    assert long_name not in fallback and len(fallback) <= TITLE_LIMIT
    # A repository name with capitals stays a proper name.
    assert "ChartAct" in _lead_titles(day("x/ChartAct", "Era by Eon"), "2026-09-26")[0]
    assert _lead_titles({"share": {}}, "2026-11-03") is None
    assert _lead_titles({}, "2026-11-03") is None


def test_every_brief_title_and_description_fits_a_search_result():
    """#1107: every committed day's brief title stays within 60 characters
    before the site suffix with no LaTeX, backslash or clipped phrase, and its
    meta description is a full 140 to 160 characters."""
    from benchmark_radar.blog import build_posts
    from benchmark_radar.blog_lead import DESCRIPTION_LIMIT, DESCRIPTION_MINIMUM, TITLE_LIMIT
    from benchmark_radar.snapshots import load_snapshots

    posts = build_posts(load_snapshots(Path("data/snapshots")))
    assert posts
    for post in posts:
        assert len(post.title) <= TITLE_LIMIT, post.title
        assert not set(post.title) & set("$\\…"), post.title
        length = len(post.description)
        assert DESCRIPTION_MINIMUM <= length <= DESCRIPTION_LIMIT, (post.slug, post.description)
    assert len({post.title for post in posts}) == len(posts)


def test_the_description_comes_from_the_first_picks_summaries():
    """#1107: the meta description is built from the first two or three picks'
    one-line summaries, clipped at a word to 160 characters, and never shorter
    than 140 characters."""
    from benchmark_radar.blog_lead import (
        ABOUT,
        DESCRIPTION_LIMIT,
        DESCRIPTION_MINIMUM,
        lead_description,
    )

    picks = [
        ("AlphaBench", "u", "AlphaBench tests whether agents plan alpha tasks. It has 100 tasks."),
        ("BetaBench", "u", "BetaBench measures beta reasoning across languages."),
        ("GammaBench", "u", "GammaBench audits gamma scores on held-out splits."),
        ("DeltaBench", "u", "DeltaBench tests delta."),
    ]
    text = lead_description(picks)
    assert "AlphaBench tests whether" in text and "GammaBench" in text
    # One sentence per pick, and no more than three picks, once that reaches 140.
    assert "100 tasks" not in text and "DeltaBench" not in text
    clipped = lead_description([("A", "u", "word " * 60)])
    assert len(clipped) <= DESCRIPTION_LIMIT and clipped.endswith("…")
    # A short day keeps collecting: the rest of its summaries, the fallback,
    # then what every brief is.
    short = lead_description([("Alpha", "u", "Alpha shipped.")], "Fallback text.")
    assert short.startswith("Alpha shipped. Fallback text. ")
    tail = short.removeprefix("Alpha shipped. Fallback text. ").removesuffix("…")
    assert ABOUT.startswith(tail)
    assert DESCRIPTION_MINIMUM <= len(short) <= DESCRIPTION_LIMIT
    detail = " ".join(f"Detail {n} is here." for n in range(10))
    rest = lead_description([("A", "u", "Alpha shipped. " + detail)])
    assert rest.startswith("Alpha shipped. Detail 0 is here.") and ABOUT[:20] not in rest
    assert len(rest) >= DESCRIPTION_MINIMUM
    empty = lead_description([("A", "u", "")])
    assert empty == ABOUT and len(empty) >= DESCRIPTION_MINIMUM
    # A fallback that repeats a pick's summary is not added twice.
    once = lead_description([("A", "u", "Alpha shipped.")], "Alpha shipped. It has 9 tasks.")
    assert once.count("Alpha shipped.") == 1 and "It has 9 tasks." in once
    # A summary that happens to be part of ABOUT is not a repeat of it.
    word = ABOUT.split()[0]
    padded = lead_description([("A", "u", word)])
    assert padded.startswith(word) and DESCRIPTION_MINIMUM <= len(padded) <= DESCRIPTION_LIMIT
    assert DESCRIPTION_MINIMUM <= len(once) <= DESCRIPTION_LIMIT
    # A long first summary does not crowd out the second and third picks.
    long_picks = [
        ("A", "u", "AlphaBench " + "measures planning " * 12 + "."),
        ("B", "u", "BetaBench tests retrieval."),
        ("C", "u", "GammaBench " + "audits grading " * 12 + "."),
    ]
    shared = lead_description(long_picks)
    assert "AlphaBench" in shared and "BetaBench tests retrieval." in shared
    assert "GammaBench" in shared
    assert DESCRIPTION_MINIMUM <= len(shared) <= DESCRIPTION_LIMIT
    # A long unbroken token is cut mid-token rather than dropped whole.
    token = lead_description([("A", "u", "See " + "x" * 200 + ".")])
    assert token.startswith("See xxx") and DESCRIPTION_MINIMUM <= len(token) <= DESCRIPTION_LIMIT


def test_a_cited_benchmark_links_to_its_page_only_by_exact_url():
    """#593: a source that is exactly one catalog record links its benchmark page."""
    from benchmark_radar.blog_content import _sources_section

    sources = (
        ("E001", "GPQA", "https://arxiv.org/abs/2311.12022"),
        ("E002", "Other", "https://example.org/x"),
    )
    html = _sources_section(
        sources,
        "en",
        {"https://arxiv.org/abs/2311.12022": "gpqa_diamond", "https://example.org/x": "../bad"},
    )
    assert html.count('class="blog-benchmark-link"') == 1
    assert 'href="/benchmarks/gpqa_diamond/"' in html
    assert "../bad" not in html
    assert "blog-benchmark-link" not in _sources_section(sources, "en")
    assert "Benchmark 页面" in _sources_section(sources, "zh", {sources[0][2]: "gpqa_diamond"})


def test_a_day_before_share_blocks_is_titled_by_the_share_rule():
    """Share blocks start on 2026-10-25; older days get the pick the share step
    would make, so their titles name a benchmark instead of a date (#593)."""
    from benchmark_radar.blog_lead import _lead_titles

    day = {
        "date": "2026-09-01",
        "evidence_items": [
            {
                "title": "Low: a lower-scored release",
                "url": "https://example.org/low",
                "total_score": 40,
                "event_kind": "released",
                "recommended": True,
                "suppression_reasons": [],
                "source": "arXiv",
                "source_id": "low",
            },
            {
                "title": "TopBench: the highest-scored release",
                "url": "https://example.org/top",
                "total_score": 90,
                "event_kind": "released",
                "recommended": True,
                "suppression_reasons": [],
                "source": "arXiv",
                "source_id": "top",
            },
        ],
    }
    title = _lead_titles(day, "2026-09-01", [day])[0]
    assert "TopBench" in title and title.endswith(" +1")
    # Without the other days, a day with no briefing keeps its dated title.
    assert _lead_titles(day, "2026-09-01") is None


def test_the_headline_benchmark_appears_in_the_post_body():
    """A day without a briefing lists only its first ten evidence records, so a
    top-scored release past them was named in the title and shown nowhere."""
    from benchmark_radar.blog_content import build_post

    def item(name, score):
        return {
            "title": f"{name}: a benchmark release",
            "url": f"https://example.org/{name.lower()}",
            "total_score": score,
            "event_kind": "released",
            "recommended": True,
            "suppression_reasons": [],
            "source": "arXiv",
            "source_id": name,
        }

    filler = [item(f"Filler{n}", 10) for n in range(10)]
    day = {"date": "2026-07-28", "evidence_items": [*filler, item("TopBench", 90)]}
    post = build_post(day, {"https://example.org/topbench": "topbench"}, [day])
    assert "TopBench" in post.title
    body = _text(post.body_en)
    assert "TopBench: a benchmark release" in body
    assert body.index("Featured on this day") < body.index("What the radar collected")
    assert 'href="/benchmarks/topbench/"' in post.body_en


# --- Chinese pages and feed (issue #1538) -----------------------------------


def _meta(page: str, prop: str) -> str:
    match = re.search(rf'<meta (?:property|name)="{re.escape(prop)}" content="([^"]*)"', page)
    assert match, prop
    return match.group(1)


def test_a_translated_day_gets_its_own_chinese_page(tmp_path):
    write_blog_with_chrome([_briefed(status="insight"), _legacy()], tmp_path)
    post = build_post(_briefed(status="insight"))
    page = (tmp_path / "blog" / "zh" / "2026-08-30" / "index.html").read_text(encoding="utf-8")
    assert '<html lang="zh-Hans"' in page
    assert f"<title>{esc(post.title_zh)} | Benchmark Radar</title>" in page
    assert _meta(page, "og:title").startswith(esc(post.title_zh))
    assert "智能体成果占捕获信息流的 26%" in _meta(page, "og:description")
    assert f'rel="canonical" href="{post.zh_canonical}"' in page
    assert f'hreflang="en" href="{post.canonical}"' in page
    assert f'hreflang="zh-Hans" href="{post.zh_canonical}"' in page
    # The Chinese page shows the Chinese body only, as its one h1.
    assert 'data-lang-content="en"' not in page
    assert page.count("<h1") == 1
    # An untranslated day gets no Chinese page.
    assert not (tmp_path / "blog" / "zh" / "2026-07-23").exists()


def test_the_english_page_links_its_chinese_page_and_stays_bilingual(tmp_path):
    write_blog_with_chrome([_briefed(status="insight"), _legacy()], tmp_path)
    post = build_post(_briefed(status="insight"))
    page = (tmp_path / "blog" / "2026-08-30" / "index.html").read_text(encoding="utf-8")
    assert '<html lang="en">' in page
    assert f'hreflang="zh-Hans" href="{post.zh_canonical}"' in page
    assert 'data-lang-content="zh"' in page and 'data-lang-content="en"' in page
    legacy = (tmp_path / "blog" / "2026-07-23" / "index.html").read_text(encoding="utf-8")
    assert "hreflang" not in legacy


def test_the_chinese_index_lists_only_translated_days(tmp_path):
    report = write_blog_with_chrome([_briefed(status="insight"), _legacy()], tmp_path)
    index = (tmp_path / "blog" / "zh" / "index.html").read_text(encoding="utf-8")
    archive = (tmp_path / "blog" / "zh" / "archive" / "index.html").read_text(encoding="utf-8")
    assert '<html lang="zh-Hans"' in index
    for page in (index, archive):
        assert "/blog/zh/2026-08-30/" in page
        assert "/blog/zh/2026-07-23/" not in page
    assert report["zh_post_count"] == 1
    paths = [path for path, _ in report["sitemap_entries"]]
    assert {BLOG_ZH_PATH, "/blog/zh/archive/", "/blog/zh/2026-08-30/"} <= set(paths)
    english_index = (tmp_path / "blog" / "index.html").read_text(encoding="utf-8")
    assert f'href="{BLOG_ZH_PATH}"' in english_index


def test_the_chinese_feed_carries_chinese_titles_and_links(tmp_path):
    write_blog_with_chrome([_briefed(status="insight"), _legacy()], tmp_path)
    post = build_post(_briefed(status="insight"))
    channel = ET.parse(tmp_path / "blog" / "feed-zh.xml").getroot().find("channel")
    assert channel.find("language").text == "zh-CN"
    self_link = channel.find("{http://www.w3.org/2005/Atom}link")
    assert self_link.get("href") == SITE_URL + BLOG_ZH_FEED_PATH
    items = channel.findall("item")
    assert [item.find("link").text for item in items] == [post.zh_canonical]
    assert items[0].find("title").text == post.title_zh
    assert "26%" in items[0].find("description").text
    # The English feed is unchanged: every day, English links.
    english = ET.parse(tmp_path / "blog" / "feed.xml").getroot().find("channel")
    assert len(english.findall("item")) == 2
    assert english.find("language").text == "en"


def test_a_history_without_translations_writes_no_chinese_blog(tmp_path):
    report = write_blog_with_chrome([_legacy()], tmp_path)
    assert not (tmp_path / "blog" / "zh").exists()
    assert not (tmp_path / "blog" / "feed-zh.xml").exists()
    assert report["zh_post_count"] == 0


def test_a_chinese_page_opens_in_chinese_and_its_toggle_goes_to_english():
    res = _run_blog_language_harness("zh-page", "en")
    assert res["htmlLang"] == "zh-CN"
    assert res["enHidden"] is False  # the page's only (Chinese) block stays visible
    assert res["navigations"] == ["/blog/test/"]
    assert res["storedLang"] == "en"


def test_a_day_with_only_chinese_qa_gets_no_standalone_chinese_page(tmp_path):
    """A day whose briefing translation failed but whose Q&A succeeded must not
    publish a /blog/zh/ page full of English briefing bullets."""
    qa_only = _briefed(status="insight")
    qa_only["briefing"].pop("bullets_zh", None)
    qa_only["briefing"].pop("caveat_zh", None)
    report = write_blog_with_chrome([qa_only], tmp_path)
    assert report["zh_post_count"] == 0
    assert not (tmp_path / "blog" / "zh").exists()
    assert not (tmp_path / "blog" / "feed-zh.xml").exists()
    english = (tmp_path / "blog" / "2026-08-30" / "index.html").read_text(encoding="utf-8")
    # The inline toggle still exposes the translated Q&A, with no dangling hreflang.
    assert 'data-lang-content="zh"' in english
    assert "hreflang" not in english
