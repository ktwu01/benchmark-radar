"""Missed benchmarks are repaired through reviewed lanes and found in Radar search (#533).

The oracle in tests/fixtures/missed_benchmark_regressions.yml lists each
reported benchmark. These tests check that every included case has a row in
its reviewed repair lane, then run those committed rows through the real
config's collection, scoring and snapshot writer and search the result with
QueryService on the Radar scope, the surface that owns discovery evidence.

Only the network answers are stand-ins: the arXiv feed returns nothing new and
GitHub's answer for the requested repository is stubbed, so the test proves
the repair path rather than today's upstream state.
"""

from __future__ import annotations

import json
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml

from benchmark_radar import pipeline
from benchmark_radar.cli import load_config
from benchmark_radar.pipeline import run_pipeline
from benchmark_radar.query import QueryPaths, QueryService
from benchmark_radar.requested_repositories import load_requested_github_repositories
from benchmark_radar.search_index import search_haystack
from benchmark_radar.snapshots import (
    dashboard_data,
    dashboard_search_index,
    load_snapshots,
    write_snapshot,
)

ROOT = Path(__file__).resolve().parents[1]
ORACLE = ROOT / "tests" / "fixtures" / "missed_benchmark_regressions.yml"
# Collection runs months after every case was first published.
NOW = datetime(2027, 1, 2, 6, tzinfo=UTC)

CASES = yaml.safe_load(ORACLE.read_text(encoding="utf-8"))["cases"]
INCLUDED = [case for case in CASES if case["decision"] == "included"]


def _ids(cases):
    return [case["name"] for case in cases]


def _rsi_exam_repository(url: str, **_kwargs) -> dict:
    # Created 2026-08-26 under aiming-lab; the description opens with the
    # repository's own tagline. pushed_at is later, as it is for any
    # maintained repository, so creation and update dates differ.
    assert url == "https://api.github.com/repos/aiming-lab/RSI-Exam"
    return {
        "full_name": "aiming-lab/RSI-Exam",
        "html_url": "https://github.com/aiming-lab/RSI-Exam",
        "created_at": "2026-08-26T00:00:00Z",
        "pushed_at": "2026-12-08T00:00:00Z",
        "description": (
            "RSI-Exam: Measuring Recursive Self-Improvement on Long-Horizon, "
            "Executable Research Tasks"
        ),
        "stargazers_count": 0,
        "forks_count": 0,
        "fork": False,
        "archived": False,
        "disabled": False,
    }


def _empty_catalog(root: Path) -> QueryPaths:
    index = root / "site" / "data" / "benchmark-index.json"
    shards = index.parent / "benchmarks"
    shards.mkdir(parents=True)
    index.write_text(
        json.dumps({"schema_version": 1, "count": 0, "benchmarks": []}), encoding="utf-8"
    )
    return QueryPaths(index=index, shards=shards, snapshots=root / "data" / "snapshots")


@pytest.fixture(scope="module")
def repaired(tmp_path_factory):
    """One collection pass over the committed repair rows, written as a snapshot."""
    root = tmp_path_factory.mktemp("repair")
    config = load_config(ROOT / "config.yml")
    sources = config["sources"]
    config["sources"] = {
        "arxiv": {**deepcopy(sources["arxiv"]), "allow_empty": True},
        "github_requested_repositories": deepcopy(sources["github_requested_repositories"]),
    }
    # Discussion signals are a separate producer with its own network calls.
    config["attention"] = {}
    requested = config["sources"]["github_requested_repositories"]
    if not Path(requested["registry_path"]).is_absolute():
        requested["registry_path"] = str(ROOT / requested["registry_path"])

    with pytest.MonkeyPatch.context() as patch:
        patch.setitem(pipeline.SOURCE_FETCHERS, "arxiv", lambda _config, _since, _limit: [])
        patch.setattr("benchmark_radar.sources.get_json", _rsi_exam_repository)
        # Only the case under test is pending; every other committed request
        # was answered by an earlier daily run.
        answered = {
            row["full_name"]: {"resolved_at": "2026-12-31T05:00:00+00:00"}
            for row in load_requested_github_repositories(
                Path(config["sources"]["github_requested_repositories"]["registry_path"])
            )
            if row["full_name"] != "aiming-lab/RSI-Exam"
        }
        run = run_pipeline(
            config,
            NOW,
            previous_snapshot={"discovery_state": {"github_requested_repositories": answered}},
        )
    write_snapshot(run, root / "data" / "snapshots")
    return run, QueryService(_empty_catalog(root)), root / "data" / "snapshots"


def test_every_case_has_a_reviewed_decision():
    for case in CASES:
        assert case["trust_layer"] == "radar", case["name"]
        assert case["issue"].startswith("https://github.com/ktwu01/benchmark-radar/issues/")
        assert case["decision"] in {"included", "excluded"}, case["name"]
        if case["decision"] == "excluded":
            assert str(case.get("reason") or "").strip(), f"{case['name']} needs a reason"


@pytest.mark.parametrize("case", INCLUDED, ids=_ids(INCLUDED))
def test_every_included_case_has_a_row_in_its_lane(case):
    if case["lane"] == "arxiv_backfill":
        rows = yaml.safe_load((ROOT / "data" / "arxiv_backfill.yml").read_text(encoding="utf-8"))
        ids = {str(row["id"]) for row in rows["records"]}
    else:
        assert case["lane"] == "requested_github_repository"
        rows = load_requested_github_repositories(ROOT / "data/requested_github_repositories.yml")
        ids = {row["full_name"] for row in rows}
    assert case["source_id"] in ids


@pytest.mark.parametrize("case", INCLUDED, ids=_ids(INCLUDED))
def test_the_repair_keeps_the_real_date_and_is_not_a_release(repaired, case):
    run, _, _ = repaired
    [item] = [
        item
        for item in run.items
        if item.source == case["source"] and item.source_id == case["source_id"]
    ]
    # Found today, published long before the collection window.
    assert item.discovered_at == NOW
    assert item.published_at < NOW.replace(year=2026, month=12, day=1)
    # Not a release, so Latest releases and the released-only counts leave it out.
    assert item.event_kind != "released"


@pytest.mark.parametrize("case", INCLUDED, ids=_ids(INCLUDED))
@pytest.mark.parametrize("query_field", ["name", "source_id"])
def test_the_repaired_record_is_found_in_radar_search(repaired, case, query_field):
    _, service, _ = repaired
    result = service.search(case[query_field], scope="radar", limit=10)
    matches = [
        row
        for row in result["results"]
        if row["source"] == case["source"] and row["source_id"] == case["source_id"]
    ]
    # One canonical record, whichever way the reader asks for it.
    assert len(matches) == 1, (case["name"], query_field)


@pytest.mark.parametrize("case", INCLUDED, ids=_ids(INCLUDED))
def test_the_all_scope_keeps_the_radar_label(repaired, case):
    _, service, _ = repaired
    result = service.search(case["name"], scope="all", limit=10)
    [row] = [row for row in result["results"] if row.get("source_id") == case["source_id"]]
    assert row["kind"] == "radar"
    assert row["key"].startswith("radar:")


@pytest.mark.parametrize("case", INCLUDED, ids=_ids(INCLUDED))
def test_the_dashboard_search_text_holds_the_name_and_the_id(repaired, case):
    # The All dates search indexes exactly this text, and
    # tests/search_index_parity_harness.mjs holds both browser paths to it.
    _, _, snapshots = repaired
    dashboard = dashboard_data(load_snapshots(snapshots))
    [row] = [
        row
        for row in dashboard_search_index(dashboard)["observations"]
        if row.get("source") == case["source"] and row.get("source_id") == case["source_id"]
    ]
    text = search_haystack(row)
    assert case["name"].lower() in text
    assert case["source_id"].lower() in text
