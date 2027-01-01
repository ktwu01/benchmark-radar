"""The /about/ and /media/ pages, and the aliases redirecting into /publications/ (#593, #1928).

Two gaps this closes. The project's own story lived only in the GitHub README,
so a reader who arrived from search had no page explaining what the catalog is,
who collects it, or where else the work is published; and earlier links point
at /cite/ or /publication/, which now redirect cleanly into the canonical
/publications/ showcase page.

The about page is a static document rather than a dashboard route, because it is
prose rather than a view over the corpus: it reuses the blog's chrome extractor
so the masthead, nav, and footer stay the single copy that lives in
``site/index.html``.

The aliases are HTML redirects, not server rules. GitHub Pages serves static
files and has no rewrite layer, so ``/cite/`` and ``/publication/`` ship documents
that refresh to ``/publications/`` and point their canonical there. The canonical does the
consolidating on its own: Google's canonicalization guidance is that ``noindex``
blocks a page from Search entirely rather than folding it into its canonical, so
an alias that carried both would throw away the signal it exists to pass on.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .blog_shell import SiteChrome, chrome_i18n_table, extract_site_chrome, render_page
from .feed import SITE_URL
from .media import MEDIA_CONTACT, MEDIA_COVERAGE, MEDIA_PUBLIC_VIEWS
from .site_seo import PUBLICATIONS_PATH
from .site_shell import breadcrumb_schema, esc, organization_reference, website_reference

ABOUT_PATH = "/about/"
CITE_PATH = PUBLICATIONS_PATH
MEDIA_PATH = "/media/"
# /cite/ (earlier citation modal URL) and /publication/ (singular shorthand)
# both consolidate onto the canonical /publications/ showcase page.
ALIAS_PATHS: tuple[tuple[str, str], ...] = (
    ("/cite/", PUBLICATIONS_PATH),
    ("/publication/", PUBLICATIONS_PATH),
)

# The project's published name, from the technical report. The title tag takes
# no "| Benchmark Radar" suffix because the brand is already its first word,
# and the h1 is the same sentence so a reader lands on the heading they clicked.
ABOUT_TITLE = (
    "Benchmark Radar: A Living Database and Search Engine for AI Benchmarks and Evaluation"
)
ABOUT_HEADING = ABOUT_TITLE
# The description is written for the search result and names the kinds of
# evaluation someone might be looking for. The lede is written for the reader
# who already clicked, so it says what the page hands them rather than saying
# the heading directly above it a second time.
ABOUT_DESCRIPTION = (
    "Official overview of Benchmark Radar (benchmark-radar.org / BenchmarkRadar.ai): "
    "an open, daily-updated database and search engine for AI benchmarks, papers, code, "
    "and source-cited model scores."
)
ABOUT_LEDE = (
    "The official open database and search engine for AI benchmarks and evaluation. "
    "Every catalog record links to its primary paper, code repository, dataset, and "
    "source-cited model scores, rebuilt daily from public evidence."
)

_OFFICIAL_DOMAINS = (
    "The official Benchmark Radar is benchmark-radar.org (canonical), with "
    "BenchmarkRadar.ai as an official domain. Every page, score table, and daily brief "
    "is built deterministically from the official open-source repository "
    "(github.com/ktwu01/benchmark-radar), documented in the technical report "
    "(arXiv:2609.11115), and archived on Hugging Face "
    "(huggingface.co/datasets/ktwu01/benchmark-radar). benchmark-radar.com is not "
    "affiliated with this project."
)

# Every place this project publishes. External links are part of the point:
# a reader who wants the data, the code, the paper, or the build log should
# reach it from here rather than from a search that may not find it.
_ELSEWHERE: tuple[tuple[str, str, str], ...] = (
    (
        "Official domain: BenchmarkRadar.ai",
        "https://benchmarkradar.ai/",
        "Official Benchmark Radar domain alongside the canonical benchmark-radar.org portal.",
    ),
    (
        "Source code on GitHub",
        "https://github.com/ktwu01/benchmark-radar",
        "The collection pipeline, catalog schema contract, site generator, and issue tracker.",
    ),
    (
        "Technical report (arXiv:2609.11115)",
        "https://arxiv.org/abs/2609.11115",
        "Formal documentation of collection methodology, catalog auditing, and score analysis.",
    ),
    (
        "Benchmarks' First Exam (BFE 1.1)",
        "https://benchmarkfirstexam.com/",
        "Thirteen-level taxonomy (L0–L12), 33,735-record census, "
        "and 121-card frontier model audit.",
    ),
    (
        "Understanding AI Benchmarks",
        "https://ai-benchmark-book.com/",
        "Fourteen-chapter open monograph on benchmark validity, capability levels, "
        "saturation, contamination, and verifiers.",
    ),
    (
        "Public dataset on Hugging Face",
        "https://huggingface.co/datasets/ktwu01/benchmark-radar",
        "Downloadable benchmark catalog, reported scores, and daily discovery archives.",
    ),
    (
        "Project engineering log",
        "https://koutian.is-a.dev/year-archive/",
        "Chronological engineering notes documenting the project from initial release onward.",
    ),
    (
        "Engineering note: Citation surfaces",
        "https://koutian.is-a.dev/posts/2026/09/benchmark-radar-day47/",
        "Design record for citation metadata, CITATION.md, and publication navigation.",
    ),
    (
        "Founding design note",
        "https://koutian.is-a.dev/posts/2026/07/benchmark-radar/",
        "Initial architectural proposal for an evidence-first daily AI benchmark radar.",
    ),
    (
        "Methodology note: Harness vs. capability",
        "https://koutian.is-a.dev/posts/2026/07/hard-benchmarks-should-not-be-coding-tricks/",
        "Analysis of evaluation validity when benchmarks reward scaffold tuning over capability.",
    ),
    (
        "Research note: Scientific question setting",
        "https://koutian.is-a.dev/posts/2026/07/"
        "benchmark-value-market-and-scientific-question-setting/",
        "Examination of benchmark construction as scientific research.",
    ),
    (
        "Maintainer publications (Google Scholar)",
        "https://scholar.google.com/citations?user=s9w1k-cAAAAJ&hl=en",
        "Academic publication record of lead maintainer Koutian Wu.",
    ),
)

# Where a reader goes next, inside the site. The about page is a hub, so it
# links to the surfaces a first-time visitor would otherwise have to find.
_INSIDE: tuple[tuple[str, str, str], ...] = (
    ("/benchmarks/", "All benchmarks", "Browse every benchmark in the catalog, one page each"),
    (
        "/library/",
        "Library",
        "Browse benchmarks by research direction and save the ones you follow",
    ),
    ("/models/", "Models", "Compare AI models' reported benchmark scores side by side, by lab"),
    ("/leaderboard/", "Landscape", "Compare reported scores across the benchmark frontier"),
    ("/saturation/", "Saturation", "Watch scores on a benchmark climb toward saturation"),
    (
        "/bfe/",
        "BFE levels",
        "See which of 13 levels the benchmarks in AI model cards reach, and which labs test "
        "answers nobody knows yet",
    ),
    ("/trends/", "Trends", "See which research directions are producing new benchmarks"),
    ("/blog/", "Blog", "Read the daily brief: what appeared today and what it means"),
    ("/cli/", "CLI", "Query the whole catalog offline from the command line"),
    ("/start/", "Getting started", "New here? A step-by-step walk through each view"),
    ("/faq/", "FAQ", "Short answers on following, citing, submitting, and using the data"),
    (
        PUBLICATIONS_PATH,
        "Publications",
        "Read the papers and open monograph behind Benchmark Radar, and copy BibTeX or APA",
    ),
    (
        MEDIA_PATH,
        "Media",
        "Read press, paper summaries, and community posts about the project",
    ),
    (
        "/talks/",
        "Talks",
        "Slides and spoken transcripts from Benchmark Radar talks",
    ),
)

_STORY = (
    (
        "Mission and scope",
        "AI evaluation benchmarks are published continuously across arXiv, GitHub, "
        "dataset repositories, model cards, technical reports, and independent "
        "leaderboards. Benchmark Radar maintains a unified, evidence-linked registry "
        "so researchers and evaluation engineers can verify what each benchmark measures, "
        "locate its primary artifacts, and inspect reported model performance over time.",
    ),
    (
        "Data architecture",
        "The platform separates two complementary layers. Daily discovery continuously "
        "monitors public research repositories, academic indices, and first-party lab "
        "feeds to record newly released evaluation work. Separately, the benchmark "
        "catalog consolidates structured records from registered leaderboards and "
        "primary model reports—including OpenCompass Hub, LLM Stats, Artificial Analysis, "
        "Benchmark Saturation, Aider, MTEB, Harbor Hub, EvalScope, and the Hugging Face "
        "Hub—giving each "
        "benchmark a canonical page with its paper, code, dataset, and score history.",
    ),
    (
        "Evidence and neutrality policy",
        "Every metric on Benchmark Radar is bound to the primary document from which it "
        "was read. Reported scores remain strictly partitioned by source and are never "
        "collapsed into an unverified cross-source average, because evaluation providers "
        "differ in prompts, tool scaffolds, and sampling conditions. Missing fields are "
        "disclosed explicitly rather than imputed.",
    ),
    (
        "Roadmap",
        "Ongoing development focuses on expanding primary source coverage and pickup "
        "speed, linking independent evaluation audits directly to score observations, "
        "interoperating with open evaluation initiatives such as Every Eval Ever, and "
        "deepening longitudinal score-history analysis.",
    ),
    (
        "Governance and licensing",
        "Benchmark Radar is maintained by Koutian Wu et al. with open community "
        "contributions. The web interface is licensed under AGPL-3.0, the collection "
        "pipeline and CLI are MIT-licensed, and data files are governed by the Benchmark "
        "Radar Data Terms (free for non-commercial use with citation to arXiv:2609.11115; "
        "commercial use, resale, bulk redistribution, and automated scraping require a "
        "written license from Koutian Wu (k@benchmark-radar.org)). Every published page "
        "is generated deterministically from the same public corpus so claims remain "
        "independently auditable.",
    ),
)


# The README's evidence that the project is used and noticed, repeated here so a
# reader who arrives from search sees it without opening GitHub. The institution
# list is the README's own sentence; keep the two in step.
_USED_BY = (
    "Researchers at OpenAI, Anthropic, Google, Meta, Microsoft, NVIDIA, Amazon, IBM, "
    "ByteDance and Unitree have viewed or used it for benchmark discovery and score tracking."
)
_HF_BADGE = (
    "https://huggingface.co/papers/date/2026-09-14",
    "/assets/hf-paper-of-the-day.svg",
    "Hugging Face: #1 Paper of the Day, September 14, 2026",
)

# Screenshots of two views, each linked to the live page it shows. Copies live
# under site/assets/about/ because Pages publishes only site/, not the README's
# assets/ folder. The width and height attributes reserve the box before load.
_SHOWCASE: tuple[tuple[str, str, str, str, int, int], ...] = (
    (
        "/leaderboard/",
        "/assets/about/benchmark-frontier.jpg",
        "Benchmark Frontier with tested-model counts, scores and release dates",
        "Benchmark Frontier: which difficult benchmarks have been tested most? Compare "
        "reported scores, release dates and the number of models tested.",
        1695,
        823,
    ),
    (
        "/trends/",
        "/assets/about/trends-research-directions.jpg",
        "Trends page: new benchmark records by research direction over the last 30 days, "
        "compared with the previous period",
        "Trends: which research directions are producing new benchmarks? Compare the last "
        "30 days with the 30 days before, per direction, with a 16-week trend.",
        1600,
        852,
    ),
)


def _badge() -> str:
    href, src, alt = _HF_BADGE
    return (
        f'<p class="about-badge"><a href="{esc(href)}" rel="noopener">'
        f'<img src="{esc(src)}" alt="{esc(alt)}" width="360" height="96"></a></p>'
    )


def _showcase() -> str:
    figures = "".join(
        f'<figure><a href="{esc(path)}"><img src="{esc(src)}" alt="{esc(alt)}" '
        f'width="{width}" height="{height}" loading="lazy"></a>'
        f"<figcaption>{esc(caption)}</figcaption></figure>"
        for path, src, alt, caption, width, height in _SHOWCASE
    )
    return f"<section><h2>See it</h2>{figures}</section>"


def _section(heading: str, body: str) -> str:
    return f"<section><h2>{esc(heading)}</h2><p>{esc(body)}</p></section>"


def _host(url: str) -> str:
    host = urlsplit(url).netloc
    return host.removeprefix("www.")


def _card(href: str, title: str, note: str, *, kicker: str = "", external: bool) -> str:
    rel = ' rel="noopener"' if external else ""
    top = f'<span class="link-card-kicker">{esc(kicker)}</span>' if kicker else ""
    return (
        f'<li><a class="link-card" href="{esc(href)}"{rel}>{top}'
        f'<strong class="link-card-title">{esc(title)}</strong>'
        f'<span class="link-card-note">{esc(note)}</span></a></li>'
    )


def _link_list(items: tuple[tuple[str, str, str], ...], *, note_first: bool = False) -> str:
    """Render outside links as cards.

    ``note_first`` puts a short note (a coverage type such as "Article") above
    the title and the link's site below it, so a reader can scan by kind and
    by outlet; a sentence-long note stays under the title instead.
    """
    if note_first:
        cards = (
            _card(url, label, _host(url), kicker=note, external=True) for label, url, note in items
        )
    else:
        cards = (
            _card(url, label, note, kicker=_host(url), external=True) for label, url, note in items
        )
    return f'<ul class="link-cards">{"".join(cards)}</ul>'


def _inside_list() -> str:
    cards = "".join(_card(path, title, note, external=False) for path, title, note in _INSIDE)
    return f'<ul class="link-cards">{cards}</ul>'


def about_body() -> str:
    story = "".join(_section(heading, body) for heading, body in _STORY)
    return f"""<header class="blog-hero">
  <h1>{esc(ABOUT_HEADING)}</h1>
  <p class="blog-lede">{esc(ABOUT_LEDE)}</p>
  {_badge()}
</header>
<div class="blog-prose">{_section("Official domains and verification", _OFFICIAL_DOMAINS)}
{_section("Institutional readership", _USED_BY)}
{_showcase()}
{story}
<section><h2>Platform directory</h2>{_inside_list()}</section>
<section><h2>Benchmark Radar elsewhere</h2>{_link_list(_ELSEWHERE)}</section>
</div>"""


def about_page(chrome: SiteChrome, chrome_i18n: dict[str, str]) -> str:
    canonical = SITE_URL + ABOUT_PATH
    about = {
        "@context": "https://schema.org",
        "@type": "AboutPage",
        "@id": canonical,
        "name": ABOUT_TITLE,
        "url": canonical,
        "description": ABOUT_DESCRIPTION,
        "inLanguage": ["en"],
        "isPartOf": website_reference(),
        "about": organization_reference(),
    }
    return render_page(
        title=ABOUT_TITLE,
        description=ABOUT_DESCRIPTION,
        canonical=canonical,
        body=about_body(),
        chrome=chrome,
        chrome_i18n=chrome_i18n,
        schemas=(
            about,
            breadcrumb_schema(
                ("Benchmark Radar", f"{SITE_URL}/"),
                ("About", canonical),
                canonical=canonical,
            ),
        ),
    )


MEDIA_TITLE = "Benchmark Radar in the media"
MEDIA_DESCRIPTION = (
    "Press coverage, paper summaries, and community posts about Benchmark Radar, the open "
    "database and search engine for AI benchmarks, with a contact for media inquiries."
)


def media_body() -> str:
    contact = f'<a href="mailto:{esc(MEDIA_CONTACT)}">{esc(MEDIA_CONTACT)}</a>'
    count = len(MEDIA_COVERAGE)
    return f"""<header class="blog-hero">
  <h1>{esc(MEDIA_TITLE)}</h1>
  <p class="blog-lede"><strong>{count}+</strong> articles, paper summaries, and community posts
  about Benchmark Radar, with <strong>{esc(MEDIA_PUBLIC_VIEWS)}</strong> public post views.
  For press and media inquiries, contact {contact}.</p>
</header>
<div class="blog-prose">
<section id="coverage"><h2>Coverage</h2>{_link_list(MEDIA_COVERAGE, note_first=True)}</section>
<section id="contact"><h2>Media contact</h2>
<p>For interviews, quotes, or data for a story, email {contact}.</p></section>
</div>"""


def media_page(chrome: SiteChrome, chrome_i18n: dict[str, str]) -> str:
    canonical = SITE_URL + MEDIA_PATH
    page = {
        "@context": "https://schema.org",
        "@type": "CollectionPage",
        "@id": canonical,
        "name": MEDIA_TITLE,
        "url": canonical,
        "description": MEDIA_DESCRIPTION,
        "inLanguage": ["en"],
        "isPartOf": website_reference(),
        "about": organization_reference(),
    }
    return render_page(
        title=MEDIA_TITLE,
        description=MEDIA_DESCRIPTION,
        canonical=canonical,
        body=media_body(),
        chrome=chrome,
        chrome_i18n=chrome_i18n,
        schemas=(
            page,
            breadcrumb_schema(
                ("Benchmark Radar", f"{SITE_URL}/"),
                ("Media", canonical),
                canonical=canonical,
            ),
        ),
    )


def _write_page(site_dir: Path, path: str, html: str) -> None:
    output = site_dir / path.strip("/")
    staging = output.with_name(output.name + ".staging")
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    (staging / "index.html").write_text(html, encoding="utf-8")
    if output.exists():
        shutil.rmtree(output)
    staging.rename(output)


def alias_page(target: str) -> str:
    """A crawlable redirect stub that consolidates onto its target."""
    destination = SITE_URL + target
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta http-equiv="refresh" content="0; url={esc(target)}">
<link rel="canonical" href="{esc(destination)}">
<title>Publications · Benchmark Radar</title>
</head>
<body>
<p>This page has moved to <a href="{esc(target)}">Publications</a>.</p>
<script>window.location.replace({json.dumps(target)});</script>
</body>
</html>
"""


def write_about(
    site_dir: Path,
    *,
    dashboard_html: str | None = None,
    app_js: str | None = None,
) -> dict[str, Any]:
    """Write /about/, /media/ and the alias stubs, reporting the paths the sitemap may list.

    Only the two pages are returned as indexable. The aliases exist so a typed
    or linked URL lands somewhere, and a sitemap that advertised them would be
    asking a crawler to index a page that immediately becomes another one.

    Both pages are written even when the corpus has no history yet: they are
    prose about the project, the site nav links to them from every other page,
    and a build that skipped them would publish nav items that 404.
    """
    if dashboard_html is None:
        dashboard_html = (site_dir / "index.html").read_text(encoding="utf-8")
    if app_js is None:
        app_js = (site_dir / "assets" / "app.js").read_text(encoding="utf-8")
    for path, render in ((ABOUT_PATH, about_page), (MEDIA_PATH, media_page)):
        chrome = extract_site_chrome(dashboard_html, active_path=path)
        _write_page(site_dir, path, render(chrome, chrome_i18n_table(chrome, app_js)))

    aliases = []
    for alias, target in ALIAS_PATHS:
        alias_dir = site_dir / alias.strip("/")
        alias_dir.mkdir(parents=True, exist_ok=True)
        (alias_dir / "index.html").write_text(alias_page(target), encoding="utf-8")
        aliases.append(alias)
    return {"paths": [ABOUT_PATH, MEDIA_PATH], "aliases": aliases}
