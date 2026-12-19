"""The leaderboard's ranked benchmarks link to their own pages (#1109).

/leaderboard/ seeds its rankings for readers and crawlers without scripts, but
the names were plain text, so the page linked to none of the benchmark pages
it ranks. Each seeded row now carries the link, and the renderer that replaces
the seed draws the same one.
"""

from __future__ import annotations

import re
from pathlib import Path

from benchmark_radar.app_seeds import _leaderboard_seed, _score_ranking_seed
from benchmark_radar.score_summary import score_summary

TOP_LIST = '<ol class="leaderboard-top-list" id="leaderboard-top-list"></ol>'
SCORE_LIST = '<ol class="leaderboard-top-list" id="score-ranking-list"></ol>'


def _rows(markup: str) -> list[str]:
    return re.findall(r'<li class="leaderboard-top-row">(.*?)</li>', markup)


def _board(*entries: dict) -> dict:
    return {"model_card_leaderboard": {"entries": list(entries)}}


def test_each_ranked_benchmark_links_to_its_page():
    seeds = _leaderboard_seed(
        _board(
            {"rank": 1, "benchmark_id": "gpqa-diamond", "name": "GPQA Diamond", "card_count": 9},
            {
                "rank": 2,
                "benchmark_id": "swe-bench-pro-2",
                "name": "SWE-Bench Pro",
                "card_count": 2,
            },
        ),
        [],
    )
    rows = _rows(seeds[TOP_LIST])
    assert len(rows) == 2
    assert (
        '<a class="leaderboard-top-link" href="/benchmarks/gpqa-diamond/">GPQA Diamond</a>'
        in (rows[0])
    )
    assert 'href="/benchmarks/swe-bench-pro-2/"' in rows[1]


def test_a_row_without_a_page_keeps_its_plain_name():
    seeds = _leaderboard_seed(
        _board(
            {"rank": 1, "name": "No id", "card_count": 3},
            {"rank": 2, "benchmark_id": "../etc", "name": "Unsafe", "card_count": 2},
        ),
        [],
    )
    markup = seeds[TOP_LIST]
    assert "<a " not in markup
    assert '<span class="leaderboard-top-name">No id</span>' in markup
    assert '<span class="leaderboard-top-name">Unsafe</span>' in markup


def test_a_linked_name_is_escaped():
    seeds = _leaderboard_seed(
        _board({"rank": 1, "benchmark_id": "a-b", "name": "A & <B>", "card_count": 1}), []
    )
    assert 'href="/benchmarks/a-b/">A &amp; &lt;B&gt;</a>' in seeds[TOP_LIST]


def test_the_score_ranking_links_each_row_to_its_page():
    index = [
        {
            "slug": "math-500",
            "name": "MATH-500",
            "source": "llm_stats",
            "score_summary": score_summary([{"value": 90}] * 3),
        }
    ]
    markup = _score_ranking_seed(_board(), index)[SCORE_LIST]
    (row,) = _rows(markup)
    # The button still opens the score view; the page link sits beside it,
    # never inside it, where a link would be invalid markup.
    assert row.index("</button>") < row.index('href="/benchmarks/math-500/"')
    assert '<a class="score-ranking-page" href="/benchmarks/math-500/">' in row


def test_the_renderers_draw_the_links_the_seeds_ship():
    script = Path("site/assets/app.js").read_text(encoding="utf-8")
    top = script.split("function renderLeaderboardTop(board)", 1)[1].split("\nfunction ", 1)[0]
    assert 'className: "leaderboard-top-link"' in top
    assert "href: `/benchmarks/${entry.benchmark_id}/`" in top
    ranking = script.split("function renderScoreRanking(rows)", 1)[1].split("\nfunction ", 1)[0]
    assert 'className: "score-ranking-page"' in ranking
    assert "href: `/benchmarks/${row.id}/`" in ranking
