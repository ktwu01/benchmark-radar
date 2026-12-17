"""Publish one page per collection day under /blog/.

The site already had two ways to look at the daily corpus: the dashboard's
Today view, which shows one day at a time behind JavaScript, and feed.xml,
which lists a one-line count summary per day. Neither is a page. The briefing
text, the six question answers, the cited statistics and the counter-views that
the pipeline writes into every snapshot were stored and never displayed
anywhere a reader or a crawler could reach them, so the most readable thing the
project produces was also its least visible.

This module gives each committed snapshot a URL. Every page is derived from the
snapshot and only from the snapshot, so the output directory is generated,
gitignored, and replaced wholesale on each build rather than patched. A day
that leaves the history loses its page in the same run, which is why the whole
tree is staged and swapped instead of written in place: a half-written blog
that still serves last build's pages under this build's sitemap is worse than
no blog.

Calendar days with no snapshot get no page. Inventing an empty post for a day
the collector did not run would put a URL in the sitemap that reports nothing,
and the gap in the archive is itself accurate: it says the radar did not
collect that day.
"""

from __future__ import annotations

import shutil
from datetime import UTC, date, datetime, time
from email.utils import format_datetime
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from .blog_articles import load_articles
from .blog_content import build_post
from .blog_related import rank_related, related_section
from .blog_shell import (
    BLOG_ARCHIVE_PATH,
    BLOG_FEED_PATH,
    BLOG_PATH,
    BLOG_ZH_FEED_PATH,
    BLOG_ZH_PATH,
    BlogPost,
    SiteChrome,
    chrome_i18n_table,
    extract_site_chrome,
    language_alternates,
    language_body,
    render_page,
)
from .blog_zh import ZH_INDEX_DESCRIPTION, write_zh_pages
from .feed import ATOM_NAMESPACE, SITE_URL
from .site_shell import breadcrumb_schema, esc, organization_reference, webpage_schema

LATEST_POST_LIMIT = 30

_INDEX_TITLE = "AI benchmark daily brief | Benchmark Radar"
_INDEX_HEADING = "What changed in AI evaluation, and why it matters"
_INDEX_DESCRIPTION = (
    "One page per collection day: what new benchmarks and evaluations appeared, "
    "how strong the evidence was, and which claims the record does not support."
)
_ARCHIVE_TITLE = "Daily brief archive | Benchmark Radar"
_ARCHIVE_HEADING = "Every collection day on record"
_ARCHIVE_DESCRIPTION = (
    "The complete archive of Benchmark Radar daily briefs, one page for every "
    "day the radar collected evidence."
)


def _post_page(
    post: BlogPost,
    chrome: SiteChrome,
    chrome_i18n: dict[str, str],
    related: list[BlogPost],
) -> str:
    """One brief, with the day's facts stated once each.

    The heading is the whole hero. What used to sit around it said the same
    things over again: an eyebrow reading "Daily brief" above a title beginning
    "Daily AI benchmark brief", the date under a title that ends with the date,
    a tag row hardcoded to the same three words on every post, and a lede that
    was the first briefing paragraph clipped mid-sentence, printed a screen
    above the full version of itself. The description still goes out as the
    meta description and to the feed, which is where a clipped summary belongs:
    a reader who is here does not need a preview of the text in front of them.
    """

    body = language_body(post, "en", post.body_en + related_section(related, "en"), hidden=False)
    if post.body_zh is not None:
        body += language_body(
            post, "zh", post.body_zh + related_section(related, "zh"), hidden=True
        )
    posting = {
        "@context": "https://schema.org",
        "@type": "BlogPosting",
        "@id": post.canonical,
        "headline": post.title,
        "description": post.description,
        "url": post.canonical,
        "mainEntityOfPage": post.canonical,
        "datePublished": post.published,
        "dateModified": post.updated,
        "inLanguage": ["en", "zh-Hans"] if post.translated else "en",
        "author": {"@type": "Organization", "name": "Benchmark Radar"},
        "publisher": organization_reference(),
        "isPartOf": {
            "@type": "Blog",
            "@id": f"{SITE_URL}{BLOG_PATH}#blog",
            "name": "Benchmark Radar blog",
            "url": SITE_URL + BLOG_PATH,
        },
        "citation": [url for _, _, url in post.sources],
        "keywords": list(post.tags),
    }
    return render_page(
        title=f"{post.title} | Benchmark Radar",
        description=post.description,
        canonical=post.canonical,
        body=body,
        chrome=chrome,
        chrome_i18n=chrome_i18n,
        schemas=(
            posting,
            breadcrumb_schema(
                ("Benchmark Radar", f"{SITE_URL}/"),
                ("Blog", SITE_URL + BLOG_PATH),
                (post.title, post.canonical),
                canonical=post.canonical,
            ),
        ),
        og_type="article",
        alternates=language_alternates(post),
    )


def _post_card(post: BlogPost) -> str:
    """One day in the list: what it was, and what it found.

    The title already carries the kind and the date, so the chip that repeated
    the kind and the column that repeated the date are gone. The summary is the
    only line that differs from one card to the next, and it now sits second
    rather than fourth.
    """
    return f"""<li><article class="blog-card">
  <h2><a href="{esc(post.path)}">{esc(post.title)}</a></h2>
  <p>{esc(post.description)}</p>
</article></li>"""


def _index_page(
    posts: list[BlogPost],
    *,
    archive: bool,
    chrome: SiteChrome,
    chrome_i18n: dict[str, str],
    has_zh: bool = False,
) -> str:
    canonical = SITE_URL + (BLOG_ARCHIVE_PATH if archive else BLOG_PATH)
    shown = posts if archive else posts[:LATEST_POST_LIMIT]
    cards = "".join(_post_card(post) for post in shown) or (
        '<li class="blog-panel">No collection days are on record yet.</li>'
    )
    if archive:
        title, heading, description = _ARCHIVE_TITLE, _ARCHIVE_HEADING, _ARCHIVE_DESCRIPTION
        action = f'<a class="secondary-link" href="{BLOG_PATH}">Latest briefs</a>'
        crumb = "Blog archive"
    else:
        title, heading, description = _INDEX_TITLE, _INDEX_HEADING, _INDEX_DESCRIPTION
        action = f'<a class="secondary-link" href="{BLOG_ARCHIVE_PATH}">Full archive</a>'
        crumb = "Blog"
    details = ""
    if archive:
        details = (
            f'<p class="blog-lede">{esc(description)}</p>'
            f'<p class="blog-meta">{len(posts)} collection days</p>'
        )
    if has_zh:
        action += f'\n    <a class="secondary-link" href="{BLOG_ZH_PATH}" lang="zh-Hans">中文</a>'
    body = f"""<header class="blog-hero">
  <h1>{esc(heading)}</h1>{details}
  <div class="blog-actions">{action}
    <a class="secondary-link" href="{BLOG_FEED_PATH}">RSS</a></div>
</header>
<ol class="blog-index">{cards}</ol>"""
    item_list = {
        "@context": "https://schema.org",
        "@type": "ItemList",
        "itemListElement": [
            {"@type": "ListItem", "position": index, "url": post.canonical}
            for index, post in enumerate(shown, start=1)
        ],
    }
    return render_page(
        title=title,
        description=description,
        canonical=canonical,
        body=body,
        chrome=chrome,
        chrome_i18n=chrome_i18n,
        schemas=(
            webpage_schema(title=title, description=description, canonical=canonical),
            item_list,
            breadcrumb_schema(
                ("Benchmark Radar", f"{SITE_URL}/"),
                (crumb, canonical),
                canonical=canonical,
            ),
        ),
    )


def blog_feed_tree(posts: list[BlogPost], *, zh: bool = False) -> ET.ElementTree:
    """A feed of the blog itself, separate from the site feed.

    ``/feed.xml`` publishes one count summary per collection day and points at
    the dashboard. This one points at the written pages and carries their
    descriptions, so a subscriber to either gets what that feed promised
    instead of two feeds racing to describe the same days differently.

    ``zh`` builds ``feed-zh.xml``: the translated posts only, with Chinese
    titles and descriptions and links to their /blog/zh/ pages.
    """
    if zh:
        posts = [post for post in posts if post.has_zh_page]
    root = ET.Element("rss", {"version": "2.0"})
    channel = ET.SubElement(root, "channel")
    ET.SubElement(channel, "title").text = (
        "Benchmark Radar 每日简报" if zh else "Benchmark Radar daily brief"
    )
    ET.SubElement(channel, "link").text = SITE_URL + (BLOG_ZH_PATH if zh else BLOG_PATH)
    ET.SubElement(channel, "description").text = ZH_INDEX_DESCRIPTION if zh else _INDEX_DESCRIPTION
    ET.SubElement(channel, "language").text = "zh-CN" if zh else "en"
    ET.SubElement(
        channel,
        f"{{{ATOM_NAMESPACE}}}link",
        {
            "href": SITE_URL + (BLOG_ZH_FEED_PATH if zh else BLOG_FEED_PATH),
            "rel": "self",
            "type": "application/rss+xml",
        },
    )
    if posts:
        newest = max(date.fromisoformat(post.updated) for post in posts)
        ET.SubElement(channel, "lastBuildDate").text = format_datetime(
            datetime.combine(newest, time.min, tzinfo=UTC), usegmt=True
        )
    for post in posts:
        published = datetime.combine(date.fromisoformat(post.published), time.min, tzinfo=UTC)
        item = ET.SubElement(channel, "item")
        link = post.zh_canonical if zh else post.canonical
        title = (post.title_zh or post.title) if zh else post.title
        description = (post.description_zh or post.description) if zh else post.description
        ET.SubElement(item, "title").text = title
        ET.SubElement(item, "link").text = link
        ET.SubElement(item, "guid", {"isPermaLink": "true"}).text = link
        ET.SubElement(item, "pubDate").text = format_datetime(published, usegmt=True)
        ET.SubElement(item, "description").text = description
    return ET.ElementTree(root)


def build_posts(
    snapshots: list[dict[str, Any]], catalog_pages: dict[str, str] | None = None
) -> list[BlogPost]:
    """One post per snapshot, newest first, with duplicate days rejected."""
    posts = [build_post(snapshot, catalog_pages, snapshots) for snapshot in snapshots]
    slugs = [post.slug for post in posts]
    duplicates = sorted({slug for slug in slugs if slugs.count(slug) > 1})
    if duplicates:
        raise ValueError(f"duplicate snapshot dates cannot share a blog URL: {duplicates}")
    posts.sort(key=lambda post: post.slug, reverse=True)
    return posts


def write_blog(
    snapshots: list[dict[str, Any]],
    site_dir: Path,
    *,
    dashboard_html: str | None = None,
    app_js: str | None = None,
    catalog_pages: dict[str, str] | None = None,
    articles_dir: Path | None = None,
) -> dict[str, Any]:
    """Write the whole blog tree atomically and report what it published.

    The chrome around every page is extracted from the dashboard source,
    ``site/index.html``, so the site has one masthead, nav, and footer rather
    than two drifting copies. The zh strings the chrome needs are baked from
    app.js's I18N table for the same reason. Tests pass both sources
    explicitly; the defaults read the committed files beside the output
    directory.
    """
    if dashboard_html is None:
        dashboard_source = site_dir / "index.html"
        if not dashboard_source.is_file():
            raise FileNotFoundError(
                "the blog chrome is extracted from the committed dashboard "
                f"source, which is missing at {dashboard_source}"
            )
        dashboard_html = dashboard_source.read_text(encoding="utf-8")
    if app_js is None:
        app_js_source = site_dir / "assets" / "app.js"
        if not app_js_source.is_file():
            raise FileNotFoundError(
                "the blog chrome translations are baked from the committed "
                f"app.js, which is missing at {app_js_source}"
            )
        app_js = app_js_source.read_text(encoding="utf-8")
    chrome = extract_site_chrome(dashboard_html)
    chrome_i18n = chrome_i18n_table(chrome, app_js)
    posts = build_posts(snapshots, catalog_pages)
    # Written posts sit in the same list as the daily briefs, ordered by the day
    # each was published, so the index and the feed read as one blog.
    articles = load_articles(articles_dir)
    taken = {post.slug for post in posts}
    clashes = sorted(article.post.slug for article in articles if article.post.slug in taken)
    if clashes:
        raise ValueError(f"a written post cannot reuse a brief's URL: {clashes}")
    posts = sorted(
        [*posts, *(article.post for article in articles)],
        key=lambda post: (post.published, post.slug),
        reverse=True,
    )
    assets = {article.post.slug: article.assets for article in articles}
    output_dir = site_dir / "blog"
    staging = site_dir / "blog.staging"
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    zh_posts = [post for post in posts if post.has_zh_page]
    has_zh = bool(zh_posts)
    (staging / "index.html").write_text(
        _index_page(posts, archive=False, chrome=chrome, chrome_i18n=chrome_i18n, has_zh=has_zh),
        encoding="utf-8",
    )
    archive_dir = staging / "archive"
    archive_dir.mkdir()
    (archive_dir / "index.html").write_text(
        _index_page(posts, archive=True, chrome=chrome, chrome_i18n=chrome_i18n, has_zh=has_zh),
        encoding="utf-8",
    )
    related = rank_related(posts)
    for post in posts:
        page_dir = staging / post.slug
        page_dir.mkdir()
        (page_dir / "index.html").write_text(
            _post_page(post, chrome, chrome_i18n, related[post.slug]), encoding="utf-8"
        )
        for asset in assets.get(post.slug, ()):
            shutil.copyfile(asset, page_dir / asset.name)
    tree = blog_feed_tree(posts)
    ET.indent(tree, space="  ")
    tree.write(staging / "feed.xml", encoding="utf-8", xml_declaration=True)
    zh_entries = write_zh_pages(
        zh_posts, staging, chrome=chrome, chrome_i18n=chrome_i18n, related=related
    )
    # The Chinese page of a written post sits at /blog/zh/<slug>/, so the
    # relative image paths in its body need the assets beside it too.
    for post in zh_posts:
        for asset in assets.get(post.slug, ()):
            shutil.copyfile(asset, staging / "zh" / post.slug / asset.name)
    if zh_posts:
        zh_tree = blog_feed_tree(posts, zh=True)
        ET.indent(zh_tree, space="  ")
        zh_tree.write(staging / "feed-zh.xml", encoding="utf-8", xml_declaration=True)

    if output_dir.exists():
        shutil.rmtree(output_dir)
    staging.rename(output_dir)

    lastmod = max((post.updated for post in posts), default=None)
    sitemap_entries: list[tuple[str, str | None]] = [
        (BLOG_PATH, lastmod),
        (BLOG_ARCHIVE_PATH, lastmod),
    ]
    sitemap_entries.extend((post.path, post.updated) for post in posts)
    sitemap_entries.extend(zh_entries)
    return {
        "post_count": len(posts),
        "zh_post_count": len(zh_posts),
        "page_count": len(posts) + 2 + len(zh_entries),
        "sitemap_entries": sitemap_entries,
        "output_dir": output_dir,
    }
