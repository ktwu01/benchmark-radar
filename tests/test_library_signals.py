"""benchmark-radar.com attention signals reach records by exact identity only."""

from __future__ import annotations

from benchmark_radar.app_seeds import _library_seed
from benchmark_radar.library_signals import assign_library_signals, stars_gained


def document(records):
    return {"schema_version": 1, "source": {"observed_on": "2026-10-14"}, "records": records}


def entry(stars, *, artifacts=(), llm_stats=(), history=()):
    return {
        "artifacts": list(artifacts),
        "llm_stats_ids": list(llm_stats),
        "github_stars": stars,
        "hf_paper_upvotes": None,
        "hf_dataset_downloads": None,
        "as_of": "2026-10-14",
        "github_stars_history": [list(point) for point in history],
    }


def test_thirty_day_gain_reads_the_sparse_history_and_refuses_to_guess():
    history = [["2026-08-19", 10], ["2026-09-10", 20], ["2026-10-01", 35]]
    # Value on 2026-09-14 is 20 (last change at or before it); on 2026-10-14, 35.
    assert stars_gained(history, "2026-10-14") == 15
    # History starting inside the window cannot say what the start value was.
    assert stars_gained([["2026-10-01", 35]], "2026-10-14") is None
    assert stars_gained([], "2026-10-14") is None


def test_signals_join_by_identity_and_skip_disagreeing_candidates():
    records = [
        {
            "key": "claire-radar:1",
            "source": "claire_radar",
            "source_metadata": {"claire_radar": {"id": "bm_a"}},
        },
        {"key": "opencompass:7", "source": "opencompass_hub", "artifacts": [{"id": "arxiv:1"}]},
        {"key": "opencompass:8", "source": "opencompass_hub", "artifacts": [{"id": "arxiv:2"}]},
    ]
    signals = assign_library_signals(
        records,
        document(
            {
                "bm_a": entry(5, history=[["2026-08-19", 1], ["2026-10-01", 5]]),
                # Two .com rows share arxiv:1 but track different repositories.
                "bm_b": entry(100, artifacts=["arxiv:1"]),
                "bm_c": entry(200, artifacts=["arxiv:1"]),
                "bm_d": entry(7, artifacts=["arxiv:2"]),
            }
        ),
    )
    assert signals["claire-radar:1"]["github_stars"] == 5
    assert signals["claire-radar:1"]["github_stars_30d"] == 4
    assert signals["claire-radar:1"]["join"] == "claire_record_id"
    # The observed repository travels with the stars, so totals can count it once.
    assert signals["opencompass:8"]["repository"] is None
    assert "opencompass:7" not in signals
    assert signals["opencompass:8"]["join"] == "artifact:arxiv:2"


def test_counts_and_the_star_gain_each_keep_the_date_that_fits_them():
    # The record is from 10-11 while its stars were read again on the export day,
    # 10-14: the gain ends on the first, and only the second holds for each count.
    row = {**entry(9, history=[["2026-09-11", 4], ["2026-10-13", 9]]), "as_of": "2026-10-11"}
    record = {
        "key": "claire-radar:1",
        "source": "claire_radar",
        "source_metadata": {"claire_radar": {"id": "bm_a"}},
    }
    signals = assign_library_signals([record], document({"bm_a": row}))["claire-radar:1"]
    assert signals["collected_by"] == "2026-10-14"
    assert (signals["as_of"], signals["github_stars_30d"]) == ("2026-10-11", 0)


def test_seed_rows_carry_artifact_and_star_facts():
    taxonomy = {
        "groups": [{"id": "g", "name": "G"}],
        "categories": [{"id": "m", "group": "g", "name": "M"}],
    }
    record = {
        "slug": "a",
        "key": "k:a",
        "name": "A",
        "source": "claire_radar",
        "description": "",
        "released": "2026-10-01",
        "has_paper": True,
        "has_repo": True,
        "attention_signals": {"github_stars": 1275, "github_stars_30d": 676},
    }
    rows = _library_seed([record], taxonomy)['<div id="library-list" class="library-list"></div>']
    assert "Paper · Code · ★ 1,275 GitHub · +676 in 30 days" in rows


def test_repository_is_carried_and_negative_growth_has_no_plus():
    records = [
        {
            "key": "claire-radar:1",
            "source": "claire_radar",
            "source_metadata": {"claire_radar": {"id": "bm_a"}},
        }
    ]
    signals = assign_library_signals(
        records, document({"bm_a": entry(5, artifacts=["arxiv:9", "gh:Org/Repo"])})
    )
    assert signals["claire-radar:1"]["repository"] == "gh:org/repo"
    taxonomy = {
        "groups": [{"id": "g", "name": "G"}],
        "categories": [{"id": "m", "group": "g", "name": "M"}],
    }
    record = {
        "slug": "a",
        "key": "k:a",
        "name": "A",
        "source": "claire_radar",
        "description": "",
        "released": "2026-10-01",
        "has_repo": True,
        "attention_signals": {"github_stars": 40, "github_stars_30d": -5},
    }
    rows = _library_seed([record], taxonomy)['<div id="library-list" class="library-list"></div>']
    assert "★ 40 GitHub · -5 in 30 days" in rows
    assert "+-5" not in rows


def hub_record(key, downloads, crawled_at="2026-12-26T20:31:05Z", **extra):
    return {
        "key": key,
        "source": "huggingface_bench",
        "source_metadata": {
            "huggingface_bench": {"downloads": downloads, "crawled_at": crawled_at}
        },
        **extra,
    }


def test_a_record_the_export_misses_keeps_its_own_hub_downloads():
    # #1806: the Hub reports downloads over the last 30 days, the export's window.
    own = assign_library_signals([hub_record("huggingface-bench:a/WebBench", 10595)], None)
    assert own["huggingface-bench:a/WebBench"] == {
        "github_stars": None,
        "hf_paper_upvotes": None,
        "hf_dataset_downloads": 10595,
        "github_stars_30d": None,
        "as_of": "2026-12-26",
        "collected_by": "2026-12-26",
        "join": "source_metadata",
        "source_record": "huggingface-bench:a/WebBench",
        "repository": None,
    }
    # A record without a dated count gets nothing rather than a guess.
    assert assign_library_signals([hub_record("huggingface-bench:a/b", None)], None) == {}
    assert assign_library_signals([hub_record("k", 5, crawled_at="")], None) == {}
    # bool is an int in Python; a true or false is not a download count.
    assert assign_library_signals([hub_record("k", True)], None) == {}


def test_a_hub_screen_record_keeps_its_own_hub_downloads():
    # #1849: the tagged datasets of the Hub screen carry the same Hub facts.
    record = {
        "key": "huggingface-hub-stats:openai/gsm8k",
        "source": "huggingface_hub_stats",
        "source_metadata": {
            "huggingface_hub_stats": {"downloads": 1987096, "crawled_at": "2026-12-28T23:43:43Z"}
        },
    }
    signals = assign_library_signals([record], None)["huggingface-hub-stats:openai/gsm8k"]
    assert signals["hf_dataset_downloads"] == 1987096
    assert signals["as_of"] == "2026-12-28"
    assert signals["join"] == "source_metadata"


def test_an_export_signal_wins_over_the_records_own_observation():
    record = hub_record(
        "claire-radar:1",
        7,
        source="claire_radar",
        source_metadata={
            "claire_radar": {"id": "bm_a"},
            "huggingface_bench": {"downloads": 7, "crawled_at": "2026-12-26T00:00:00Z"},
        },
    )
    signals = assign_library_signals([record], document({"bm_a": entry(12, artifacts=["gh:o/a"])}))
    assert signals["claire-radar:1"]["github_stars"] == 12
    assert signals["claire-radar:1"]["join"] != "source_metadata"
