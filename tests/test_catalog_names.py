"""Readable catalog display names (#1476)."""

from __future__ import annotations

import pytest

from benchmark_radar.catalog import normalize_snapshot
from benchmark_radar.catalog_names import display_name


@pytest.mark.parametrize(
    ("name", "readable"),
    [
        (r"M$^3$R-Bench", "M³R-Bench"),
        (r"Net-Ev$^2$-6.5M", "Net-Ev²-6.5M"),
        (r"$\tau^\tau$-Bench: An Environment", "τ^τ-Bench: An Environment"),
        (r"$\alpha_{1}$-QA", "α₁-QA"),
    ],
)
def test_latex_in_a_name_is_written_out(name, readable):
    assert display_name(name) == readable


def test_a_slug_takes_the_spelling_its_description_writes():
    description = "AMO-Bench-P is a 39-problem subset of AMO-Bench."
    assert display_name("amo-bench-p", description) == "AMO-Bench-P"


@pytest.mark.parametrize(
    ("name", "description"),
    [
        # No source spells it any other way: no name is invented.
        ("agent-hijack-bench", "Measures how often a local LLM agent obeys a hidden instruction."),
        # A different word is not the slug's spelling.
        ("tiny_qa_benchmark_pp", "TinyQA is a benchmark suite."),
        # A capital that only starts a sentence is grammar, not the name.
        ("euskal-agent-bench", "Euskal-agent-bench is a project. It runs in Basque."),
        # A proper name is left as it is.
        ("GPQA", "gpqa"),
    ],
)
def test_a_name_no_source_spells_otherwise_is_kept(name, description):
    assert display_name(name, description) == name


def test_the_source_string_stays_an_alias_search_can_find():
    snapshot = {
        "id": "llm_stats_2026-08-17",
        "crawled_at": "2026-08-17T00:00:00+00:00",
        "score_series_policy": "observed_only",
        "catalog_adapter": "identity",
        "adapter_options": {},
        "benchmark_rows": [
            {
                "benchmark_id": "m3r",
                "name": "M$^3$R-Bench",
                "aliases": '["M$^3$R-Bench: A Unified Benchmark"]',
            }
        ],
        "score_rows": [],
    }
    [record] = normalize_snapshot(snapshot)["source_records"]
    assert record["name"] == "M³R-Bench"
    assert record["aliases"] == ["M$^3$R-Bench", "M$^3$R-Bench: A Unified Benchmark"]
