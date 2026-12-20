"""Serve the dashboard itself at its indexable view and utility paths.

Every dashboard view used to live at a query string, and a query string is not a
page: crawlers that do not run JavaScript saw only the homepage, and the four
views competed with each other for one ranking signal. Giving each view a path
fixed that, but the first attempt built a second, thinner site at those paths,
so a reader arriving from search got a ten-row table where the dashboard has a
ranked chart, a score frontier, and a search over the whole catalog. Worse, both
documents claimed the same canonical, so the thin one won.

So these pages are the dashboard. ``site/index.html`` is the only design, and
this module writes copies of it that differ in four ways:

* the head block between the ``br:head-seo`` markers carries the view's own
  title, summary, social card text, and canonical URL;
* a ``WebPage`` and ``BreadcrumbList`` block lands at the ``br:page-jsonld``
  marker, so a result can show where the page sits;
* the homepage's ``Organization``, ``WebSite`` and ``Dataset`` blocks, between
  the ``br:site-jsonld`` markers, are left out: they describe the project, and
  the page says what it is in its own ``WebPage`` block (#1109);
* the named view starts visible and Today starts hidden, or the named utility
  dialog starts open over Today;
* the named view's heading, or the open sheet's title, is the page's one h1,
  and the homepage h1 is an h2;
* the view or dialog's own containers arrive holding real content;
* the link for the route arrives with its active state and ``aria-current``.

Every substitution asserts its anchor and raises when it is missing, so an edit
to ``site/index.html`` that moves an anchor fails the build instead of quietly
publishing a page that describes the homepage.

The seeded rows go into the containers ``assets/app.js`` renders into, because
that script calls ``replaceChildren`` and overwrites them on first paint. That
is the point: a crawler and a reader on a slow connection get the ranking, and
nobody sees it twice. It also sets the rule these seeds follow: a seed must be
what the renderer would produce from the same data, never a summary written for
crawlers. A page that shows a visitor something other than what it shows a
crawler is lying to one of them.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .app_seeds import utility_seeds, view_item_lists, view_seeds
from .catalog_identity import load_equivalent_groups
from .feed import SITE_URL
from .model_scores import build_model_scores
from .site_shell import breadcrumb_schema, esc, json_ld, webpage_schema

# Published in this order. "map" is the view key; its path is /explore/.
APP_VIEWS: tuple[str, ...] = ("library", "models", "leaderboard", "saturation", "trends", "map")
UTILITY_PAGES: tuple[str, ...] = ("cli", "cite", "rubric")
UNLISTED_ROUTES = frozenset({"map", "rubric"})

HEAD_SEO_OPEN = "<!-- br:head-seo -->"
HEAD_SEO_CLOSE = "<!-- /br:head-seo -->"
PAGE_JSONLD = "<!-- br:page-jsonld -->"
SITE_JSONLD_OPEN = "<!-- br:site-jsonld -->"
SITE_JSONLD_CLOSE = "<!-- /br:site-jsonld -->"
HOME_NAV_ACTIVE = (
    '<button type="button" class="nav-active" data-view="today" '
    'aria-controls="today-view" aria-current="page">'
)
HOME_NAV_INACTIVE = '<button type="button" data-view="today" aria-controls="today-view">'

# The paper award strip belongs to Today. `syncNavState` in site/assets/app.js
# hides it on every other route, but only once the script has run: until then
# it took 45px above the page, and the whole page moved up when it went (#947).
AWARD_BANNER = '<aside class="hf-upvote-banner">'
AWARD_BANNER_HIDDEN = '<aside class="hf-upvote-banner" hidden>'

# Breadcrumb names, matching the navigation labels a reader clicked to get here.
VIEW_LABELS = {
    "library": "Library",
    "models": "Models",
    "leaderboard": "Landscape",
    "saturation": "Saturation",
    "trends": "Trends",
    "map": "Explore",
}
UTILITY_LABELS = {
    "cli": "CLI",
    "cite": "Cite",
    "rubric": "Scoring rubric",
}

# /saturation/ shares the score-plateau card instead of the search card the
# other pages share, because that chart is what the page shows
# (scripts/generate_saturation_og_image.py writes it at deploy time).
SATURATION_CARD = f"{SITE_URL}/assets/og-card-saturation.png"
SATURATION_CARD_ALT = (
    "Benchmark Radar: where benchmark scores start to plateau, with cited score "
    "frontiers across GPQA Diamond, Humanity's Last Exam, Terminal-Bench and "
    "SWE-bench Verified."
)
_CARD_IMAGE = re.compile(
    r'(<meta (?:property="og:image"|name="twitter:image") content=")([^"]*)(">)'
)
_CARD_ALT = re.compile(r'(property="og:image:alt"\s+content=")([^"]*)(")')

_SEO_BLOCK = r"const\s+{name}\s*=\s*\{{(.*?)^\s*\}};"
_SEO_ENTRY = re.compile(
    r"^(?P<indent>[ \t]+)(?P<page>[\w-]+):\s*\{\s*"
    r"(?P<body>.*?)^(?P=indent)\},?\s*$",
    re.DOTALL | re.MULTILINE,
)
_SEO_FIELD = re.compile(r'^\s*(\w+):\s*\n?\s*"((?:[^"\\]|\\.)*)",?$', re.MULTILINE)
_COLOR_TABLE = re.compile(r"const CATEGORY_COLORS = \{(.*?)\};", re.DOTALL)
_COLOR_ENTRY = re.compile(r'(\w+):\s*"(#[0-9a-fA-F]+)"')
_FALLBACK_COLORS = re.compile(r"const FALLBACK_COLORS = \[(.*?)\];", re.DOTALL)


class AppPageError(RuntimeError):
    """An anchor this module substitutes into no longer exists in the source."""


def _unescape_js(value: str) -> str:
    return value.replace('\\"', '"').replace("\\\\", "\\")


def _load_seo(
    app_js: Path, constant: str, required_pages: tuple[str, ...]
) -> dict[str, dict[str, str]]:
    """Parse one flat SEO table owned by the browser application."""
    source = app_js.read_text(encoding="utf-8")
    block = re.search(_SEO_BLOCK.format(name=re.escape(constant)), source, re.DOTALL | re.MULTILINE)
    if not block:
        raise AppPageError(f"{constant} block not found in {app_js}")
    pages: dict[str, dict[str, str]] = {}
    for entry in _SEO_ENTRY.finditer(block.group(1)):
        page = entry.group("page")
        body = entry.group("body")
        fields = {name: _unescape_js(value) for name, value in _SEO_FIELD.findall(body)}
        missing = sorted({"title", "description", "canonical"} - fields.keys())
        if missing:
            raise AppPageError(f"{constant}.{page} is missing {missing}")
        pages[page] = fields
    absent = sorted(set(required_pages) - pages.keys())
    if absent:
        raise AppPageError(f"{constant} is missing {absent}")
    return pages


def load_view_seo(app_js: Path) -> dict[str, dict[str, str]]:
    """Read each view's title, summary and canonical path out of assets/app.js.

    Parsed rather than restated in Python. The browser needs these strings at
    runtime to rewrite the head when a reader switches view without a page load,
    so app.js has to own them. A second copy here would drift silently, and the
    symptom would be a page whose crawled title and shared title disagree.
    """
    return _load_seo(app_js, "VIEW_SEO", APP_VIEWS)


def load_utility_seo(app_js: Path) -> dict[str, dict[str, str]]:
    """Read utility-page metadata from the table used during client routing."""
    return _load_seo(app_js, "UTILITY_SEO", UTILITY_PAGES)


def load_category_colors(glyphs_js: Path) -> tuple[dict[str, str], list[str]]:
    """Read the domain swatch palette out of assets/glyphs.js, for the same reason."""
    source = glyphs_js.read_text(encoding="utf-8")
    table = _COLOR_TABLE.search(source)
    fallback = _FALLBACK_COLORS.search(source)
    if not table or not fallback:
        raise AppPageError(f"CATEGORY_COLORS or FALLBACK_COLORS not found in {glyphs_js}")
    colors = dict(_COLOR_ENTRY.findall(table.group(1)))
    fallbacks = re.findall(r'"(#[0-9a-fA-F]+)"', fallback.group(1))
    if not colors or not fallbacks:
        raise AppPageError(f"category palette in {glyphs_js} parsed empty")
    return colors, fallbacks


def _replace_once(document: str, old: str, new: str, *, what: str) -> str:
    found = document.count(old)
    if found != 1:
        raise AppPageError(f"expected exactly one {what} in site/index.html, found {found}")
    return document.replace(old, new, 1)


def _replace_between(document: str, open_marker: str, close_marker: str, body: str) -> str:
    start = document.find(open_marker)
    end = document.find(close_marker, start + 1)
    if start == -1 or end == -1:
        raise AppPageError(f"markers {open_marker} .. {close_marker} not found in site/index.html")
    return f"{document[: start + len(open_marker)]}\n{body}    {document[end:]}"


def _drop_site_jsonld(document: str) -> str:
    """Leave out the homepage's own structured data, markers included."""
    for marker in (SITE_JSONLD_OPEN, SITE_JSONLD_CLOSE):
        found = document.count(marker)
        if found != 1:
            raise AppPageError(f"expected exactly one {marker} in site/index.html, found {found}")
    start = document.index(SITE_JSONLD_OPEN)
    end = document.index(SITE_JSONLD_CLOSE) + len(SITE_JSONLD_CLOSE)
    if end < start:
        raise AppPageError("br:site-jsonld markers are out of order in site/index.html")
    # The line the open marker sits on goes too, so no blank line is left.
    start = document.rfind("\n", 0, start) + 1
    end = document.find("\n", end) + 1 or len(document)
    return document[:start] + document[end:]


def _head_seo(seo: dict[str, str]) -> str:
    title = esc(seo["title"])
    description = esc(seo["description"])
    canonical = f"{SITE_URL}{seo['canonical']}"
    return f"""    <meta name="description" content="{description}">
    <title>{title}</title>
    <meta property="og:title" content="{title}">
    <meta property="og:description" content="{description}">
    <meta property="og:url" content="{canonical}">
    <meta name="twitter:title" content="{title}">
    <meta name="twitter:description" content="{description}">
    <link rel="canonical" href="{canonical}">
"""


def _saturation_card(document: str) -> str:
    """Point the og:image, twitter:image and alt text at the saturation card."""
    document, images = _CARD_IMAGE.subn(rf"\g<1>{SATURATION_CARD}\g<3>", document)
    document, alts = _CARD_ALT.subn(rf"\g<1>{esc(SATURATION_CARD_ALT)}\g<3>", document)
    if images != 2 or alts != 1:
        raise AppPageError(
            f"expected og:image, twitter:image and og:image:alt once each, "
            f"found {images} images and {alts} alt texts"
        )
    return document


def _item_list_schema(canonical: str, name: str, items: list[tuple[str, str]]) -> dict[str, Any]:
    """The benchmarks a view lists first, in order, each with its page (#1109)."""
    return {
        "@context": "https://schema.org",
        "@type": "ItemList",
        "@id": f"{canonical}#items",
        "name": name,
        "numberOfItems": len(items),
        "itemListElement": [
            {"@type": "ListItem", "position": position, "name": title, "url": f"{SITE_URL}{path}"}
            for position, (title, path) in enumerate(items, start=1)
        ],
    }


def _page_jsonld(
    label: str,
    seo: dict[str, str],
    item_list: tuple[str, list[tuple[str, str]]] | None = None,
) -> str:
    canonical = f"{SITE_URL}{seo['canonical']}"
    blocks: tuple[dict[str, Any], ...] = (
        webpage_schema(
            title=seo["title"],
            description=seo["description"],
            canonical=canonical,
            languages=("en", "zh-Hans"),
        ),
        breadcrumb_schema(
            ("Benchmark Radar", f"{SITE_URL}/"),
            (label, canonical),
            canonical=canonical,
        ),
    )
    if item_list:
        blocks += (_item_list_schema(canonical, *item_list),)
    return "\n".join(
        f'    <script type="application/ld+json">{json_ld(block)}</script>' for block in blocks
    )


def _open_on(document: str, view: str) -> str:
    """Start on the named view instead of Today, leaving the other sections alone."""
    document = _replace_once(
        document,
        '<section class="view" id="today-view" aria-label="Today">',
        '<section class="view" id="today-view" aria-label="Today" hidden>',
        what="today view section",
    )
    opening = re.compile(rf'<section class="view" id="{view}-view"([^>]*) hidden>')
    if not opening.search(document):
        raise AppPageError(f"{view}-view section is not present and hidden in site/index.html")
    return opening.sub(rf'<section class="view" id="{view}-view"\1>', document, count=1)


_HOME_H1 = re.compile(r'<h1 (class="visually-hidden"[^>]*)>(.*?)</h1>', re.DOTALL)


def _promote_view_heading(document: str, view: str) -> str:
    """Make the named view's heading the page's one h1.

    Search engines read the whole document, hidden views included, so a page
    with one h1 per view told Bing it had seven main topics (issue #945). The
    shared document carries only the homepage h1; on a view's own page that
    heading steps down to h2 and the view's heading steps up. Both tags are
    styled alike, so nothing on screen moves.
    """
    document, demoted = _HOME_H1.subn(r"<h2 \1>\2</h2>", document, count=1)
    if demoted != 1:
        raise AppPageError("homepage h1 not found in site/index.html")
    heading = re.compile(rf'<h2 (id="{view}-heading"[^>]*)>(.*?)</h2>', re.DOTALL)
    document, promoted = heading.subn(r"<h1 \1>\2</h1>", document, count=1)
    if promoted != 1:
        raise AppPageError(f"{view}-heading h2 not found in site/index.html")
    return document


def _promote_utility_title(document: str, page: str) -> str:
    """Make the open sheet's title the page's one h1 on /cli/, /cite/, /rubric/.

    The sheet is what the page is about; the homepage h1 behind it describes
    another page. The title keeps its look in either tag (styles.css).
    """
    document, demoted = _HOME_H1.subn(r"<h2 \1>\2</h2>", document, count=1)
    if demoted != 1:
        raise AppPageError("homepage h1 not found in site/index.html")
    title = re.compile(rf'<h2 (class="[^"]*\b{page}-title"[^>]*)>(.*?)</h2>', re.DOTALL)
    document, promoted = title.subn(r"<h1 \1>\2</h1>", document, count=1)
    if promoted != 1:
        raise AppPageError(f"{page}-title h2 not found in the {page} seed")
    return document


def _with_active_attributes(opening_tag: str) -> str:
    """Add the same active class and page-current state syncNavState applies."""
    class_match = re.search(r'\bclass="([^"]*)"', opening_tag)
    if class_match:
        classes = class_match.group(1).split()
        if "nav-active" not in classes:
            classes.append("nav-active")
        opening_tag = (
            opening_tag[: class_match.start(1)]
            + " ".join(classes)
            + opening_tag[class_match.end(1) :]
        )
    else:
        opening_tag = f'{opening_tag[:-1]} class="nav-active">'
    if 'aria-current="' in opening_tag:
        return re.sub(r'aria-current="[^"]*"', 'aria-current="page"', opening_tag)
    return f'{opening_tag[:-1]} aria-current="page">'


def _activate_navigation(document: str, page: str, *, utility: bool = False) -> str:
    """Ship an honest active navigation state before app.js runs."""
    if utility:
        element_id = {"cli": "cli-nav", "cite": "cite-nav"}[page]
        selector = re.compile(rf'<(?:a|button)\b(?=[^>]*\bid="{element_id}")[^>]*>')
    else:
        selector = re.compile(rf'<(?:a|button)\b(?=[^>]*\bdata-view="{page}")[^>]*>')
    matches = list(selector.finditer(document))
    if len(matches) != 1:
        raise AppPageError(f"expected one navigation item for {page}, found {len(matches)}")
    match = matches[0]
    opening = _with_active_attributes(match.group(0))
    if utility:
        if 'aria-expanded="' in opening:
            opening = re.sub(r'aria-expanded="[^"]*"', 'aria-expanded="true"', opening)
        else:
            opening = f'{opening[:-1]} aria-expanded="true">'
    return f"{document[: match.start()]}{opening}{document[match.end() :]}"


def _deactivate_home_navigation(document: str) -> str:
    """Replace the template's default current item on every non-home route."""
    return _replace_once(
        document,
        HOME_NAV_ACTIVE,
        HOME_NAV_INACTIVE,
        what="active Today navigation item",
    )


def _hide_award_banner(document: str) -> str:
    """Ship every route but the homepage with the award strip already hidden."""
    return _replace_once(document, AWARD_BANNER, AWARD_BANNER_HIDDEN, what="paper award banner")


def _open_dialog(document: str, page: str) -> str:
    selector = re.compile(rf'<dialog\b(?=[^>]*\bid="{page}-dialog")[^>]*>')
    matches = list(selector.finditer(document))
    if len(matches) != 1:
        raise AppPageError(f"expected one {page} dialog, found {len(matches)}")
    match = matches[0]
    opening = match.group(0)
    if not re.search(r"\sopen(?:\s|=|>)", opening):
        opening = f"{opening[:-1]} open>"
    if not re.search(r"\sdata-seed(?:\s|=|>)", opening):
        opening = f"{opening[:-1]} data-seed>"
    return f"{document[: match.start()]}{opening}{document[match.end() :]}"


def render_app_page(
    template: str,
    view: str,
    seo: dict[str, str],
    seeds: dict[str, str],
    item_list: tuple[str, list[tuple[str, str]]] | None = None,
) -> str:
    """Build one published page out of the dashboard document."""
    document = _replace_between(template, HEAD_SEO_OPEN, HEAD_SEO_CLOSE, _head_seo(seo))
    document = _drop_site_jsonld(document)
    document = _replace_once(
        document,
        PAGE_JSONLD,
        f"{PAGE_JSONLD}\n{_page_jsonld(VIEW_LABELS[view], seo, item_list)}",
        what="page JSON-LD marker",
    )
    document = _open_on(document, view)
    document = _promote_view_heading(document, view)
    if view == "saturation":
        document = _saturation_card(document)
    document = _deactivate_home_navigation(document)
    document = _hide_award_banner(document)
    if view not in UNLISTED_ROUTES:
        document = _activate_navigation(document, view)
    for anchor, replacement in seeds.items():
        document = _replace_once(document, anchor, replacement, what=f"{view} seed container")
    return document


def render_utility_page(
    template: str,
    page: str,
    seo: dict[str, str],
    seeds: dict[str, str],
) -> str:
    """Build a utility route as the original dashboard with its sheet open."""
    document = _replace_between(template, HEAD_SEO_OPEN, HEAD_SEO_CLOSE, _head_seo(seo))
    document = _drop_site_jsonld(document)
    document = _replace_once(
        document,
        PAGE_JSONLD,
        f"{PAGE_JSONLD}\n{_page_jsonld(UTILITY_LABELS[page], seo)}",
        what="page JSON-LD marker",
    )
    document = _deactivate_home_navigation(document)
    document = _hide_award_banner(document)
    if page not in UNLISTED_ROUTES:
        document = _activate_navigation(document, page, utility=True)
    document = _open_dialog(document, page)
    for anchor, replacement in seeds.items():
        document = _replace_once(document, anchor, replacement, what=f"{page} seed container")
    return _promote_utility_title(document, page)


def write_app_pages(
    dashboard: dict[str, Any],
    site_dir: Path,
    equivalences: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Publish the dashboard at each view's own path.

    A view with nothing to show is not published. ``/leaderboard/`` on a build
    without the curated registry would carry the leaderboard's title and
    canonical over whatever the runtime falls back to showing, and a URL that
    describes a page nobody can see is worse than a URL that does not exist yet.
    The returned paths are what the sitemap lists, so the two cannot disagree.

    With no `equivalences` given, the reviewed groups are read from
    `data/catalog/identity.yml`: the Models seed is rebuilt from the shards
    here, and without them it reports equivalent records as sharing no
    benchmark (#1129).
    """
    template = (site_dir / "index.html").read_text(encoding="utf-8")
    app_js = site_dir / "assets" / "app.js"
    seo = load_view_seo(app_js)
    utility_seo = load_utility_seo(app_js)
    palette = load_category_colors(site_dir / "assets" / "glyphs.js")
    index_path = site_dir / "data" / "benchmark-index.json"
    catalog = json.loads(index_path.read_text(encoding="utf-8")) if index_path.exists() else {}
    catalog_index = catalog.get("benchmarks", [])
    documents = catalog.get("document_registry")
    # The Models matrix is rebuilt from the catalog shards here, as classify's
    # write_model_scores does, because classify writes model-scores.json only
    # after these pages: reading the file would seed /models/ with the previous
    # build's scores.
    shard_dir = site_dir / "data" / "benchmarks"
    model_scores = None
    if shard_dir.is_dir() and next(shard_dir.glob("*.json"), None) is not None:
        if equivalences is None:
            equivalences = load_equivalent_groups()
        model_scores = build_model_scores(shard_dir, equivalences)
    seed_dashboard = dict(dashboard)
    seed_dashboard["model_card_leaderboard"] = {
        **(documents or {}),
        "entries": [
            {**entry, "card_count": entry["document_count"]}
            for entry in (documents or {}).get("entries", [])
        ],
    }
    seeds = view_seeds(
        seed_dashboard,
        palette,
        catalog_index,
        library_taxonomy=catalog.get("library_taxonomy"),
        model_scores=model_scores,
        documents=documents,
    )
    item_lists = view_item_lists(seed_dashboard, catalog_index)
    dialog_seeds = utility_seeds(dashboard)
    written: list[Path] = []
    published: list[str] = []
    for view in APP_VIEWS:
        path = seo[view]["canonical"]
        output = site_dir / path.strip("/") / "index.html"
        if not seeds[view]:
            # A view that lost its data has to lose its page too. Leaving the
            # last build's copy on disk would keep serving a URL this build
            # dropped from the sitemap, under a canonical still claiming it.
            output.unlink(missing_ok=True)
            continue
        output.parent.mkdir(parents=True, exist_ok=True)
        staging = output.with_name("index.html.tmp")
        staging.write_text(
            render_app_page(template, view, seo[view], seeds[view], item_lists.get(view)),
            encoding="utf-8",
        )
        staging.replace(output)
        written.append(output)
        published.append(path)
    for page in UTILITY_PAGES:
        path = utility_seo[page]["canonical"]
        output = site_dir / path.strip("/") / "index.html"
        if not dialog_seeds[page]:
            output.unlink(missing_ok=True)
            continue
        output.parent.mkdir(parents=True, exist_ok=True)
        staging = output.with_name("index.html.tmp")
        staging.write_text(
            render_utility_page(
                template,
                page,
                utility_seo[page],
                dialog_seeds[page],
            ),
            encoding="utf-8",
        )
        staging.replace(output)
        written.append(output)
        published.append(path)
    return {"page_count": len(written), "outputs": written, "paths": published}
