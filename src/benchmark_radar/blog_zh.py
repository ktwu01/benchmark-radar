"""Chinese pages for the daily brief blog: /blog/zh/ (issue #1538).

The English brief at /blog/YYYY-MM-DD/ carries its stored Chinese translation
as a hidden block behind the language toggle. A link to that page shared on
WeChat, Zhihu or X still unfurls with the English og:title and description
and opens in English, so a Chinese reader never sees the Chinese text first.
Each translated brief therefore also gets its own page in Chinese, with a
Chinese title, description and ``lang``, and hreflang links to the English
page. Only translated briefs get one: a Chinese page of English text would
be the mixed-language page this exists to avoid.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .blog_related import related_section
from .blog_shell import (
    BLOG_PATH,
    BLOG_ZH_ARCHIVE_PATH,
    BLOG_ZH_FEED_PATH,
    BLOG_ZH_PATH,
    BlogPost,
    SiteChrome,
    language_alternates,
    language_body,
    render_page,
)
from .feed import SITE_URL
from .site_shell import breadcrumb_schema, esc, organization_reference, webpage_schema

LATEST_ZH_POST_LIMIT = 30

ZH_INDEX_TITLE = "Benchmark Radar 每日简报 | 官方 AI 评测研究日志"
ZH_INDEX_HEADING = "Benchmark Radar 每日简报"
ZH_INDEX_DESCRIPTION = (
    "Benchmark Radar（benchmark-radar.org / BenchmarkRadar.ai）官方每日评测简报："
    "汇总新发布的 AI benchmark 与评测证据，明确标注记录边界与核验出处。"
)
ZH_ARCHIVE_TITLE = "每日简报归档 | Benchmark Radar"
ZH_ARCHIVE_HEADING = "每日简报完整归档"
ZH_ARCHIVE_DESCRIPTION = (
    "Benchmark Radar 官方中文每日简报完整归档，每个含中文译文的收录日独立成页。"
)
_FEED_TITLE_ZH = "Benchmark Radar 每日简报"
# A CJK character carries about a word, and search results show about 80.
_DESCRIPTION_LIMIT_ZH = 80


def zh_description(snapshot: dict[str, Any]) -> str:
    """The Chinese meta description, from the stored translation only."""
    briefing = snapshot.get("briefing")
    bullets_zh = (briefing.get("bullets_zh") if isinstance(briefing, dict) else None) or []
    if bullets_zh:
        text = " ".join(str(bullets_zh[0]).split(" Why it matters:", 1)[0].split())
        # Chinese has no word spaces to cut at, so the cut is by character.
        if len(text) > _DESCRIPTION_LIMIT_ZH:
            text = text[: _DESCRIPTION_LIMIT_ZH - 1] + "…"
        return text
    evidence = snapshot.get("evidence_items") or []
    sources = {str(item.get("source") or "") for item in evidence if item.get("source")}
    return (
        f"Benchmark Radar 在 {snapshot.get('date')} 从 {len(sources)} 个来源"
        f"收录了 {len(evidence)} 条证据观测。"
    )


def _zh_post_page(
    post: BlogPost,
    chrome: SiteChrome,
    chrome_i18n: dict[str, str],
    related: list[BlogPost],
) -> str:
    title = post.title_zh or post.title
    description = post.description_zh or post.description
    canonical = post.zh_canonical
    posting = {
        "@context": "https://schema.org",
        "@type": "BlogPosting",
        "@id": canonical,
        "headline": title,
        "description": description,
        "url": canonical,
        "mainEntityOfPage": canonical,
        "datePublished": post.published,
        "dateModified": post.updated,
        "inLanguage": "zh-Hans",
        "author": organization_reference(),
        "publisher": organization_reference(),
        "isPartOf": {
            "@type": "Blog",
            "@id": f"{SITE_URL}{BLOG_ZH_PATH}#blog",
            "name": _FEED_TITLE_ZH,
            "url": SITE_URL + BLOG_ZH_PATH,
        },
        "translationOfWork": {"@id": post.canonical},
        "citation": [url for _, _, url in post.sources],
        "keywords": list(post.tags),
    }
    return render_page(
        title=f"{title} | Benchmark Radar",
        description=description,
        canonical=canonical,
        body=language_body(
            post, "zh", (post.body_zh or "") + related_section(related, "zh"), hidden=False
        ),
        chrome=chrome,
        chrome_i18n=chrome_i18n,
        schemas=(
            posting,
            breadcrumb_schema(
                ("Benchmark Radar", f"{SITE_URL}/"),
                ("中文简报", SITE_URL + BLOG_ZH_PATH),
                (title, canonical),
                canonical=canonical,
            ),
        ),
        og_type="article",
        html_lang="zh-Hans",
        page_lang="zh",
        alternates=language_alternates(post),
        feed_path=BLOG_ZH_FEED_PATH,
        feed_title=_FEED_TITLE_ZH,
    )


def _zh_post_card(post: BlogPost) -> str:
    return f"""<li><article class="blog-card">
  <h2><a href="{esc(post.zh_path)}">{esc(post.title_zh or post.title)}</a></h2>
  <p>{esc(post.description_zh or post.description)}</p>
</article></li>"""


def _zh_index_page(
    posts: list[BlogPost], *, archive: bool, chrome: SiteChrome, chrome_i18n: dict[str, str]
) -> str:
    path = BLOG_ZH_ARCHIVE_PATH if archive else BLOG_ZH_PATH
    canonical = SITE_URL + path
    shown = posts if archive else posts[:LATEST_ZH_POST_LIMIT]
    cards = "".join(_zh_post_card(post) for post in shown)
    if archive:
        title, heading, description = ZH_ARCHIVE_TITLE, ZH_ARCHIVE_HEADING, ZH_ARCHIVE_DESCRIPTION
        action = f'<a class="secondary-link" href="{BLOG_ZH_PATH}">最新简报</a>'
        english = SITE_URL + "/blog/archive/"
        details = (
            f'<p class="blog-lede">{esc(description)}</p>'
            f'<p class="blog-meta">共 {len(posts)} 个收录日</p>'
        )
    else:
        title, heading, description = ZH_INDEX_TITLE, ZH_INDEX_HEADING, ZH_INDEX_DESCRIPTION
        action = f'<a class="secondary-link" href="{BLOG_ZH_ARCHIVE_PATH}">完整归档</a>'
        english = SITE_URL + BLOG_PATH
        details = ""
    body = f"""<div data-lang-content="zh">
<header class="blog-hero">
  <h1 lang="zh-Hans">{esc(heading)}</h1>{details}
  <div class="blog-actions">{action}
    <a class="secondary-link" href="{BLOG_PATH}" lang="en">English</a>
    <a class="secondary-link" href="{BLOG_ZH_FEED_PATH}">RSS</a></div>
</header>
<ol class="blog-index">{cards}</ol>
</div>"""
    item_list = {
        "@context": "https://schema.org",
        "@type": "ItemList",
        "itemListElement": [
            {"@type": "ListItem", "position": index, "url": post.zh_canonical}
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
                ("中文简报", canonical),
                canonical=canonical,
            ),
        ),
        html_lang="zh-Hans",
        page_lang="zh",
        alternates=(("en", english), ("zh-Hans", canonical), ("x-default", english)),
        feed_path=BLOG_ZH_FEED_PATH,
        feed_title=_FEED_TITLE_ZH,
    )


def write_zh_pages(
    posts: list[BlogPost],
    staging: Path,
    *,
    chrome: SiteChrome,
    chrome_i18n: dict[str, str],
    related: dict[str, list[BlogPost]],
) -> list[tuple[str, str | None]]:
    """Write /blog/zh/ under ``staging`` for the translated ``posts``.

    Returns the sitemap entries written. Nothing is written without a
    translated post, so the site never links an empty Chinese blog.
    """
    posts = [post for post in posts if post.has_zh_page]
    if not posts:
        return []
    root = staging / "zh"
    (root / "archive").mkdir(parents=True)
    (root / "index.html").write_text(
        _zh_index_page(posts, archive=False, chrome=chrome, chrome_i18n=chrome_i18n),
        encoding="utf-8",
    )
    (root / "archive" / "index.html").write_text(
        _zh_index_page(posts, archive=True, chrome=chrome, chrome_i18n=chrome_i18n),
        encoding="utf-8",
    )
    for post in posts:
        page_dir = root / post.slug
        page_dir.mkdir()
        (page_dir / "index.html").write_text(
            _zh_post_page(post, chrome, chrome_i18n, related[post.slug]), encoding="utf-8"
        )
    lastmod = max(post.updated for post in posts)
    return [
        (BLOG_ZH_PATH, lastmod),
        (BLOG_ZH_ARCHIVE_PATH, lastmod),
        *((post.zh_path, post.updated) for post in posts),
    ]
