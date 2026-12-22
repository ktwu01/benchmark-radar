"""The saturation browser links each benchmark to its page (#1109).

/saturation/ seeds its benchmark browser for readers and crawlers without
scripts, but each row was only a button that opens the saturation chart, so
the page linked to none of the benchmarks it lists. Each row now carries a
page link beside the button, and the renderer that replaces the seed draws the
same one.

The tests check behaviour, not presentation: where each link goes, that it is
not nested in the button, and that the button still opens the chart.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from html.parser import HTMLParser

import pytest

from benchmark_radar.app_seeds import _score_browser_seed
from benchmark_radar.score_summary import score_summary
from benchmark_radar.site_pages import benchmark_page_path

RESULTS = '<div id="benchmark-search-results"></div>'


class _Row(HTMLParser):
    """Each link's href, whether it sits inside a button, and the button count."""

    def __init__(self) -> None:
        super().__init__()
        self.links: list[tuple[str, bool]] = []
        self.buttons = 0
        self._in_button = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "button":
            self.buttons += 1
            self._in_button += 1
        elif tag == "a":
            self.links.append((dict(attrs).get("href") or "", self._in_button > 0))

    def handle_endtag(self, tag: str) -> None:
        if tag == "button":
            self._in_button -= 1


def _seeded_rows(*slugs: str) -> list[_Row]:
    index = [
        {
            "slug": slug,
            "name": slug.upper(),
            "source": "llm_stats",
            "score_summary": score_summary([{"value": 40}] * 3),
        }
        for slug in slugs
    ]
    markup = _score_browser_seed({}, index)[RESULTS]
    rows = []
    # One row per button: each starts where its button does.
    for body in re.split(r"(?=<div[^>]*><button)", markup)[1:]:
        row = _Row()
        row.feed(body)
        rows.append(row)
    return rows


def test_the_seed_links_each_benchmark_to_its_page_beside_the_button():
    rows = _seeded_rows("gpqa-diamond", "math-500")
    assert [row.buttons for row in rows] == [1, 1]
    # One link per row, to its page, outside the button, where it would be
    # invalid markup and would swallow the button's click.
    assert sorted(row.links[0] for row in rows) == [
        ("/benchmarks/gpqa-diamond/", False),
        ("/benchmarks/math-500/", False),
    ]
    assert all(len(row.links) == 1 for row in rows)


def test_a_row_without_a_page_slug_gets_no_link():
    (row,) = _seeded_rows("../etc")
    assert row.buttons == 1 and row.links == []


def test_only_a_slug_a_page_is_written_for_gets_a_path():
    assert benchmark_page_path("gpqa-diamond") == "/benchmarks/gpqa-diamond/"
    for slug in ("", "../etc", "Upper", "a/b", None, 3):
        assert benchmark_page_path(slug) is None


# scoreBrowseResultRow, run as written in app.js against a minimal element tree.
_RENDER = r"""
const source = require("fs").readFileSync("site/assets/app.js", "utf8");
const start = source.indexOf("function scoreBrowseResultRow(");
const body = source.slice(start, source.indexOf("\n}\n", start) + 2);
const make = (tag, options = {}, children = []) => ({
  tag, attrs: options.attrs || {}, text: options.text, listeners: {},
  children: children.filter(Boolean),
  addEventListener(type, fn) { this.listeners[type] = fn; },
});
const opened = [];
const row = new Function(
  "element", "state", "t", "openSaturation", "foldName", "latestMatchingModel",
  "recordSourceLabel", "benchmarkDateLabel", "formatDate", "matchesScoreCutoff",
  "benchmarkEvidenceBadges",
  `${body}; return scoreBrowseResultRow;`,
)(
  make,
  { benchmarkIndex: [], benchmarkModel: "", lfrontier: "" },
  (text) => text,
  (id) => opened.push(id),
  (text) => text, () => null, () => "LLM Stats", () => "Published", () => "Jan 1, 2025",
  () => true,
  () => null,
);
const walk = (node, inButton, out) => {
  if (node.tag === "a") out.links.push([node.attrs.href, inButton]);
  if (node.tag === "button") { out.buttons += 1; node.listeners.click?.(); }
  for (const child of node.children || []) walk(child, inButton || node.tag === "button", out);
  return out;
};
const rows = JSON.parse(process.argv[1]).map(
  (data) => walk(row(data), false, { links: [], buttons: 0 }),
);
console.log(JSON.stringify({ rows, opened }));
"""


def test_the_renderer_draws_the_link_the_seed_ships():
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    rows = [
        {"id": "gpqa-diamond", "name": "GPQA Diamond", "source": "llm_stats", "date": None},
        {"id": "math-500", "name": "MATH-500", "source": "llm_stats", "date": None},
    ]
    result = json.loads(
        subprocess.run(
            [node, "-e", _RENDER, json.dumps(rows)],
            capture_output=True,
            text=True,
            check=True,
            timeout=60,
        ).stdout
    )
    assert result["rows"] == [
        {"links": [["/benchmarks/gpqa-diamond/", False]], "buttons": 1},
        {"links": [["/benchmarks/math-500/", False]], "buttons": 1},
    ]
    # Each row's button still opens that benchmark's saturation chart.
    assert result["opened"] == ["gpqa-diamond", "math-500"]
