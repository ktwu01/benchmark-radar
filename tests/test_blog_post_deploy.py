"""A written post must deploy on its own, and must publish with content (#1571)."""

from __future__ import annotations

import re
from pathlib import Path

import yaml

from benchmark_radar.blog import write_blog
from benchmark_radar.blog_articles import load_articles

ROOT = Path(__file__).resolve().parent.parent
POSTS = ROOT / "data" / "blog_posts"


def test_a_post_only_change_triggers_the_pages_deploy():
    workflow = yaml.safe_load((ROOT / ".github/workflows/pages.yml").read_text())
    # PyYAML reads the bare key `on` as the boolean True.
    triggers = workflow.get("on") or workflow[True]
    assert "data/blog_posts/**" in triggers["push"]["paths"]


def test_every_committed_post_publishes_non_empty_pages_and_images(tmp_path):
    site = tmp_path / "site"
    (site / "assets").mkdir(parents=True)
    (site / "index.html").write_text(
        (ROOT / "site" / "index.html").read_text(encoding="utf-8"), encoding="utf-8"
    )
    (site / "assets" / "app.js").write_text(
        (ROOT / "site" / "assets" / "app.js").read_text(encoding="utf-8"), encoding="utf-8"
    )
    write_blog([], site, articles_dir=POSTS)
    for article in load_articles(POSTS):
        slug = article.post.slug
        routes = [site / "blog" / slug]
        if article.post.body_zh is not None:
            routes.append(site / "blog" / "zh" / slug)
        for route in routes:
            page = route / "index.html"
            assert page.is_file() and page.stat().st_size > 0, page
            for asset in article.assets:
                copied = route / asset.name
                assert copied.is_file() and copied.stat().st_size > 0, copied
            # Every image the page references sits beside it, not empty.
            for src in re.findall(r'<img src="([^"/:]+)"', page.read_text(encoding="utf-8")):
                assert (route / src).stat().st_size > 0, (route, src)
    empties = [p for p in (site / "blog").rglob("*") if p.is_file() and p.stat().st_size == 0]
    assert not empties
