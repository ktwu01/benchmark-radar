"""The domain gold list and its rank report (#1545)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from benchmark_radar.search_gold import load_gold, markdown_table, rank_report

GOLD_PATH = Path("tests/fixtures/search_gold.yml")


class _FakeService:
    """Returns fixed result lists, so the report logic is tested without a catalog."""

    def __init__(self, by_query: dict[tuple[str, str], list[str]]):
        self.by_query = by_query

    def search(self, query, *, scope, limit, sort):
        names = self.by_query.get((query, sort), self.by_query.get((query, "*"), []))
        return {"results": [_record(name) for name in names[:limit]]}


def _record(name):
    """A result from "key|name", or from a bare name keyed "k:<name>"."""
    key, _, display = name.rpartition("|")
    return {"key": key or f"k:{display}", "name": display}


def _catalog(*names):
    return [_record(name) for name in names]


def _gold(expected, depth=3):
    return {
        "name": "test",
        "depth": depth,
        "domains": [{"id": "d", "query": "finance", "intent": "x", "expected": expected}],
    }


def test_the_committed_gold_list_loads_and_covers_ten_domains():
    gold = load_gold(GOLD_PATH)

    assert len(gold["domains"]) >= 10
    assert all(domain["expected"] for domain in gold["domains"])


def test_duplicate_domain_ids_are_rejected(tmp_path):
    # A repeated id would make two queries read as one row when ranks are compared.
    value = yaml.safe_load(GOLD_PATH.read_text(encoding="utf-8"))
    value["domains"][1]["id"] = value["domains"][0]["id"]
    path = tmp_path / "gold.yml"
    path.write_text(yaml.safe_dump(value), encoding="utf-8")

    with pytest.raises(ValueError, match="unique"):
        load_gold(path)


def test_each_status_is_reported_and_nothing_is_dropped():
    service = _FakeService(
        {
            # FinQA ranks differently per sort; three fillers fill the window.
            ("finance", "impact"): ["Other A", "finqa", "Other B", "Deep One"],
            ("finance", "relevance"): ["FinQA", "Other A", "Other B", "Deep One"],
        }
    )
    gold = _gold(
        [
            {"name": "FinQA", "names": ["FinQA"]},
            {"name": "Deep One", "names": ["Deep One"]},
            {"name": "FinanceBench", "names": ["FinanceBench"]},
        ]
    )

    report = rank_report(service, gold, catalog=_catalog("FinQA", "Deep One"))
    rows = {row["name"]: row for row in report["domains"][0]["expected"]}

    assert rows["FinQA"] == {
        "name": "FinQA",
        "status": "ranked",
        "ranks": {"impact": 2, "relevance": 1},
    }
    # The window was full, so this says nothing about whether "finance" matches it.
    assert rows["Deep One"]["status"] == "outside_window"
    assert rows["FinanceBench"]["status"] == "missing"


def test_catalog_membership_reads_every_record_not_a_search_page():
    # Codex on #1705: HealthBench's own record ranked 21st for its name, so a
    # 20-result name search called an existing record "not in catalog".
    class _IndexService(_FakeService):
        def _load_index(self):
            fillers = [{"name": f"HealthBench Variant {n}"} for n in range(30)]
            return {"benchmarks": [*fillers, {"key": "k:HealthBench", "name": "HealthBench"}]}

    service = _IndexService({("medical", "*"): ["Other A"]})
    gold = _gold([{"name": "HealthBench", "names": ["HealthBench"]}])

    row = rank_report(service, gold)["domains"][0]["expected"][0]

    assert row["status"] == "not_matched"


def test_a_catalog_record_the_query_never_matches_is_not_matched():
    service = _FakeService({("finance", "*"): ["Other A"]})
    gold = _gold([{"name": "HealthBench", "names": ["HealthBench"]}])

    row = rank_report(service, gold, catalog=_catalog("HealthBench"))["domains"][0]["expected"][0]

    assert row["status"] == "not_matched"


def test_a_plus_variant_is_never_credited_as_the_base_benchmark():
    # Codex on #1705: stripping punctuation made "MBPP+" rank as "MBPP".
    service = _FakeService({("finance", "*"): ["MBPP+", "Other A", "MBPP"]})
    gold = _gold([{"name": "MBPP", "names": ["MBPP"]}, {"name": "MBPP+", "names": ["MBPP+"]}])

    rows = rank_report(service, gold, catalog=_catalog("MBPP", "MBPP+"))["domains"][0]["expected"]

    assert [row["ranks"]["impact"] for row in rows] == [3, 1]


def test_the_table_labels_every_row():
    service = _FakeService({("finance", "*"): ["FinQA"]})
    gold = _gold([{"name": "FinQA", "names": ["FinQA"]}, {"name": "Gone", "names": ["Gone"]}])

    table = markdown_table(rank_report(service, gold, catalog=_catalog("FinQA")))

    assert "| finance | FinQA | 1 | 1 |" in table
    assert "| finance | Gone | not in catalog | not in catalog |" in table


def test_keys_keep_two_benchmarks_with_one_name_apart():
    # Codex on #1705: a video benchmark is also called "TAU-Bench" and ranked
    # first for "tau-bench", so a name-only gold entry for the tool-use
    # benchmark took its rank. An entry with keys matches only its own records.
    video, tool_use = "arxiv:2608.05699|TAU-Bench", "llm-stats:tau-bench|Tau-bench"
    service = _FakeService({("finance", "*"): [video, tool_use]})
    gold = _gold([{"name": "tau-bench", "keys": ["llm-stats:tau-bench"]}])

    row = rank_report(service, gold, catalog=_catalog(video, tool_use))["domains"][0]["expected"][0]

    assert row["ranks"] == {"impact": 2, "relevance": 2}


def test_an_entry_needs_keys_or_names(tmp_path):
    value = yaml.safe_load(GOLD_PATH.read_text(encoding="utf-8"))
    value["domains"][0]["expected"][0] = {"name": "FinQA"}
    path = tmp_path / "gold.yml"
    path.write_text(yaml.safe_dump(value), encoding="utf-8")

    with pytest.raises(ValueError, match="needs keys or names"):
        load_gold(path)
