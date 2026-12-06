"""The 404 page wears the shared chrome but stays unindexed and section-less."""

from pathlib import Path

from benchmark_radar.blog_shell import extract_site_chrome
from benchmark_radar.site_not_found import write_not_found


def test_404_has_the_shared_masthead_and_footer(tmp_path):
    site = Path("site")
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text((site / "index.html").read_text())
    (tmp_path / "assets" / "app.js").write_text((site / "assets" / "app.js").read_text())
    page = write_not_found(tmp_path).read_text()
    chrome = extract_site_chrome((site / "index.html").read_text(), active_path=None)
    assert chrome.header in page
    assert chrome.footer in page
    assert "<h1>Page not found</h1>" in page
    assert '<meta name="robots" content="noindex">' in page
    assert 'rel="canonical"' not in page
    assert 'property="og:url"' not in page
    assert 'aria-current="page"' not in page
