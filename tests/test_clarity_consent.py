"""Exercise consent transitions through the actual browser loader."""

import html
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from benchmark_radar.blog_shell import extract_site_chrome, render_page
from benchmark_radar.site_not_found import not_found_page
from benchmark_radar.site_pages import write_benchmark_pages
from benchmark_radar.site_standalone import write_standalone_pages


def test_clarity_consent_behavior():
    node = shutil.which("node")
    assert node is not None, "Node.js is required for site behavior tests"
    result = subprocess.run(
        [node, "--test", "tests/clarity_consent_harness.mjs"],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_every_analytics_entry_point_has_a_place_to_change_consent(tmp_path):
    html = Path("site/index.html").read_text(encoding="utf-8")
    assert 'class="privacy-note"' in html
    # /logos.html and /guides/swe/ are wrapped in the shared chrome at build time.
    for page in write_standalone_pages(
        tmp_path,
        dashboard_html=html,
        app_js=Path("site/assets/app.js").read_text(encoding="utf-8"),
    ):
        assert 'class="privacy-note"' in page.read_text(encoding="utf-8"), page
    # 404.html is generated at build time from the shared chrome.
    missing = not_found_page(
        Path("site/index.html").read_text(encoding="utf-8"),
        Path("site/assets/app.js").read_text(encoding="utf-8"),
    )
    assert 'class="privacy-note"' in missing


def test_generated_reading_pages_share_consent_and_withdrawal(tmp_path):
    chrome = extract_site_chrome(Path("site/index.html").read_text())
    article = render_page(
        title="Daily brief",
        description="Evidence",
        canonical="https://benchmark-radar.org/blog/",
        body="<h1>Daily brief</h1>",
        chrome=chrome,
    )
    shards = tmp_path / "shards"
    shards.mkdir()
    (shards / "alpha.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "record": {"slug": "alpha", "name": "Alpha", "source": "test"},
                "scores_by_source": {},
            }
        )
    )
    output = tmp_path / "benchmarks"
    write_benchmark_pages(shards, output)
    pages = [article, *(p.read_text() for p in output.rglob("index.html"))]
    for page in pages:
        assert page.count('src="/assets/clarity.js"') == 1
        assert 'class="privacy-note"' in page
        assert "data-analytics-consent-reset" in page
        assert "Nothing loads until you accept" in " ".join(page.split())


# Runs inside the phone-sized frame, at the end of the page.
PHONE_PROBE = """
scrollTo({top: document.documentElement.scrollHeight, behavior: "instant"});
const bar = document.getElementById("analytics-consent");
const box = bar.getBoundingClientRect();
const onTop = (cls) => {
  const panel = document.body.appendChild(document.createElement("dialog"));
  panel.className = cls;
  panel.style.height = "100%";
  panel.open = true;
  const hit = document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2);
  panel.remove();
  return hit === panel;
};
parent.document.title = JSON.stringify({
  inView: box.top >= 0 && box.bottom <= innerHeight + 1,
  footerCovered: document.querySelector("footer").getBoundingClientRect().bottom > box.top + 1,
  buttons: [...bar.querySelectorAll("button")].map((b) => b.getBoundingClientRect().height),
  panelsCovered: ["models-panel", "direction-focus is-open", "share-queue"].filter(
    (cls) => !onTop(cls),
  ),
});
"""


def test_phone_consent_bar_covers_neither_the_footer_nor_an_opened_panel(tmp_path):
    """#1475: the banner hid the end of every page and the last row of open panels.

    Measured in a real browser, so the styles stay free to change.
    """
    names = ("google-chrome", "chromium", "chromium-browser", "chrome")
    chrome = next(filter(None, map(shutil.which, names)), None)
    if chrome is None:
        pytest.skip("Chrome is not installed")
    site = Path("site")
    page = re.sub(
        r"<script\b.*?</script>|<link\b[^>]*>",
        "",
        (site / "index.html").read_text(encoding="utf-8"),
        flags=re.DOTALL,
    )
    styles = (site / "assets/styles.css").read_text(encoding="utf-8")
    # The loader runs only on the live host; the frame has none.
    loader = (site / "assets/clarity.js").read_text(encoding="utf-8")
    loader = loader.replace("window.location.hostname", '"benchmark-radar.org"')
    page += f"<style>{styles}</style><script>{loader}</script><script>{PHONE_PROBE}</script>"
    # A frame gives the page a true phone width; a Chrome window has a minimum.
    outer = tmp_path / "phone.html"
    outer.write_text(
        f'<!doctype html><iframe width="390" height="844" srcdoc="{html.escape(page)}"></iframe>',
        encoding="utf-8",
    )
    result = subprocess.run(
        [
            chrome,
            "--headless",
            "--no-sandbox",
            f"--user-data-dir={tmp_path / 'profile'}",
            "--virtual-time-budget=5000",
            "--dump-dom",
            outer.as_uri(),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
    )
    title = re.search(r"<title>(.*?)</title>", result.stdout)
    assert title, result.stderr
    seen = json.loads(html.unescape(title[1]))
    assert seen["inView"]
    assert not seen["footerCovered"]
    assert not seen["panelsCovered"]
    # design.md: every button is at least 44px high.
    assert len(seen["buttons"]) == 2 and min(seen["buttons"]) >= 44
