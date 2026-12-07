"""The 404 page, in the same masthead, nav and footer as every other page.

A reader who mistypes an address should still see the site they meant to reach,
with its search and sections one click away. The page was a hand-written stub
with no chrome; it is now rendered from ``site/index.html`` like /about/ and /bfe/.

Three things differ from a content page. GitHub Pages serves this one file at
every missing address, so it carries no canonical or og:url and is ``noindex``.
No nav entry is marked current, because a missing page belongs to no section.
And it loads ``route-recovery.js``, which rescues the Models route and mixed-case
record paths before the reader sees the error.
"""

from __future__ import annotations

from pathlib import Path

from .blog_shell import chrome_i18n_table, extract_site_chrome, render_page

ROUTE_RECOVERY = '<script src="/assets/route-recovery.js"></script>'

BODY = """<section class="view">
<h1>Page not found</h1>
<p>This address is unavailable. You can search for benchmarks from the homepage.</p>
<p><a href="/">Search benchmarks</a> · <a href="/?view=models">Open Models</a></p>
</section>"""


def not_found_page(dashboard_html: str, app_js: str) -> str:
    chrome = extract_site_chrome(dashboard_html, active_path=None)
    return render_page(
        title="Page not found | Benchmark Radar",
        description="This address is unavailable.",
        canonical="",
        body=BODY,
        chrome=chrome,
        chrome_i18n=chrome_i18n_table(chrome, app_js),
        extra_head=ROUTE_RECOVERY,
        robots="noindex",
    )


def write_not_found(site_dir: Path) -> Path:
    """Write ``site/404.html`` from the shared chrome in ``site/index.html``."""
    page = site_dir / "404.html"
    page.write_text(
        not_found_page(
            (site_dir / "index.html").read_text(encoding="utf-8"),
            (site_dir / "assets" / "app.js").read_text(encoding="utf-8"),
        ),
        encoding="utf-8",
    )
    return page


__all__ = ["not_found_page", "write_not_found"]
