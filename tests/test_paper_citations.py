"""Citation counts of benchmark papers (issue #540)."""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

from benchmark_radar.catalog import build_benchmark_index
from benchmark_radar.paper_citations import (
    arxiv_id,
    assign_paper_citations,
    load_paper_citations,
    record_arxiv_id,
)

DOCUMENT = {
    "schema_version": 1,
    "source": {"name": "Semantic Scholar", "field": "citationCount", "retrieved_on": "2026-12-31"},
    "papers": {
        "2605.21858": {"cited_by_count": 42, "source_id": "s2a"},
        "2401.00001": {"cited_by_count": 0, "source_id": "s2b"},
    },
}


def _record(key: str, *artifacts: dict) -> dict:
    return {"key": key, "slug": key, "name": key, "source": "test", "artifacts": list(artifacts)}


def _paper(identifier: str = "", url: str = "") -> dict:
    return {"kind": "paper", "id": identifier, "url": url}


def _script():
    spec = importlib.util.spec_from_file_location(
        "fetch_paper_citations", Path("scripts/fetch_paper_citations.py")
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_a_paper_is_read_by_its_versionless_arxiv_id():
    assert arxiv_id(_paper("arxiv:2605.21858v3")) == "2605.21858"
    assert arxiv_id(_paper(url="https://arxiv.org/pdf/2605.21858v2")) == "2605.21858"
    assert arxiv_id({"kind": "repo", "id": "arxiv:2605.21858"}) is None
    assert arxiv_id(_paper("doi:10.1000/xyz")) is None


def test_a_record_takes_its_first_arxiv_paper():
    record = _record(
        "r",
        {"kind": "repo", "id": "gh:a/b"},
        _paper("arxiv:2401.00001"),
        _paper("arxiv:2605.21858"),
    )
    assert record_arxiv_id(record) == "2401.00001"


def test_an_opencompass_record_counts_only_its_declared_paper():
    def hub(*artifacts):
        return {"key": "k", "source": "opencompass_hub", "artifacts": list(artifacts)}

    cited = _paper("arxiv:1809.05053")
    own = {**_paper("arxiv:2402.13109"), "declared": True}
    # The card declares one of the arXiv links: that one, wherever it sorts.
    assert record_arxiv_id(hub(cited, own)) == "2402.13109"
    # CHARM: the card's paper is on ACL, so the README's citations are left.
    assert record_arxiv_id(hub(cited, _paper("arxiv:2004.05986"))) is None
    # A record whose only paper is on arXiv keeps it.
    assert record_arxiv_id(hub(_paper("arxiv:2405.14191"))) == "2405.14191"
    # Other sources list their own paper first.
    assert record_arxiv_id({"source": "model_reports", "artifacts": [cited, own]}) == "1809.05053"


def test_counts_reach_records_by_their_paper_and_zero_is_a_count():
    records = [
        _record("counted", _paper("arxiv:2605.21858")),
        _record("zero", _paper(url="https://arxiv.org/abs/2401.00001")),
        _record("not-returned", _paper("arxiv:2509.99999")),
        _record("no-paper", {"kind": "repo", "id": "gh:a/b"}),
    ]
    assigned = assign_paper_citations(records, DOCUMENT)
    assert assigned["counted"] == 42
    assert assigned["zero"] == 0
    # A paper OpenAlex did not return, and a record without one, stay unknown.
    assert "not-returned" not in assigned and "no-paper" not in assigned
    assert assign_paper_citations(records, None) == {}


def test_a_malformed_count_is_no_count():
    document = {**DOCUMENT, "papers": {"2605.21858": {"cited_by_count": True}}}
    assert assign_paper_citations([_record("r", _paper("arxiv:2605.21858"))], document) == {}


def test_the_index_carries_the_count_or_none():
    records = [_record("counted", _paper("arxiv:2605.21858")), _record("unknown")]
    index = build_benchmark_index(
        records, citations_by_key=assign_paper_citations(records, DOCUMENT)
    )
    by_key = {row["key"]: row for row in index}
    assert by_key["counted"]["paper_citations"] == 42
    assert by_key["unknown"]["paper_citations"] is None


def test_the_index_states_who_counted_once(tmp_path):
    from benchmark_radar.catalog import write_benchmark_index
    from benchmark_radar.paper_citations import paper_citations_source

    records = [_record("counted", _paper("arxiv:2605.21858"))]
    index = build_benchmark_index(
        records, citations_by_key=assign_paper_citations(records, DOCUMENT)
    )
    path = write_benchmark_index(
        index,
        tmp_path / "benchmark-index.json",
        paper_citations_source=paper_citations_source(DOCUMENT),
    )
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["paper_citations_source"] == {
        "name": "Semantic Scholar",
        "field": "citationCount",
        "retrieved_on": "2026-12-31",
    }
    assert payload["benchmarks"][0]["paper_citations"] == 42


def test_the_loader_refuses_another_schema(tmp_path):
    path = tmp_path / "paper_citations.json"
    path.write_text(json.dumps({**DOCUMENT, "schema_version": 2}), encoding="utf-8")
    try:
        load_paper_citations(path)
    except ValueError:
        pass
    else:
        raise AssertionError("schema_version 2 was accepted")
    assert load_paper_citations(tmp_path / "missing.json") is None


def test_the_fetcher_ties_each_count_to_the_id_it_asked():
    asked = ["2109.07958", "2605.21858", "2612.00001"]
    answer = [
        {"paperId": "s2a", "citationCount": 2400},
        {"paperId": "s2b", "citationCount": 0},
        # A paper Semantic Scholar does not know comes back as null.
        None,
    ]
    assert _script().papers_from_batch(asked, answer) == {
        "2109.07958": {"cited_by_count": 2400, "source_id": "s2a"},
        "2605.21858": {"cited_by_count": 0, "source_id": "s2b"},
    }


def test_the_fetcher_refuses_an_answer_that_does_not_line_up():
    try:
        _script().papers_from_batch(["2109.07958", "2605.21858"], [None])
    except ValueError:
        pass
    else:
        raise AssertionError("a short answer was accepted")


def test_the_library_offers_the_citation_sort_and_lists_unknown_records_last():
    page = Path("site/index.html").read_text(encoding="utf-8")
    app = Path("site/assets/app.js").read_text(encoding="utf-8")
    assert '<option value="cited"' in page
    assert re.search(r"const LIBRARY_SORTS = \[[^\]]*\"cited\"", app)
    # The comparator puts a record without a count after every counted one.
    block = app[app.index('if (sort === "cited")') :]
    block = block[: block.index("\n  }\n")]
    assert "record.paper_citations" in block and "=== null" in block
