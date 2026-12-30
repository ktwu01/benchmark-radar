"""The homepage tiles' numbers (issue #438)."""

from __future__ import annotations

import json
import re
from pathlib import Path

from benchmark_radar.snapshots import (
    catalog_counts,
    dashboard_bootstrap,
    dashboard_trends,
    home_stats,
)

DASHBOARD = Path("site/index.html")


CATALOG = {"records": 6050, "scores": 16531, "scored_records": 978}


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
    boot = dashboard_bootstrap(_dashboard(), catalog=CATALOG)
    assert "observations" not in boot["corpus"]
    assert boot["home_stats"] == {
        "catalog_benchmarks": 6050,
        "records": 74784,
        "days": 145,
        "model_cards": 121,
        "labs": 18,
        "scores": 16531,
        "scored_benchmarks": 978,
    }


def test_the_score_totals_are_the_catalogs_not_the_model_card_progression():
    # The progression holds only model-card scores; the catalog also holds
    # every registry and leaderboard score, each with its cited document.
    stats = home_stats(_dashboard(), CATALOG)
    assert (stats["scores"], stats["scored_benchmarks"]) == (16531, 978)


def test_the_trends_payload_carries_the_same_numbers():
    # Trends' Refresh replaces the page's data with radar-trends.json, so a
    # bootstrap-only copy would leave Today on the previous build's totals.
    boot = dashboard_bootstrap(_dashboard(), catalog=CATALOG)
    trends = dashboard_trends(_dashboard(), catalog=CATALOG)
    assert trends["home_stats"] == boot["home_stats"]


def test_a_count_the_build_lacks_is_left_out_not_guessed():
    # Without the catalog the score tile has no number: the progression's
    # smaller total is not shown in its place.
    stats = home_stats(_dashboard())
    assert "catalog_benchmarks" not in stats
    assert "scores" not in stats and "scored_benchmarks" not in stats
    assert stats["records"] == 74784


def test_the_catalog_counts_come_from_the_index(tmp_path: Path):
    index = tmp_path / "benchmark-index.json"
    assert catalog_counts(index) is None
    records = [{"score_count": 5}, {"score_count": 0}, {}, {"score_count": 2}]
    index.write_text(json.dumps({"count": 4, "benchmarks": records}), encoding="utf-8")
    assert catalog_counts(index) == {"records": 4, "scores": 7, "scored_records": 2}


def test_every_stat_the_build_ships_has_a_tile_that_links_to_its_view():
    page = DASHBOARD.read_text(encoding="utf-8")
    tiles = dict(re.findall(r'<a class="home-stat" href="([^"]+)" data-home-stat="([^"]+)"', page))
    shipped = set(home_stats(_dashboard(), CATALOG))
    details = set(re.findall(r'data-home-detail="([^"]+)"', page))
    assert set(tiles.values()) | details == shipped
    assert all(href.startswith("/") and href.endswith("/") for href in tiles)
