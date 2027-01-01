"""The /talks/ index page, wrapped in the shared site chrome (issue #1466).

The list used to be a hand-written document with its own back link and no
masthead, so a nav change on the dashboard never reached it and a reader who
landed on /talks/ had no way to the rest of the site but one link. It is now
generated the way /about/ and /media/ are: the masthead and footer come from
``site/index.html`` at build time.

Only ``site/talks/index.html`` is written. Each deck under
``site/talks/<venue>-<year>/`` stays hand-written and committed: a deck is a
fixed 16:9 full-screen page that the site chrome would break. A recording with
no deck (a video walkthrough) sets ``href`` and ``image`` instead, and its card
points at the video.
"""

from __future__ import annotations

from pathlib import Path
from typing import NamedTuple

from .blog_shell import chrome_i18n_table, extract_site_chrome, render_page
from .feed import SITE_URL
from .site_seo import TALKS_PATH
from .site_shell import breadcrumb_schema, esc, organization_reference, website_reference
from .site_video import CLI_TUTORIAL

TALKS_TITLE = "Talks · Benchmark Radar"
TALKS_DESCRIPTION = (
    "Talks and posters about Benchmark Radar: what a living record of AI benchmarks shows "
    "about attention, saturation, and audits. Slides, posters, recordings, and speaker notes."
)
TALKS_LEDE = (
    "Slides, posters, recordings, and speaker notes from talks and presentations about "
    "Benchmark Radar and what its record of AI benchmarks shows."
)


class Talk(NamedTuple):
    slug: str
    venue: str
    title: str
    summary: str
    when: str
    image_alt: str
    # (label, href) in display order.
    links: tuple[tuple[str, str], ...]
    # Set both for an entry with no deck folder; empty means /talks/<slug>/.
    href: str = ""
    image: str = ""


# Newest first. Each deck lives in its own folder: /talks/<venue>-<year>/.
TALKS: tuple[Talk, ...] = (
    Talk(
        slug="ez-2027",
        venue="EZ · 中文技术分享 · 2027",
        title="谁来给 AI 出考题？4,525 个 Benchmark 的第一次大考",
        summary=(
            "Koutian Wu, UT Austin. 4,525 个 AI 评测里，只有 1 个在问开考前没人知道答案的"
            "问题。从 Benchmark Radar、Benchmarks’ First Exam 到开源《从零到一理解 AI "
            "Benchmark》：怎么读分数，怎么出好题。"
        ),
        when="Saturday, January 2, 2027, 9:00 PM Central Time (2027 年 1 月 3 日 北京时间 11:00)",
        image_alt="标题页：谁来给 AI 出考题？4,525 个 Benchmark 的第一次大考 — EZ 中文技术分享",
        links=(
            ("Slides (中文)", "/talks/ez-2027/"),
            ("Bench Book (中文)", "https://ai-benchmark-book.com/zh-CN/"),
            ("Benchmarks’ First Exam", "https://benchmarkfirstexam.com/"),
        ),
    ),
    Talk(
        slug="cli-tutorial-2026",
        venue="Video walkthrough · in Chinese",
        title="Benchmark Radar CLI: finding benchmarks to test a research idea",
        summary=(
            "Junjie Zhou (周君杰). Paste the blog post Beating Neural Nets with Code into an "
            "agent with the Benchmark Radar skill, ask for AI4Science benchmarks that can test "
            "its idea, and get a checked list. Chinese and English subtitles."
        ),
        when=f"December 31, 2026 · {CLI_TUTORIAL.minutes} minutes",
        image_alt="Title card: Benchmark Radar and its skill install command",
        links=(
            ("Watch on YouTube", CLI_TUTORIAL.watch_url),
            ("Install the CLI", "/cli/"),
        ),
        href=CLI_TUTORIAL.watch_url,
        image=CLI_TUTORIAL.thumbnail,
    ),
    Talk(
        slug="neurips-2026",
        venue="NeurIPS 2026 Workshop on AI-Native Academia · Poster",
        title=(
            "What Git Does Not Record: Provenance Legibility in Two AI-Assisted "
            "Research Repositories"
        ),
        summary=(
            "Koutian Wu (UT Austin), Zesen Huang (UCLA), and Hejia Geng (Oxford). "
            "Workshop poster auditing AI provenance in two Git repositories, with a "
            "dedicated Benchmark Radar section asking the same provenance question of "
            "AI benchmark scores."
        ),
        when="Saturday, December 12, 2026, 12:15 to 1:00 PM Eastern Time · Hall C1, Atlanta",
        image_alt=(
            "Koutian Wu beside the NeurIPS 2026 workshop poster What Git Does Not Record "
            "and its Benchmark Radar section"
        ),
        links=(
            (
                "Poster PDF",
                "https://zenodo.org/records/25428518/files/neurips2026-provenance-poster.pdf",
            ),
            ("Poster page", "/talks/neurips-2026/"),
            ("Zenodo DOI", "https://doi.org/10.5281/zenodo.25428518"),
            ("Paper (arXiv)", "https://arxiv.org/abs/2610.28655"),
        ),
    ),
    Talk(
        slug="cohere-labs-2026",
        venue="Cohere Labs Open Science Community · 2026",
        title="Benchmark Radar: Keeping a Living Map of AI Evaluation",
        summary=(
            "Koutian Wu, UT Austin. Where new benchmarks sit on 13 levels, which ones get "
            "noticed, how they saturate, what audits find, and six checks before a team "
            "trusts a benchmark."
        ),
        when="Sunday, November 29, 2026, 12:00 to 1:00 PM Central Time",
        image_alt="Title slide: Benchmark Radar, Keeping a Living Map of AI Evaluation",
        links=(
            ("Recording", "https://www.youtube.com/watch?v=1J4scKjeUoI"),
            ("Slides", "/talks/cohere-labs-2026/"),
            ("Benchmarks’ First Exam", "https://benchmarkfirstexam.com/"),
        ),
    ),
)


def _rel(href: str) -> str:
    return "" if href.startswith("/") else ' rel="noopener"'


def _talk_card(talk: Talk) -> str:
    deck = talk.href or f"{TALKS_PATH}{talk.slug}/"
    src = talk.image or f"{deck}assets/title.jpg"
    links = "".join(
        f'<a href="{esc(href)}"{_rel(href)}>{esc(label)}</a>' for label, href in talk.links
    )
    image = f'<img src="{esc(src)}" alt="{esc(talk.image_alt)}" width="1200" height="675">'
    return f"""<li class="talk">
  <a href="{esc(deck)}"{_rel(deck)}>{image}</a>
  <div class="talk-body">
    <div class="talk-venue">{esc(talk.venue)}</div>
    <h2><a href="{esc(deck)}"{_rel(deck)}>{esc(talk.title)}</a></h2>
    <p class="talk-meta">{esc(talk.summary)}</p>
    <p class="talk-meta talk-when">{esc(talk.when)}</p>
    <div class="talk-links">{links}</div>
  </div>
</li>"""


def talks_body(talks: tuple[Talk, ...] = TALKS) -> str:
    cards = "\n".join(_talk_card(talk) for talk in talks)
    return f"""<header class="blog-hero">
  <h1>Talks</h1>
  <p class="blog-lede">{esc(TALKS_LEDE)}</p>
</header>
<ul class="talks">
{cards}
</ul>"""


def talks_page(dashboard_html: str, app_js: str) -> str:
    chrome = extract_site_chrome(dashboard_html, active_path=TALKS_PATH)
    canonical = SITE_URL + TALKS_PATH
    page = {
        "@context": "https://schema.org",
        "@type": "CollectionPage",
        "@id": canonical,
        "name": TALKS_TITLE,
        "url": canonical,
        "description": TALKS_DESCRIPTION,
        "inLanguage": ["en", "zh-Hans"],
        "isPartOf": website_reference(),
        "about": organization_reference(),
    }
    return render_page(
        title=TALKS_TITLE,
        description=TALKS_DESCRIPTION,
        canonical=canonical,
        body=talks_body(),
        chrome=chrome,
        chrome_i18n=chrome_i18n_table(chrome, app_js),
        schemas=(
            page,
            breadcrumb_schema(
                ("Benchmark Radar", f"{SITE_URL}/"),
                ("Talks", canonical),
                canonical=canonical,
            ),
        ),
    )


def write_talks(
    site_dir: Path,
    *,
    dashboard_html: str | None = None,
    app_js: str | None = None,
) -> Path:
    """Write site/talks/index.html, leaving every committed deck folder in place."""
    if dashboard_html is None:
        dashboard_html = (site_dir / "index.html").read_text(encoding="utf-8")
    if app_js is None:
        app_js = (site_dir / "assets" / "app.js").read_text(encoding="utf-8")
    output = site_dir / TALKS_PATH.strip("/") / "index.html"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(talks_page(dashboard_html, app_js), encoding="utf-8")
    return output
