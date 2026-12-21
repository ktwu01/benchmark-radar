"""The /about/ and /media/ pages, and the alias paths that redirect into /cite/ (issue #593).

Two gaps this closes. The project's own story lived only in the GitHub README,
so a reader who arrived from search had no page explaining what the catalog is,
who collects it, or where else the work is published; and the citation sheet
sits at /cite/, a path nobody searches for, while "publications" is the word a
researcher actually types and clicks.

The about page is a static document rather than a dashboard route, because it is
prose rather than a view over the corpus: it reuses the blog's chrome extractor
so the masthead, nav, and footer stay the single copy that lives in
``site/index.html``.

The aliases are HTML redirects, not server rules. GitHub Pages serves static
files and has no rewrite layer, so ``/publications/`` ships a document that
refreshes to ``/cite/`` and points its canonical there. The canonical does the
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
from .media import MEDIA_CONTACT, MEDIA_COVERAGE
from .site_shell import breadcrumb_schema, esc, organization_reference, website_reference

ABOUT_PATH = "/about/"
CITE_PATH = "/cite/"
MEDIA_PATH = "/media/"
# Both the singular and the plural, because a reader types either one and a
# 404 on the second is a lost citation.
ALIAS_PATHS: tuple[tuple[str, str], ...] = (
    ("/publications/", CITE_PATH),
    ("/publication/", CITE_PATH),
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
    "An open, daily-updated database and search engine for AI benchmarks: LLM, agent, "
    "multimodal, coding, safety and AI-for-science evaluations, each with the paper, "
    "code and scores it has."
)
ABOUT_LEDE = (
    "Every benchmark the catalog has found, with the paper, code, dataset and scores on "
    "record for it. Collected from public sources and rebuilt every day, so a number here "
    "is never older than the last run."
)

# Every place this project publishes. External links are part of the point:
# a reader who wants the data, the code, the paper, or the build log should
# reach it from here rather than from a search that may not find it.
_ELSEWHERE: tuple[tuple[str, str, str], ...] = (
    (
        "Source code on GitHub",
        "https://github.com/ktwu01/benchmark-radar",
        "The collector, the catalog contract, the site build, and the issue tracker.",
    ),
    (
        "Technical report",
        "https://arxiv.org/abs/2609.11115",
        "How the catalog is collected, scored, and kept current, written up on arXiv.",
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
        "Download the full dataset",
        "https://huggingface.co/datasets/ktwu01/benchmark-radar",
        "The benchmark catalog, scores, and daily discovery records.",
    ),
    (
        "Build log: every day of this project, written up",
        "https://koutian.is-a.dev/year-archive/",
        "Koutian Wu's blog, with a post for each day of work from day 1 onward.",
    ),
    (
        "Day 47: Citation Surfaces Turn Reader-First",
        "https://koutian.is-a.dev/posts/2026/09/benchmark-radar-day47/",
        "Koutian Wu's build log on the citation card, CITATION.md, and navigation.",
    ),
    (
        "Benchmark Radar: an evidence-first daily radar for AI benchmarks",
        "https://koutian.is-a.dev/posts/2026/07/benchmark-radar/",
        "The post that started it, explaining the idea before any of it was built.",
    ),
    (
        "Why hard benchmarks should not become coding tricks",
        "https://koutian.is-a.dev/posts/2026/07/hard-benchmarks-should-not-be-coding-tricks/",
        "What goes wrong when a benchmark rewards the harness instead of the ability.",
    ),
    (
        "The value of benchmarks and the ability to frame questions",
        "https://koutian.is-a.dev/posts/2026/07/"
        "benchmark-value-market-and-scientific-question-setting/",
        "Whether building benchmarks counts as research, argued out in full.",
    ),
    (
        "Google Scholar",
        "https://scholar.google.com/citations?user=s9w1k-cAAAAJ&hl=en",
        "Other work by the author.",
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
    (CITE_PATH, "Cite", "Cite the technical report, or read the publications behind it"),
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
        "Why it exists",
        "I kept running into new benchmarks while doing benchmark research. There was no "
        "one place that listed them, said what each one tests, and showed which models "
        "had been measured on it. So I built a collector that reads public sources every "
        "day and writes down what it finds, with the evidence attached.",
    ),
    (
        "What it collects",
        "Two things, kept apart. Every day the collector reads arXiv, GitHub, Hugging Face, "
        "OpenReview, Semantic Scholar, Hacker News, and the labs' own release feeds, and "
        "writes down the benchmark work that appeared that day. Separately, the scored "
        "catalog is built from registered leaderboards and model reports: OpenCompass Hub, "
        "LLM Stats, Artificial Analysis, the Benchmark Saturation study, and the evaluation "
        "tables labs publish with a model. Each benchmark in that catalog keeps its own page "
        "with the paper, code, and dataset links it has, plus every score on record.",
    ),
    (
        "The rule the whole project follows",
        "A number is only worth as much as the document it came from. Scores stay "
        "partitioned by the source that reported them and are never merged into a single "
        "ranking, because those sources measure under different conditions and say so. "
        "Where a field is missing, the page leaves it out rather than filling it in.",
    ),
    (
        "Where it is going",
        "Wider coverage, with more sources and faster pickup of new releases; a deeper "
        "audit layer, linking more independent audits to the scores they examine; interop "
        "with community efforts such as Every Eval Ever; and better views of score history.",
    ),
    (
        "Who makes it",
        "Benchmark Radar is built by Koutian Wu et al. and open to contributions. The web UI is "
        "AGPL-3.0, the pipeline is MIT-licensed, and the data files are under Benchmark Radar "
        "Data Terms (free for non-commercial use with citation; commercial use, resale, bulk "
        "redistribution, and automated scraping require a written license). The data is "
        "downloadable in full for non-commercial use, and every page is generated from the same "
        "public corpus, so anyone can check a claim against its source.",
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
<div class="blog-prose">{_section("Who uses it", _USED_BY)}
{_showcase()}
{story}
<section><h2>Where to start</h2>{_inside_list()}</section>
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
    return f"""<header class="blog-hero">
  <h1>{esc(MEDIA_TITLE)}</h1>
  <p class="blog-lede">Articles, paper summaries, and community posts about Benchmark Radar.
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
<title>Cite · Benchmark Radar</title>
</head>
<body>
<p>This page has moved to <a href="{esc(target)}">Cite</a>.</p>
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
