"""Search orders matched records by disclosed impact (issue #1545)."""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest
from test_query_surfaces import _catalog

from benchmark_radar.query import QueryError, QueryService, search_order_key
from benchmark_radar.query_cli import run_query_cli
from benchmark_radar.query_http import create_query_server
from benchmark_radar.search_impact import (
    UNKNOWN_IMPACT,
    impact_counts,
    impact_scores,
    search_order_fields,
)


def _record(key: str, source: str = "llm_stats", **signals) -> dict:
    return {
        "key": key,
        "source": source,
        "attention_signals": {
            "github_stars": signals.get("stars"),
            "hf_paper_upvotes": signals.get("upvotes"),
            "collected_by": signals.get("collected_by"),
        },
        "evidence_summary": {
            "model_count": signals.get("models"),
            "report_count": signals.get("reports"),
        },
    }


def test_a_missing_signal_is_unknown_not_zero():
    scores = impact_scores([_record("none"), _record("low", stars=0), _record("high", stars=1000)])
    assert scores["none"] == {"score": UNKNOWN_IMPACT, "signals": {}}
    assert scores["low"]["score"] < UNKNOWN_IMPACT < scores["high"]["score"]
    # Mid-rank percentiles, shrunk toward the middle by one pseudo-signal.
    assert scores["low"]["signals"]["github_stars"] == {"value": 0.0, "percentile": 0.25}
    assert scores["low"]["score"] == (0.25 + 0.5) / 2


def test_lab_reports_count_only_for_model_report_records():
    # Every other source has only the page it was imported from.
    scores = impact_scores(
        [_record("lab", source="model_reports", reports=12), _record("page", reports=1)]
    )
    assert "lab_reports" in scores["lab"]["signals"]
    assert scores["page"]["signals"] == {}


def _key(
    name_tier: int,
    retrieval: float,
    impact: float,
    direction: str | None = None,
    name: str = "Other",
):
    record = {"name": name, "impact": impact, "primary_direction": direction}
    relevance = (0, -retrieval, -1.0, name_tier, 0, 4, "x", "x")
    return search_order_key("impact", relevance, record, ("finance",))[0]


def test_impact_lifts_records_without_overriding_name_or_topic():
    exact_obscure = _key(0, 9.0, 0.3, name="Finance")
    named_famous = _key(1, 9.0, 0.9)
    topic_by_direction = _key(3, 8.0, 0.4, "finance-legal")
    famous_off_topic = _key(3, 12.0, 0.95, "factuality")
    assert sorted([famous_off_topic, topic_by_direction, named_famous, exact_obscure]) == [
        exact_obscure,
        named_famous,
        topic_by_direction,
        famous_off_topic,
    ]
    # Within a group, impact moves the retrieval score by at most 25% either
    # way, so a match more than 5/3 as strong always wins.
    assert _key(3, 10.0, 0.9) < _key(3, 10.0, 0.5) < _key(3, 10.0, 0.1)
    assert _key(3, 16.8, 0.0) < _key(3, 10.0, 1.0)


def test_search_defaults_to_impact_and_keeps_relevance_and_recent(tmp_path: Path):
    service = QueryService(_catalog(tmp_path))
    default = service.search("agent")
    assert default["matching_policy"]["order"] == "impact"
    assert all("impact" in result["match"] for result in default["results"])
    relevance = service.search("agent", sort="relevance")
    assert relevance["matching_policy"]["order"] == "relevance"
    assert all("impact" not in result["match"] for result in relevance["results"])
    assert {r["key"] for r in default["results"]} == {r["key"] for r in relevance["results"]}
    recent = service.search("agent", sort="recent")
    dates = [r.get("released") or "" for r in recent["results"] if r.get("released")]
    assert dates == sorted(dates, reverse=True)
    with pytest.raises(QueryError) as error:
        service.search("agent", sort="stars")
    assert error.value.code == "invalid_sort"


def test_cli_and_http_take_the_sort(tmp_path: Path, capsys):
    paths = _catalog(tmp_path)
    data = ["--index", str(paths.index), "--shards", str(paths.shards)]
    data += ["--snapshots", str(paths.snapshots)]
    assert run_query_cli(["search", "agent", "--sort", "relevance", "--json", *data]) == 0
    assert json.loads(capsys.readouterr().out)["matching_policy"]["order"] == "relevance"

    server = create_query_server(QueryService(paths), host="127.0.0.1", port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}/api/v1/search?q=agent"
    try:
        with urllib.request.urlopen(f"{base}&sort=recent", timeout=5) as response:
            assert json.load(response)["matching_policy"]["order"] == "recent"
        with pytest.raises(urllib.error.HTTPError) as error:
            urllib.request.urlopen(f"{base}&sort=stars", timeout=5)
        assert error.value.code == 400
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_order_fields_ride_on_records_without_signals():
    assert search_order_fields({"key": "x"}, None) == {
        "impact": UNKNOWN_IMPACT,
        "impact_signals": {},
        "primary_direction": None,
    }


def test_a_benchmarks_own_leaderboard_is_not_a_lab_report():
    # Codex review of #1632: GoBench's two documents are its own result pages,
    # which the model-card registry keeps as non-adoption sources.
    from benchmark_radar.catalog_evidence import attach_evidence

    def document(kind: str, n: int) -> dict:
        return {
            "id": f"d{kind}{n}",
            "source_url": f"https://x.test/{kind}/{n}",
            "document_type": kind,
        }

    record = {
        "key": "model-reports:gobench",
        "source": "model_reports",
        "documents": [document("benchmark_leaderboard", 1), document("benchmark_leaderboard", 2)],
    }
    adopted = {**record, "key": "model-reports:adopted", "documents": [document("system_card", 1)]}
    rows = attach_evidence([record, adopted], [], [])
    assert [row["evidence_summary"]["report_count"] for row in rows] == [0, 1]
    assert impact_scores(rows)["model-reports:gobench"]["signals"]["lab_reports"]["value"] == 0.0


def test_impact_counts_keep_measured_zeros_and_leave_out_unknown_signals():
    from benchmark_radar.catalog import BENCHMARK_SEARCH_FIELDS, benchmark_search_payload

    assert "impact_counts" in BENCHMARK_SEARCH_FIELDS
    records = [
        _record("empty", collected_by="2026-10-11"),
        _record("zeros", source="model_reports", stars=0, reports=0),
        _record(
            "finqa",
            source="model_reports",
            stars=402,
            upvotes=12,
            models=3,
            reports=5,
            collected_by="2026-10-11",
        ),
        _record("scored", models=3, collected_by="2026-10-11"),
    ]
    assert impact_counts(records[0]) == {}
    # The date belongs to the GitHub and Hugging Face counts only.
    assert impact_counts(records[3]) == {"scored_models": 3}
    assert impact_counts(records[1]) == {"github_stars": 0, "lab_reports": 0}
    assert impact_counts(records[2]) == {
        "github_stars": 402,
        "hf_paper_upvotes": 12,
        "scored_models": 3,
        "lab_reports": 5,
        "collected_by": "2026-10-11",
    }
    payload = benchmark_search_payload(records)
    idx = payload["fields"].index("impact_counts")
    assert payload["records"][0][idx] is None
    assert payload["records"][1][idx] == {"github_stars": 0, "lab_reports": 0}
    assert payload["records"][2][idx] == {
        "github_stars": 402,
        "hf_paper_upvotes": 12,
        "scored_models": 3,
        "lab_reports": 5,
        "collected_by": "2026-10-11",
    }


def test_internal_benchmarks_demote_behind_public_ones_without_hiding_exact_matches():
    # Issue #1545 part 5: vendor-internal evaluations stay searchable and still
    # win on an exact name lookup, but rank behind public on-topic benchmarks.
    public_finqa = _key(3, 8.0, 0.7, direction="finance-legal", name="FinQA")
    internal_finance = _key(
        1, 14.0, 0.9, direction="finance-legal", name="Real-World Finance (internal)"
    )
    off_topic_public = _key(3, 12.0, 0.95, direction="factuality", name="Other Bench")
    assert sorted([off_topic_public, internal_finance, public_finqa]) == [
        public_finqa,
        internal_finance,
        off_topic_public,
    ]
    # Exact match for an internal benchmark still ranks first.
    exact_internal = search_order_key(
        "impact",
        (0, -10.0, -1.0, 0, 0, 29, "real-world finance (internal)", "x"),
        {
            "name": "Real-World Finance (internal)",
            "impact": 0.5,
            "primary_direction": "finance-legal",
        },
        ("real", "world", "finance", "internal"),
    )[0]
    other_public = search_order_key(
        "impact",
        (0, -15.0, -1.0, 2, 0, 10, "finance", "y"),
        {"name": "Finance", "impact": 0.9, "primary_direction": "finance-legal"},
        ("real", "world", "finance", "internal"),
    )[0]
    assert exact_internal < other_public
