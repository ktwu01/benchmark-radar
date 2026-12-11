"""Hand-written standalone pages, published inside the shared site chrome (#1540).

/guides/swe/ and /logos.html are curated by hand rather than generated from
the corpus, so they used to be committed straight into ``site/`` as complete
documents. That kept them out of the masthead and footer every other page
reuses from ``site/index.html``: a reader who landed on the guide had no nav,
no footer, and no way to cite the work.

Their sources now live in ``src/benchmark_radar/pages/`` as complete HTML
documents, still edited by hand and still openable on their own. The build
keeps each source's title, description, robots and canonical, its own
stylesheets and scripts, and the contents of its ``<main>``, and wraps them
with ``render_page`` like /talks/ and /showcase/. The source's own styles must
be scoped to its view class so they never restyle the shared chrome.

The slide decks under ``site/talks/<venue>-<year>/`` stay outside this: a deck
is a fixed 16:9 full-screen page that the chrome would break.
"""

from __future__ import annotations

import html
import re
from pathlib import Path
from typing import NamedTuple

from .blog_shell import chrome_i18n_table, extract_site_chrome, render_page

PAGES_SOURCE_DIR = Path(__file__).resolve().parent / "pages"

# render_page already loads these, so a source's own copy is not repeated.
_CHROME_ASSETS = ("/assets/styles.css", "/assets/clarity.js")
_DEFAULT_ROBOTS = "index,follow,max-image-preview:large"


class StandalonePage(NamedTuple):
    source: str  # relative to PAGES_SOURCE_DIR
    path: str  # the published URL path
    view_class: str  # the class the source's own styles are scoped to


STANDALONE_PAGES: tuple[StandalonePage, ...] = (
    StandalonePage("guides/swe.html", "/guides/swe/", "guide-view"),
    StandalonePage("logos.html", "/logos.html", "logos-view"),
)


def _required(pattern: str, document: str, what: str, source: str) -> re.Match[str]:
    found = re.search(pattern, document, re.S)
    if not found:
        raise ValueError(f"{source} has no {what}; site_standalone.py cannot publish it")
    return found


def _meta(document: str, name: str) -> str | None:
    found = re.search(
        r'<meta\s+name="' + re.escape(name) + r'"\s+content="([^"]*)"\s*/?>', document, re.S
    )
    return html.unescape(found.group(1)) if found else None


def standalone_page(
    page: StandalonePage, source_html: str, dashboard_html: str, app_js: str
) -> str:
    """Wrap one hand-written source document in the shared site chrome."""
    # A source's own notes to its editors are not published.
    source_html = re.sub(r"<!--.*?-->", "", source_html, flags=re.S)
    head = _required(r"<head>(.*?)</head>", source_html, "<head>", page.source).group(1)
    title = html.unescape(
        _required(r"<title>(.*?)</title>", head, "<title>", page.source).group(1).strip()
    )
    description = _meta(head, "description")
    if description is None:
        raise ValueError(f"{page.source} has no meta description; site_standalone.py needs one")
    canonical = re.search(r'<link\s+rel="canonical"\s+href="([^"]+)"', head)
    main = _required(r"<main[^>]*>(.*?)</main>", source_html, "<main>", page.source).group(1)

    extra = [
        tag
        for tag in re.findall(
            r'<link\s+rel="stylesheet"[^>]*>|<script\s+src="[^"]*"[^>]*></script>|<style>.*?</style>',
            head,
            re.S,
        )
        if not any(asset in tag for asset in _CHROME_ASSETS)
    ]
    chrome = extract_site_chrome(dashboard_html, active_path=None)
    return render_page(
        title=title,
        description=description,
        canonical=canonical.group(1) if canonical else "",
        body=main.strip(),
        chrome=chrome,
        chrome_i18n=chrome_i18n_table(chrome, app_js),
        extra_head="\n".join(extra),
        view_class=page.view_class,
        robots=_meta(head, "robots") or _DEFAULT_ROBOTS,
    )


def _output_path(site_dir: Path, path: str) -> Path:
    relative = path.strip("/")
    return site_dir / relative / "index.html" if path.endswith("/") else site_dir / relative


def write_standalone_pages(
    site_dir: Path,
    *,
    dashboard_html: str | None = None,
    app_js: str | None = None,
    source_dir: Path = PAGES_SOURCE_DIR,
    pages: tuple[StandalonePage, ...] = STANDALONE_PAGES,
) -> list[Path]:
    """Write every standalone page into ``site_dir``; return the files written."""
    if dashboard_html is None:
        dashboard_html = (site_dir / "index.html").read_text(encoding="utf-8")
    if app_js is None:
        app_js = (site_dir / "assets" / "app.js").read_text(encoding="utf-8")
    written = []
    for page in pages:
        source_html = (source_dir / page.source).read_text(encoding="utf-8")
        output = _output_path(site_dir, page.path)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(
            standalone_page(page, source_html, dashboard_html, app_js), encoding="utf-8"
        )
        written.append(output)
    return written


__all__ = ["STANDALONE_PAGES", "StandalonePage", "standalone_page", "write_standalone_pages"]
