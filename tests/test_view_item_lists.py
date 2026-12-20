"""/leaderboard/ and /library/ name their ranked benchmarks in JSON-LD (#1109).

Each view's ItemList lists the benchmarks its server HTML links to, in the
same order, with each one's page. The tests compare the structured data with
the seeded links, so the two cannot drift apart.
"""

from __future__ import annotations

import json
import re

from benchmark_radar.app_pages import _page_jsonld
from benchmark_radar.app_seeds import _leaderboard_seed, _library_seed, view_item_lists
from benchmark_radar.feed import SITE_URL

TOP_LIST = '<ol class="leaderboard-top-list" id="leaderboard-top-list"></ol>'
TAXONOMY = {
    "groups": [{"id": "core", "name": "Core"}],
    "categories": [{"id": "reasoning", "name": "Reasoning", "group": "core"}],
}


def _links(markup: str) -> list[str]:
    return re.findall(r'href="(/benchmarks/[^"]+/)"', markup)


def _board(*entries: dict) -> dict:
    return {"model_card_leaderboard": {"entries": list(entries)}}


def test_the_leaderboard_list_names_the_rows_the_page_links():
    board = _board(
        *(
            {
                "rank": rank,
                "benchmark_id": f"bench-{rank}",
                "name": f"Bench {rank}",
                "card_count": 9 - rank,
            }
            for rank in range(1, 8)
        ),
        {"rank": 8, "name": "No page", "card_count": 1},
    )
    name, items = view_item_lists(board, [])["leaderboard"]
    seeded = _links(_leaderboard_seed(board, [])[TOP_LIST])
    assert [path for _, path in items] == seeded
    assert items[0] == ("Bench 1", "/benchmarks/bench-1/")
    assert name


def test_the_library_list_names_the_rows_the_page_links():
    index = [
        {
            "key": f"s:{n}",
            "slug": f"b-{n}",
            "name": f"B {n}",
            "source": "s",
            "released": f"2026-0{n}-01",
        }
        for n in range(1, 6)
    ] + [{"key": "s:undated", "slug": "undated", "name": "Undated", "source": "s"}]
    name, items = view_item_lists({}, index)["library"]
    seeded = _links("".join(_library_seed(index, TAXONOMY).values()))
    assert [path for _, path in items] == seeded
    # Newest first, as the page lists them.
    assert items[0] == ("B 5", "/benchmarks/b-5/")
    assert name


def test_a_view_with_nothing_ranked_gets_no_list():
    assert view_item_lists({}, []) == {}
    assert "leaderboard" not in view_item_lists(
        _board({"rank": 1, "name": "X", "card_count": 2}), []
    )


def _blocks(markup: str) -> list[dict]:
    return [
        json.loads(block)
        for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>', markup)
    ]


SEO = {"canonical": "/leaderboard/", "title": "Leaderboard", "description": "Ranked benchmarks"}


def test_the_item_list_points_each_position_at_its_page():
    items = [("GPQA Diamond", "/benchmarks/gpqa-diamond/"), ("MMLU", "/benchmarks/mmlu/")]
    blocks = _blocks(_page_jsonld("Leaderboard", SEO, ("Most documented benchmarks", items)))
    (item_list,) = [block for block in blocks if block["@type"] == "ItemList"]
    assert item_list["@id"] == f"{SITE_URL}/leaderboard/#items"
    assert item_list["numberOfItems"] == 2
    assert [
        (element["position"], element["name"], element["url"])
        for element in item_list["itemListElement"]
    ] == [
        (1, "GPQA Diamond", f"{SITE_URL}/benchmarks/gpqa-diamond/"),
        (2, "MMLU", f"{SITE_URL}/benchmarks/mmlu/"),
    ]
    # The page's own description is unchanged.
    assert {block["@type"] for block in blocks} == {"WebPage", "BreadcrumbList", "ItemList"}


def test_a_view_without_a_list_carries_no_item_list():
    assert {block["@type"] for block in _blocks(_page_jsonld("Trends", SEO))} == {
        "WebPage",
        "BreadcrumbList",
    }
