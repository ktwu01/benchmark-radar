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
from html.parser import HTMLParser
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
    StandalonePage("arena.html", "/arena/", "arena-view"),
)


class _Head(HTMLParser):
    """What a source's <head> says about the page, read by a real HTML parser."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.meta: dict[str, str] = {}
        self.canonical = ""
        # Re-emitted from parsed attributes, never copied as raw source text.
        self.assets: list[str] = []
        self._inside: str | None = None
        self._style: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {name: value or "" for name, value in attrs}
        if tag == "meta" and "name" in values:
            self.meta[values["name"]] = values.get("content", "")
        elif tag == "link" and values.get("rel") == "canonical":
            self.canonical = values.get("href", "")
        elif tag == "link" and values.get("rel") == "stylesheet":
            href = values.get("href", "")
            if href not in _CHROME_ASSETS:
                self.assets.append(f'<link rel="stylesheet" href="{html.escape(href)}">')
        elif tag == "script" and values.get("src"):
            src = values["src"]
            if src not in _CHROME_ASSETS:
                kind = values.get("type")
                extra = f' type="{html.escape(kind)}"' if kind else ""
                extra += " defer" if "defer" in values else ""
                self.assets.append(f'<script src="{html.escape(src)}"{extra}></script>')
        elif tag in ("title", "style"):
            self._inside = tag
            self._style = []

    def handle_data(self, data: str) -> None:
        if self._inside == "title":
            self.title += data
        elif self._inside == "style":
            self._style.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "style" and self._inside == "style":
            self.assets.append("<style>" + "".join(self._style) + "</style>")
        if tag == self._inside:
            self._inside = None


def standalone_page(
    page: StandalonePage, source_html: str, dashboard_html: str, app_js: str
) -> str:
    """Wrap one hand-written source document in the shared site chrome."""
    head = _Head()
    head.feed(source_html.split("<body", 1)[0])
    head.close()
    if not head.title.strip() or not head.meta.get("description"):
        raise ValueError(
            f"{page.source} needs a <title> and a meta description; "
            "site_standalone.py cannot publish it"
        )
    main = re.search(r"<main[^>]*>(.*)</main>", source_html, re.S)
    if not main:
        raise ValueError(f"{page.source} has no <main>; site_standalone.py cannot publish it")
    # A source's own notes to its editors are not published.
    body = re.sub(r"<!--.*?-->", "", main.group(1), flags=re.S).strip()
    chrome = extract_site_chrome(dashboard_html, active_path=None)
    return render_page(
        title=head.title.strip(),
        description=head.meta["description"],
        canonical=head.canonical,
        body=body,
        chrome=chrome,
        chrome_i18n=chrome_i18n_table(chrome, app_js),
        extra_head="\n".join(head.assets),
        view_class=page.view_class,
        robots=head.meta.get("robots") or _DEFAULT_ROBOTS,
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
