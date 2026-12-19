"""The leaderboard's score ranking links each benchmark to its page (#1109).

/leaderboard/ seeds its score ranking for readers and crawlers without
scripts, but each name was only a button that opens the score view, so the
ranking linked to none of the benchmark pages it lists. Each row now carries a
page link beside the button, and the renderer that replaces the seed draws the
same one. (The "Most documented" rows are linked in #1636.)
"""

from __future__ import annotations

import re
from pathlib import Path

from benchmark_radar.app_seeds import _score_ranking_seed
from benchmark_radar.score_summary import score_summary

SCORE_LIST = '<ol class="leaderboard-top-list" id="score-ranking-list"></ol>'


def _rows(markup: str) -> list[str]:
    return re.findall(r'<li class="leaderboard-top-row">(.*?)</li>', markup)


def _record(slug: str) -> dict:
    return {
        "slug": slug,
        "name": slug.upper(),
        "source": "llm_stats",
        "score_summary": score_summary([{"value": 90}] * 3),
    }


def test_the_score_ranking_links_each_row_to_its_page():
    markup = _score_ranking_seed({}, [_record("math-500")])[SCORE_LIST]
    (row,) = _rows(markup)
    # The button still opens the score view; the page link sits beside it,
    # never inside it, where a link would be invalid markup.
    assert row.count("<a ") == 1
    assert row.index("</button>") < row.index('href="/benchmarks/math-500/"')
    assert '<a class="score-ranking-page" href="/benchmarks/math-500/">' in row


def test_a_row_without_a_page_slug_gets_no_link():
    markup = _score_ranking_seed({}, [_record("../etc")])[SCORE_LIST]
    (row,) = _rows(markup)
    assert "<a " not in row and "<button" in row


def test_the_renderer_draws_the_link_the_seed_ships():
    script = Path("site/assets/app.js").read_text(encoding="utf-8")
    ranking = script.split("function renderScoreRanking(rows)", 1)[1].split("\nfunction ", 1)[0]
    assert 'className: "score-ranking-page"' in ranking
    assert "href: `/benchmarks/${row.id}/`" in ranking
    # The button keeps opening the score view.
    assert "openSaturation(row.id)" in ranking
