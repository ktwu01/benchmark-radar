"""Record pages decode HTML entities as the browser's cards do (#1626)."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from benchmark_radar.describe import decode_entities, plain_summary
from benchmark_radar.record_pages import page_html

# Entities as sources send them: Zenodo's "&lt;0.5%", DataCite's escaped and
# double-escaped markup, Crossref's numeric quotes, and names the browser does
# not know, which both sides leave as they are.
CASES = [
    "top &lt;0.5% of scientists",
    "Schema &amp; Academic",
    "a&nbsp;b",
    "it&#8217;s",
    "&#x2014; and &#X2014;",
    "&AMP; upper case",
    "&mdash; and &tau; stay",
    "&lt;p&gt;&lt;strong&gt;Bold&lt;/strong&gt; text&lt;/p&gt;",
    "&amp;lt;p&amp;gt;twice&amp;lt;/p&amp;gt;",
    "p&lt;0.001 and p&gt;=0.084 are results",
    "&#0; &#1114112; out of range",
    "no entities at all",
    "",
]


def test_record_pages_decode_as_the_browser_does():
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    script = Path("site/assets/app.js").read_text(encoding="utf-8")
    helpers = script[script.index("const NAMED_ENTITIES") : script.index("function slugParts")]
    program = (
        helpers
        + f"const cases = {json.dumps(CASES)};"
        + "console.log(JSON.stringify(cases.map((c) => [decodeEntities(c), plainSummary(c)])));"
    )
    browser = json.loads(
        subprocess.run(
            [node, "-e", program], capture_output=True, text=True, check=True, timeout=60
        ).stdout
    )
    assert [[decode_entities(case), plain_summary(case)] for case in CASES] == browser


def test_a_surrogate_entity_stays_escaped():
    # The browser would make a lone surrogate, which cannot be written as UTF-8.
    assert decode_entities("&#55357;") == "&#55357;"


def test_the_record_page_shows_decoded_text_escaped_once():
    item = {
        "source": "Zenodo",
        "source_id": "1",
        "title": "Schema &amp; Academic",
        "url": "https://zenodo.org/records/1",
        "summary": "Ranked in the top &lt;0.5%. &lt;script&gt;alert(1)&lt;/script&gt;",
        "authors": ["Ana &amp; Bo"],
        "organizations": ["R&amp;D Center"],
    }
    page = page_html("zenodo/1", item)
    assert "top &lt;0.5%" in page and "&amp;lt;" not in page
    assert "<h1>Schema &amp; Academic</h1>" in page
    # Names read as the card's compactNames shows them.
    assert "<dd>Ana &amp; Bo</dd>" in page and "<dd>R&amp;D Center</dd>" in page
    # Decoded markup is escaped on the page and in its JSON-LD, never run.
    assert "<script>alert" not in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page
