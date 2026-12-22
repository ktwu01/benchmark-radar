"""The leaderboard's score ranking links each benchmark to its page (#1109).

/leaderboard/ seeds its score ranking for readers and crawlers without
scripts, but each name was only a button that opens the score view, so the
ranking linked to none of the benchmark pages it lists. Each row now carries a
page link beside the button, and the renderer that replaces the seed draws the
same one. (The "Most documented" rows are linked in #1636.)

The tests check behaviour, not presentation: where each link goes, that it is
not nested in the button, and that the button still opens the score view.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from html.parser import HTMLParser

import pytest

from benchmark_radar.app_seeds import _score_ranking_seed
from benchmark_radar.score_summary import score_summary

SCORE_LIST = '<ol class="leaderboard-top-list" id="score-ranking-list"></ol>'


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
            "score_summary": score_summary([{"value": 90}] * 3),
        }
        for slug in slugs
    ]
    markup = _score_ranking_seed({}, index)[SCORE_LIST]
    rows = []
    for body in re.findall(r"<li[^>]*>(.*?)</li>", markup):
        row = _Row()
        row.feed(body)
        rows.append(row)
    return rows


def test_the_seed_links_each_row_to_its_page_beside_the_button():
    (row,) = _seeded_rows("math-500")
    assert row.buttons == 1
    # One link, to the page, and not inside the button, where it would be
    # invalid markup and would swallow the button's click.
    assert row.links == [("/benchmarks/math-500/", False)]


def test_a_row_without_a_page_slug_gets_no_link():
    (row,) = _seeded_rows("../etc")
    assert row.buttons == 1 and row.links == []


# renderScoreRanking, run as written in app.js against a minimal element tree.
_RENDER = r"""
const source = require("fs").readFileSync("site/assets/app.js", "utf8");
const start = source.indexOf("function renderScoreRanking(");
const body = source.slice(start, source.indexOf("\n}\n", start) + 2);
const make = (tag, options = {}, children = []) => ({
  tag, attrs: options.attrs || {}, text: options.text, listeners: {},
  children: children.filter(Boolean),
  addEventListener(type, fn) { this.listeners[type] = fn; },
});
const hosts = {};
const opened = [];
const render = new Function(
  "element", "replaceChildren", "byId", "state", "t", "openSaturation",
  "recordSourceLabel", "scoreSummaryLabel", "metricLabel", "BENCHMARK_SEARCH_LIMIT",
  `${body}; return renderScoreRanking;`,
)(
  make,
  (host, children) => { host.children = children; },
  (id) => (hosts[id] ||= make("div")),
  { lfrontier: null, scoreRankingExpanded: false },
  (text) => text,
  (id) => opened.push(id),
  () => "LLM Stats", () => "90", (n) => `${n} data points`, 50,
);
render(JSON.parse(process.argv[1]));
const walk = (node, inButton, out) => {
  if (node.tag === "a") out.links.push([node.attrs.href, inButton]);
  if (node.tag === "button") { out.buttons += 1; node.listeners.click?.(); }
  for (const child of node.children || []) walk(child, inButton || node.tag === "button", out);
  return out;
};
const rows = hosts["score-ranking-list"].children.map(
  (li) => walk(li, false, { links: [], buttons: 0 }),
);
console.log(JSON.stringify({ rows, opened }));
"""


def test_the_renderer_draws_the_link_the_seed_ships():
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    rows = [
        {
            "id": "math-500",
            "name": "MATH-500",
            "rank": 1,
            "source": "llm_stats",
            "summary": {"numeric_count": 3},
        },
        {
            "id": "gpqa-diamond",
            "name": "GPQA Diamond",
            "rank": 2,
            "source": "llm_stats",
            "summary": {"numeric_count": 2},
        },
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
        {"links": [["/benchmarks/math-500/", False]], "buttons": 1},
        {"links": [["/benchmarks/gpqa-diamond/", False]], "buttons": 1},
    ]
    # Each row's button still opens that benchmark's score view.
    assert result["opened"] == ["math-500", "gpqa-diamond"]
