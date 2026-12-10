"""BFE 1.0 levels: frozen inputs, their validation, /bfe/, /levels/ and the benchmark-page block.

The frozen census is a committed source input, so these tests read it directly. A change
that moves any headline number fails here before it reaches the page.
"""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import pytest

from benchmark_radar.bfe import (
    BFE_PAPER_URL,
    FREEZE_COMMIT,
    BfeDataError,
    build_census,
    headline,
    load_bfe,
    load_labels,
    site_payload,
    summary,
    validate,
)
from benchmark_radar.feed import SITE_URL
from benchmark_radar.site_bfe import write_bfe
from benchmark_radar.site_pages import write_benchmark_pages

SITE = Path("site")


@pytest.fixture(scope="module")
def data():
    return load_bfe()


def test_frozen_census_matches_the_v0_18_0_registry(data):
    census = data.census
    assert census["release"] == "v0.18.0"
    assert census["source_commit"] == FREEZE_COMMIT
    assert census["totals"] == {
        "model_cards": 121,
        "organizations": 18,
        "benchmarks": 210,
        "mentions": 1759,
    }
    for bid in ("forecastbench", "prophet_arena"):
        assert census["benchmarks"][bid]["organizations"] == ["Thinking Machines Lab"]


def test_every_label_is_kept_and_counted(data):
    levels = [label["level"] for label in data.labels]
    assert len(levels) == 210
    assert sum(level.startswith("L") for level in levels) == 169
    assert levels.count("unclassified") == 33
    assert levels.count("meta-evaluation") == 8


def test_headline_is_computed_from_the_inputs(data):
    title, counts, unknown = headline(summary(data))
    assert title == (
        "AI labs grade their models on exams. Only 1 of 18 labs tests answers nobody knows yet."
    )
    assert counts == (
        "210 benchmarks across 121 AI model cards from 18 labs. Of the 169 we could place, "
        "101 (60%) only score a known answer."
    )
    assert unknown == (
        "The 2 that test unknown answers, ForecastBench and Prophet Arena, appear only in "
        "Thinking Machines Lab's cards."
    )


def test_census_counts_a_card_once_per_benchmark():
    registry = {
        "benchmarks": [{"id": "a", "name": "A"}, {"id": "b", "name": "B"}],
        "model_cards": [
            {"organization": "X", "benchmarks": ["a", "a", "b"]},
            {"organization": "Y", "benchmarks": ["a"]},
        ],
    }
    census = build_census(registry, source_commit=None)
    assert census["totals"] == {
        "model_cards": 2,
        "organizations": 2,
        "benchmarks": 1,
        "mentions": 2,
    }
    assert census["benchmarks"]["a"] == {"name": "A", "card_count": 2, "organizations": ["X", "Y"]}


def test_validation_rejects_inputs_that_disagree(data):
    ids = set(data.census["benchmarks"])
    validate(data.labels, data.census, ids)
    with pytest.raises(BfeDataError, match="absent from the registry"):
        validate(data.labels, data.census, ids - {"hle"})
    with pytest.raises(BfeDataError, match="labels and census differ"):
        validate(data.labels[1:], data.census, ids)
    broken = copy.deepcopy(data.census)
    broken["totals"]["mentions"] += 1
    with pytest.raises(BfeDataError, match="mention total"):
        validate(data.labels, broken, ids)


def test_labels_reject_a_level_outside_the_scale(tmp_path):
    row = json.loads(Path("data/bfe/model_card_levels.jsonl").read_text().splitlines()[0])
    row["level"] = "L13"
    path = tmp_path / "labels.jsonl"
    path.write_text(json.dumps(row) + "\n")
    with pytest.raises(BfeDataError, match="outside BFE 1.0"):
        load_labels(path)


def test_chart_payload_keeps_every_benchmark(data):
    payload = site_payload(data, lambda bid: bid != "hle")
    assert len(payload["benchmarks"]) == 210
    by_id = {row["id"]: row for row in payload["benchmarks"]}
    assert by_id["terminal_bench"]["page"] == "/benchmarks/terminal_bench/"
    assert by_id["hle"]["page"] is None
    assert by_id["terminal_bench"]["cards"] == 79


def _site(tmp_path: Path) -> Path:
    site = tmp_path / "site"
    (site / "assets").mkdir(parents=True)
    for name in ("index.html", "assets/app.js", "assets/bfe.js"):
        (site / name).write_text((SITE / name).read_text(encoding="utf-8"), encoding="utf-8")
    return site


def test_bfe_page_alias_and_data_are_written(tmp_path, data):
    site = _site(tmp_path)
    result = write_bfe(site, data=data, page_exists=lambda bid: True)
    assert result["paths"] == ["/bfe/"]
    page = (site / "bfe" / "index.html").read_text(encoding="utf-8")
    assert f'<link rel="canonical" href="{SITE_URL}/bfe/">' in page
    assert f'content="{SITE_URL}/assets/bfe-quadrant.png"' in page
    assert "Only 1 of 18 labs tests answers nobody knows yet." in page
    # Compared as exact href values, not substrings of the page.
    hrefs = set(re.findall(r'href="([^"]+)"', page))
    assert {
        "https://arxiv.org/abs/2612.02337",
        "https://arxiv.org/abs/2609.11115",
        "https://benchmarkfirstexam.com/",
    } <= hrefs
    assert page.count("<h1") == 1
    # Every benchmark without a level is listed by name in the method notes.
    for label in data.labels:
        if not label["level"].startswith("L"):
            assert label["name"].replace("&", "&amp;") in page
    alias = (site / "levels" / "index.html").read_text(encoding="utf-8")
    assert f'<link rel="canonical" href="{SITE_URL}/bfe/">' in alias
    assert 'content="0; url=/bfe/"' in alias
    payload = json.loads((site / "data" / "bfe.json").read_text(encoding="utf-8"))
    assert len(payload["benchmarks"]) == 210


def test_every_bfe_js_string_has_a_chinese_translation(tmp_path, data):
    site = _site(tmp_path)
    write_bfe(site, data=data, page_exists=lambda bid: True)
    page = (site / "bfe" / "index.html").read_text(encoding="utf-8")
    baked = json.loads(re.search(r'id="chrome-i18n">(.*?)</script>', page, re.S).group(1))
    script = (SITE / "assets" / "bfe.js").read_text(encoding="utf-8")
    for key in re.findall(r'\bt\(\s*"((?:[^"\\]|\\.)*)"', script):
        assert key in baked, key


def _shard(bid: str, name: str) -> dict:
    return {
        "schema_version": 1,
        "record": {
            "slug": bid,
            "name": name,
            "key": f"model-reports:{bid}",
            "source": "model_reports",
            "categories": [],
            "openness": {"status": "unknown"},
            "description": {},
            "provenance": {},
        },
        "siblings": [],
        "scores_by_source": {},
    }


def test_benchmark_pages_show_the_level_or_an_honest_non_level(tmp_path):
    shard_dir = tmp_path / "shards"
    shard_dir.mkdir()
    shards = {
        "terminal_bench": "Terminal-Bench",
        "cursor_bench": "CursorBench",
        "aa_intelligence_index": "AA Intelligence Index",
        "not_in_census": "Not In Census",
    }
    for bid, name in shards.items():
        (shard_dir / f"{bid}.json").write_text(json.dumps(_shard(bid, name)), encoding="utf-8")
    output = tmp_path / "benchmarks"
    write_benchmark_pages(shard_dir, output)

    def page(bid):
        return (output / bid / "index.html").read_text(encoding="utf-8")

    level = page("terminal_bench")
    assert f'href="{BFE_PAPER_URL}" rel="noopener">BFE L4 · Long agent tasks</a>' in level
    assert 'href="/bfe/"' in level
    assert "not human-audited" in level
    assert "/assets/bfe.css" in level
    assert "BFE: not enough evidence to level" in page("cursor_bench")
    assert "BFE: composite index" in page("aa_intelligence_index")
    assert "record-bfe" not in page("not_in_census")
    # The evidence link is visible beside the level, not hidden in the rationale.
    evidence = level.index('class="record-bfe-evidence"')
    assert 'href="https://arxiv.org/html/2601.11868"' in level[evidence:]
    assert evidence < level.index("<details>")


def test_a_labelled_uncurated_import_is_partially_verified_and_names_its_source(tmp_path):
    """#1506: WANDR has a BFE label but still sits on the placeholder domain."""
    shard = _shard("wandr", "WANDR")
    shard["record"]["categories"] = ["uncategorized"]
    shard["record"]["description"] = {
        "en": "Added from Jason Wei's 2026 release-eval matrix, where 1 of 12 companies "
        "reported it. Not yet curated."
    }
    shard_dir = tmp_path / "shards"
    shard_dir.mkdir()
    (shard_dir / "wandr.json").write_text(json.dumps(shard), encoding="utf-8")
    output = tmp_path / "benchmarks"
    write_benchmark_pages(shard_dir, output)
    page = (output / "wandr" / "index.html").read_text(encoding="utf-8")
    assert "Partially verified" in page
    assert "Imported from Jason Wei&#x27;s 2026 release-eval matrix; curation pending." in page
    assert 'href="https://arxiv.org/abs/2608.14747"' in page
    assert "uncategorized" not in page.lower()
