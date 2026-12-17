"""Every blog post links to related posts in the reader's language (#1590)."""

import re
from pathlib import Path

from test_blog import APP_JS, DASHBOARD_HTML, _briefed
from test_blog_articles import _post

from benchmark_radar.blog import write_blog
from benchmark_radar.blog_related import RELATED_POST_LIMIT, rank_related
from benchmark_radar.blog_shell import BlogPost


def _blog_post(slug: str, text: str, published: str = "2026-11-01") -> BlogPost:
    return BlogPost(
        slug=slug,
        title=slug.title(),
        description="What it says.",
        published=published,
        updated=published,
        kind="article",
        tags=(),
        sources=(),
        body_en=f"<p>{text}</p>",
        body_zh=None,
        title_zh=None,
    )


def _written(root: Path, slug: str, text: str, *, zh: bool) -> None:
    folder = _post(root, slug, title=f"About {slug}", title_zh=f"关于 {slug}" if zh else "")
    (folder / "body.html").write_text(f"<p>{text}</p>", encoding="utf-8")
    if zh:
        (folder / "body.zh.html").write_text("<p>正文。</p>", encoding="utf-8")


def _related_lists(page: str) -> list[str]:
    """Each related-posts list on a page, in reading order."""
    return re.findall(r"<section\b[^>]* data-related-posts>.*?</section>", page, re.S)


def _links(related_list: str) -> list[str]:
    return re.findall(r'href="([^"]+)"', related_list)


def test_posts_that_name_the_same_uncommon_thing_are_the_closest():
    ranked = rank_related(
        [
            _blog_post("lecture", "A benchmark lecture about terminal-bench and agents."),
            _blog_post("sales", "A benchmark of sales calls. See E011, S012."),
            _blog_post("protein", "A benchmark of protein folding. Evidence: E011, S012."),
            _blog_post("guide", "A benchmark guide to terminal-bench questions."),
            _blog_post("enzyme", "A benchmark of enzyme folding."),
        ]
    )
    assert [post.slug for post in ranked["lecture"]][0] == "guide"
    assert [post.slug for post in ranked["guide"]][0] == "lecture"
    # A citation is a position in one day's list, not a shared subject.
    assert [post.slug for post in ranked["protein"]][0] == "enzyme"
    assert all(slug not in [post.slug for post in related] for slug, related in ranked.items())


def test_the_only_two_posts_are_related_to_each_other():
    # Every word they share is then a word that all posts use.
    ranked = rank_related(
        [_blog_post("lecture", "About terminal-bench."), _blog_post("guide", "On terminal-bench.")]
    )
    assert {slug: [post.slug for post in related] for slug, related in ranked.items()} == {
        "lecture": ["guide"],
        "guide": ["lecture"],
    }


def test_of_two_equally_close_posts_the_newer_leads():
    # write_blog passes the newest post first.
    ranked = rank_related(
        [
            _blog_post("newer", "About terminal-bench."),
            _blog_post("older", "About terminal-bench."),
            _blog_post("guide", "About terminal-bench."),
            _blog_post("other", "About nothing else."),
        ]
    )
    assert [post.slug for post in ranked["guide"]] == ["newer", "older", "other"]


def test_each_page_links_related_posts_in_its_own_language(tmp_path):
    posts = tmp_path / "posts"
    for slug in ("alpha", "bravo", "charlie", "delta", "echo"):
        # bravo is the closest to alpha, and has no Chinese page.
        shared = " Reward hacking." if slug in ("alpha", "bravo") else ""
        text = f"Notes on terminal-bench verifiers.{shared}"
        _written(posts, slug, text, zh=slug != "bravo")
    report = write_blog(
        [_briefed()], tmp_path, dashboard_html=DASHBOARD_HTML, app_js=APP_JS, articles_dir=posts
    )
    blog = report["output_dir"]

    # The English page carries both languages behind its toggle, one list each.
    page = (blog / "alpha" / "index.html").read_text(encoding="utf-8")
    english, chinese = map(_links, _related_lists(page))
    assert english[0] == "/blog/bravo/"
    assert all(not link.startswith("/blog/zh/") for link in english)
    assert chinese and all(link.startswith("/blog/zh/") for link in chinese)
    [alone] = _related_lists((blog / "zh" / "alpha" / "index.html").read_text(encoding="utf-8"))
    assert _links(alone) == chinese
    # These posts store no Chinese summary, so no English one stands in for it.
    assert "What it says." not in alone
    for links in (english, chinese):
        assert len(links) == len(set(links)) == RELATED_POST_LIMIT
        assert not any("/alpha/" in link for link in links)
        # A Chinese reader is never sent to bravo, whose Chinese page does not exist.
        assert all((tmp_path / link.strip("/") / "index.html").is_file() for link in links)


def test_a_new_post_appears_on_an_older_post_without_editing_it(tmp_path):
    posts = tmp_path / "posts"
    _written(posts, "older", "Notes on terminal-bench verifiers.", zh=False)

    def links() -> list[list[str]]:
        report = write_blog(
            [_briefed()], tmp_path, dashboard_html=DASHBOARD_HTML, app_js=APP_JS, articles_dir=posts
        )
        page = report["output_dir"] / "older" / "index.html"
        return [_links(found) for found in _related_lists(page.read_text(encoding="utf-8"))]

    assert all("/blog/newer/" not in section for section in links())
    _written(posts, "newer", "More on terminal-bench verifiers.", zh=False)
    assert links()[0][0] == "/blog/newer/"
