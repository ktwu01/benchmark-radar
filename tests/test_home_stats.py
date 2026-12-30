"""The homepage tiles' numbers (issue #438)."""

from __future__ import annotations

import json
import re
from pathlib import Path

from benchmark_radar.snapshots import catalog_record_count, dashboard_bootstrap, home_stats

DASHBOARD = Path("site/index.html")


def _dashboard() -> dict:
    return {
        "snapshot_count": 145,
        "days": [{"date": "2026-12-29"}, {"date": "2026-12-30"}],
        "corpus": {"observation_count": 74784, "observations": [{}] * 3, "aggregates": {}},
        "model_card_leaderboard": {"model_card_count": 121, "organization_count": 18},
        "benchmark_score_progression": {"observation_count": 2893, "benchmark_count": 152},
    }


def test_the_bootstrap_carries_the_whole_corpus_counts():
    # The bootstrap drops every observation but the latest day's, so the
    # record count has to be taken before that, from the full corpus.
    boot = dashboard_bootstrap(_dashboard(), catalog_count=6050)
    assert "observations" not in boot["corpus"]
    assert boot["home_stats"] == {
        "catalog_benchmarks": 6050,
        "records": 74784,
        "days": 145,
        "model_cards": 121,
        "labs": 18,
        "scores": 2893,
        "scored_benchmarks": 152,
    }


def test_a_count_the_build_lacks_is_left_out_not_guessed():
    dashboard = _dashboard()
    del dashboard["benchmark_score_progression"]
    stats = home_stats(dashboard)
    assert "catalog_benchmarks" not in stats
    assert "scores" not in stats and "scored_benchmarks" not in stats
    assert stats["records"] == 74784


def test_the_catalog_count_is_the_index_count(tmp_path: Path):
    index = tmp_path / "benchmark-index.json"
    assert catalog_record_count(index) is None
    index.write_text(json.dumps({"count": 2, "benchmarks": [{}, {}]}), encoding="utf-8")
    assert catalog_record_count(index) == 2


def test_every_stat_the_build_ships_has_a_tile_that_links_to_its_view():
    page = DASHBOARD.read_text(encoding="utf-8")
    tiles = dict(re.findall(r'<a class="home-stat" href="([^"]+)" data-home-stat="([^"]+)"', page))
    shipped = set(home_stats(_dashboard(), 6050))
    details = set(re.findall(r'data-home-detail="([^"]+)"', page))
    assert set(tiles.values()) | details == shipped
    assert all(href.startswith("/") and href.endswith("/") for href in tiles)
