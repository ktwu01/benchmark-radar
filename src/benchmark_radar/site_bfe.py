"""The /bfe/ page: Benchmarks' First Exam levels of the benchmarks AI model cards report.

Why a static page and not a dashboard view: it shows one frozen population (the registry
at v0.18.0), with its own figure and method, the way /talks/ and /about/ are prose with the
shared chrome. The headline, the not-placed lists and the level guide are rendered here so a
crawler and a reader without JavaScript get them; ``site/assets/bfe.js`` draws the chart
from ``site/data/bfe.json``, which this module writes from the same inputs.

``/levels/`` is a redirect stub to ``/bfe/``, the same form ``site_about.alias_page`` uses.
"""

from __future__ import annotations

import html
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .bfe import (
    BFE_PAPER_URL,
    BFE_PATH,
    BFE_SITE_URL,
    FREEZE_RELEASE,
    LEVEL_NAMES,
    LEVEL_REQUIRES,
    LEVELS,
    LEVELS_ALIAS_PATH,
    META_EVALUATION,
    RADAR_PAPER_URL,
    SUBTITLE_COUNTS,
    SUBTITLE_UNKNOWN,
    TITLE_MANY,
    TITLE_ONE,
    UNCLASSIFIED,
    BfeData,
    headline,
    load_bfe,
    site_payload,
    summary,
)
from .blog_shell import chrome_i18n_table, extract_site_chrome, parse_zh_table, render_page
from .citation import GUIDE_CITE_LEAD, cite_box
from .feed import SITE_URL
from .site_shell import breadcrumb_schema, esc, website_reference

FIGURE_PATH = "/assets/bfe-quadrant.png"
FIGURE_WIDTH, FIGURE_HEIGHT = 2500, 2480
DATA_PATH = "/data/bfe.json"
DESCRIPTION = (
    "Benchmarks' First Exam (BFE 1.0) places the benchmarks AI labs report in their model "
    "cards on 13 levels, from retrieval to unknown answers. Interactive chart with every "
    "label, its rationale and its source."
)
FIGURE_ALT = (
    "Scatter chart: BFE level (L0 to L12) against how many AI model cards report each "
    "benchmark. Most reported benchmarks are exams (L0 to L2); two forecasting benchmarks "
    "at L10 appear only in Thinking Machines Lab's cards."
)


def _share_meta() -> str:
    image = SITE_URL + FIGURE_PATH
    return f"""\
<meta property="og:image" content="{image}">
<meta property="og:image:width" content="{FIGURE_WIDTH}">
<meta property="og:image:height" content="{FIGURE_HEIGHT}">
<meta property="og:image:alt" content="{esc(FIGURE_ALT)}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:image" content="{image}">"""


def _t(key: str, tag: str = "span", **attrs: str) -> str:
    """An element blog.js translates in place from the baked I18N subset."""
    extra = "".join(f' {name.replace("_", "-")}="{esc(value)}"' for name, value in attrs.items())
    return f'<{tag} data-i18n="{esc(key)}"{extra}>{esc(key)}</{tag}>'


def _level_guide() -> str:
    groups = (
        ("exam", "Exam (L0 to L2): a single known answer is scored.", LEVELS[0:3]),
        (
            "work",
            "Work & research (L3 to L8): a task or a known research result is scored.",
            LEVELS[3:9],
        ),
        (
            "unknown",
            "Unknown answers (L9 and up): nobody knows the answer when the model runs.",
            LEVELS[9:],
        ),
    )
    blocks = []
    for group, heading, levels in groups:
        items = "".join(
            f'<li><span class="bfe-guide-level">{level}</span> '
            f'<strong data-i18n="{esc(LEVEL_NAMES[level])}">{esc(LEVEL_NAMES[level])}</strong>'
            f' <span class="bfe-guide-requires" data-i18n="{esc(LEVEL_REQUIRES[level])}">'
            f"{esc(LEVEL_REQUIRES[level])}</span></li>"
            for level in levels
        )
        blocks.append(
            f'<div class="bfe-guide-group bfe-guide-{group}">{_t(heading, "h3")}'
            f'<ul class="bfe-guide">{items}</ul></div>'
        )
    return "".join(blocks)


def _not_placed_list(rows: list[dict[str, Any]], cards: int) -> str:
    items = []
    for row in sorted(rows, key=lambda r: (-r["cards"], r["name"].lower())):
        name = esc(row["name"])
        link = f'<a href="{esc(row["page"])}">{name}</a>' if row["page"] else name
        items.append(
            f'<li>{link} <span class="bfe-muted">{row["cards"]} of {cards} cards</span></li>'
        )
    return f'<ul class="bfe-not-placed">{"".join(items)}</ul>'


def _link_cards(benchmarks: int) -> str:
    cards = (
        (
            BFE_PAPER_URL,
            "arxiv.org",
            "Benchmarks' First Exam: 13 Levels of AI Benchmarks",
            "Koutian Wu, Ergan Shang. arXiv:2612.02337",
        ),
        (
            RADAR_PAPER_URL,
            "arxiv.org",
            "Benchmark Radar technical report",
            "The model-card registry these counts come from. arXiv:2609.11115",
        ),
        (
            BFE_SITE_URL,
            "benchmarkfirstexam.com",
            "Benchmarks' First Exam",
            "The scale, the census of new benchmarks, and the paper.",
        ),
        (
            "https://github.com/ktwu01/benchmark-radar/tree/main/data/bfe",
            "github.com",
            "Labels and census",
            f"All {benchmarks} labels with rationale and evidence, and the frozen card counts.",
        ),
        (
            "https://huggingface.co/datasets/ktwu01/benchmark-radar/tree/main/bfe-1.0",
            "huggingface.co",
            "All BFE 1.0 labels",
            "The census of 33,735 records, the second-labeller check, the rubric, "
            f"and these {benchmarks} levels.",
        ),
        (
            "https://github.com/ktwu01/benchmark-first-exam",
            "github.com",
            "Code of the paper",
            "The repository of Benchmarks' First Exam.",
        ),
    )
    items = "".join(
        f'<li><a class="link-card" href="{esc(href)}" rel="noopener">'
        f'<span class="link-card-kicker">{esc(kicker)}</span>'
        f'<strong class="link-card-title">{esc(title)}</strong>'
        f'<span class="link-card-note">{esc(note)}</span></a></li>'
        for href, kicker, title, note in cards
    )
    return f'<ul class="link-cards">{items}</ul>'


def _cite_box(data: BfeData) -> str:
    """The cite box under the title (#1548).

    The levels come from a frozen model-card census rather than a daily
    snapshot, so the census release is the snapshot a reader can check.
    """
    release = str(data.census.get("release") or "").strip()
    return cite_box(GUIDE_CITE_LEAD, f"model-card census {release}" if release else None)


def bfe_body(data: BfeData, payload: dict[str, Any]) -> str:
    stats = summary(data)
    title, counts, unknown = headline(stats)
    cards = stats["model_cards"]
    rows = payload["benchmarks"]
    unclassified = [row for row in rows if row["level"] == UNCLASSIFIED]
    meta = [row for row in rows if row["level"] == META_EVALUATION]
    labs = sorted(payload["cards_by_organization"])
    lab_options = "".join(f'<option value="{esc(lab)}">{esc(lab)}</option>' for lab in labs)
    names = "".join(f'<option value="{esc(row["name"])}"></option>' for row in rows)
    legend = "".join(
        f'<li><span class="bfe-swatch bfe-swatch-{key}" aria-hidden="true"></span>{_t(label)}</li>'
        for key, label in (
            ("exam-top", "Exams in 5+ cards"),
            ("exam-low", "Exams in 2–4 cards"),
            ("work-top", "Work & research in 5+ cards"),
            ("work-low", "Work & research in 2–4 cards"),
            ("unknown", "Unknown answers"),
        )
    )
    return f"""<article class="bfe" data-bfe-data="{DATA_PATH}">
<header class="blog-hero bfe-hero">
  <h1 id="bfe-title">{esc(title)}</h1>
  <p class="blog-lede" id="bfe-subtitle-counts">{esc(counts)}</p>
  <p class="blog-lede" id="bfe-subtitle-unknown">{esc(unknown)}</p>
</header>
{_cite_box(data)}
<section class="bfe-figure" aria-labelledby="bfe-title">
  <div class="bfe-controls">
    <label class="bfe-control">{_t("Lab")}
      <select id="bfe-lab">
        <option value="" data-i18n="All labs">All labs</option>
        {lab_options}
      </select>
    </label>
    <label class="bfe-control">{_t("Find a benchmark")}
      <input id="bfe-search" type="search" list="bfe-names" autocomplete="off"
        placeholder="Terminal-Bench, GPQA Diamond…">
    </label>
    <datalist id="bfe-names">{names}</datalist>
  </div>
  <p class="bfe-lab-share" id="bfe-lab-share" aria-live="polite" hidden></p>
  <div class="bfe-chart-scroll" tabindex="0" role="region" aria-label="BFE chart"
    data-i18n-aria="BFE chart">
    <div id="bfe-chart" class="bfe-chart">
      <noscript><img src="{FIGURE_PATH}" alt="{esc(FIGURE_ALT)}" width="{FIGURE_WIDTH}"
        height="{FIGURE_HEIGHT}"></noscript>
    </div>
  </div>
  <p class="bfe-status" id="bfe-status" role="status"></p>
  <div class="bfe-panel" id="bfe-panel" aria-live="polite" hidden></div>
  <div class="figure-caption">
    <ul class="bfe-legend" aria-label="Chart legend" data-i18n-aria="Chart legend">{legend}</ul>
    <details class="figure-note">
      <summary class="info-disclosure-toggle" aria-label="Chart notes"
        data-i18n-aria="Chart notes"><span aria-hidden="true">i</span></summary>
      <p class="section-note">{stats["benchmarks"]} benchmarks, each reported in 2 or more of
        {cards} model cards from {stats["organizations"]} labs ({stats["mentions"]:,}
        mentions). {stats["placed"]} have a level and sit on the scale.
        {stats["unclassified"]} without enough evidence and {stats["meta_evaluation"]}
        composite indices sit in the strip below it, so every benchmark has a dot.</p>
      <p class="section-note">Height is the number of cards that report the benchmark, on a
        log scale. Dots with the same level and count are spread sideways; their height is
        exact. No benchmark is at L11 or L12.</p>
      <p class="section-note">Cards frozen at Benchmark Radar {FREEZE_RELEASE}. Cards added
        later do not change this page.</p>
    </details>
  </div>
  <p class="bfe-downloads">
    <a href="{FIGURE_PATH}" download="bfe-quadrant.png"
      data-i18n="Download the figure (PNG)">Download the figure (PNG)</a>
    <a href="{DATA_PATH}"
      data-i18n="Download the data (JSON)">Download the data (JSON)</a>
  </p>
</section>
<div class="blog-prose">
<section>
  {_t("How to read this", "h2")}
  <p data-i18n="bfe.read.lead">Each dot is one benchmark. Left to right is the hardest
    ability a passing score requires, from L0 to L12. Higher dots are reported in more AI
    model cards. Tap a dot to see why it got its level.</p>
  {_level_guide()}
</section>
<section>
  {_t("Method", "h2")}
  <p data-i18n="bfe.method.labeller">Gemini 4 Neon, run in Antigravity, labelled each
    benchmark from the benchmark's own source: its paper, repository or page. Each label
    keeps its rationale and the link it read. The labels are not human-audited.</p>
  <p data-i18n="bfe.method.scope">The population is every benchmark that 2 or more cards
    in the Benchmark Radar model-card registry report. A card counts once per benchmark,
    however many results it lists.</p>
  <p>Cards frozen at Benchmark Radar {FREEZE_RELEASE}
    (commit <code>{esc(str(payload["source_commit"])[:9])}</code>).</p>
  <details class="bfe-details">
    <summary>{len(unclassified)} {_t("without enough evidence to level")}</summary>
    <p data-i18n="bfe.method.unclassified">The source the labeller read did not describe the
      task, its scoring, or a single level clearly enough to place it. Many are internal
      evaluations.</p>
    {_not_placed_list(unclassified, cards)}
  </details>
  <details class="bfe-details">
    <summary>{len(meta)} {_t("composite indices or arenas, not levelled")}</summary>
    <p data-i18n="bfe.method.meta">These are composite indices, leaderboards, arenas or
      harnesses rather than one task, so no single ability decides the score.</p>
    {_not_placed_list(meta, cards)}
  </details>
</section>
<section>
  {_t("Papers and data", "h2")}
  {_link_cards(stats["benchmarks"])}
</section>
</div>
</article>"""


def _page_keys(body: str, script: str) -> set[str]:
    keys = {html.unescape(key) for key in re.findall(r'data-i18n(?:-aria)?="([^"]+)"', body)}
    keys.update(re.findall(r'\bt\(\s*"((?:[^"\\]|\\.)*)"', script))
    # bfe.js picks the title template at runtime, so its literal is not a t("...") call.
    keys.update((TITLE_ONE, TITLE_MANY, SUBTITLE_COUNTS, SUBTITLE_UNKNOWN))
    return keys


def bfe_page(
    data: BfeData, payload: dict[str, Any], dashboard_html: str, app_js: str, bfe_js: str
) -> str:
    chrome = extract_site_chrome(dashboard_html, active_path=BFE_PATH)
    stats = summary(data)
    title, _, _ = headline(stats)
    body = bfe_body(data, payload)
    zh = parse_zh_table(app_js)
    i18n = chrome_i18n_table(chrome, app_js)
    i18n.update({key: zh[key] for key in _page_keys(body, bfe_js) if key in zh})
    canonical = SITE_URL + BFE_PATH
    page = {
        "@context": "https://schema.org",
        "@type": "WebPage",
        "@id": canonical,
        "name": title,
        "url": canonical,
        "description": DESCRIPTION,
        "inLanguage": ["en", "zh-Hans"],
        "isPartOf": website_reference(),
        "primaryImageOfPage": SITE_URL + FIGURE_PATH,
        "citation": [BFE_PAPER_URL, RADAR_PAPER_URL],
    }
    return render_page(
        title=title,
        description=DESCRIPTION,
        canonical=canonical,
        body=body,
        chrome=chrome,
        chrome_i18n=i18n,
        schemas=(
            page,
            breadcrumb_schema(
                ("Benchmark Radar", f"{SITE_URL}/"),
                ("Benchmarks' First Exam", canonical),
                canonical=canonical,
            ),
        ),
        share_meta=_share_meta(),
        extra_head=(
            '<link rel="stylesheet" href="/assets/bfe.css">\n'
            '<script src="/assets/bfe.js" type="module"></script>'
        ),
        view_class="bfe-view",
    )


def levels_alias_page() -> str:
    destination = SITE_URL + BFE_PATH
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta http-equiv="refresh" content="0; url={BFE_PATH}">
<link rel="canonical" href="{destination}">
<title>Benchmarks' First Exam · Benchmark Radar</title>
</head>
<body>
<p>This page has moved to <a href="{BFE_PATH}">Benchmarks' First Exam</a>.</p>
<script>window.location.replace({json.dumps(BFE_PATH)} + window.location.search);</script>
</body>
</html>
"""


def _report_slugs(site_dir: Path) -> dict[str, str]:
    """Map model-reports benchmark_id -> current catalog slug from benchmark-index.json."""
    index_path = site_dir / "data" / "benchmark-index.json"
    if not index_path.is_file():
        return {}
    payload = json.loads(index_path.read_text(encoding="utf-8"))
    return {
        str(row["key"]).removeprefix("model-reports:"): str(row["slug"])
        for row in payload.get("benchmarks") or []
        if str(row.get("key") or "").startswith("model-reports:") and row.get("slug")
    }


def write_bfe(
    site_dir: Path,
    *,
    page_exists: Callable[[str], bool] | None = None,
    data: BfeData | None = None,
    dashboard_html: str | None = None,
    app_js: str | None = None,
) -> dict[str, Any]:
    """Write /bfe/, the /levels/ stub and /data/bfe.json; return the indexable paths.

    ``page_exists`` says whether /benchmarks/<slug>/ is published, so the chart links only
    to pages that resolve. Without it, the shard directory beside the site decides.
    """
    data = data or load_bfe()
    slug_map = _report_slugs(site_dir)
    slug_for = (lambda bid: slug_map.get(bid, bid)) if slug_map else None
    if page_exists is None:
        shard_dir = site_dir / "data" / "benchmarks"
        page_exists = lambda slug: (shard_dir / f"{slug}.json").is_file()  # noqa: E731
    if dashboard_html is None:
        dashboard_html = (site_dir / "index.html").read_text(encoding="utf-8")
    if app_js is None:
        app_js = (site_dir / "assets" / "app.js").read_text(encoding="utf-8")
    bfe_js_path = site_dir / "assets" / "bfe.js"
    bfe_js = bfe_js_path.read_text(encoding="utf-8") if bfe_js_path.is_file() else ""
    payload = site_payload(data, page_exists, slug_for=slug_for)
    data_file = site_dir / DATA_PATH.strip("/")
    data_file.parent.mkdir(parents=True, exist_ok=True)
    data_file.write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )
    page = site_dir / BFE_PATH.strip("/") / "index.html"
    page.parent.mkdir(parents=True, exist_ok=True)
    page.write_text(bfe_page(data, payload, dashboard_html, app_js, bfe_js), encoding="utf-8")
    alias = site_dir / LEVELS_ALIAS_PATH.strip("/") / "index.html"
    alias.parent.mkdir(parents=True, exist_ok=True)
    alias.write_text(levels_alias_page(), encoding="utf-8")
    return {"paths": [BFE_PATH], "aliases": [LEVELS_ALIAS_PATH], "data": data_file}


__all__ = ["write_bfe", "bfe_page", "levels_alias_page", "LEVEL_NAMES"]
