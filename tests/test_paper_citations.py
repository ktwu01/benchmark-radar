"""OpenAlex citation counts of benchmark papers (issue #540)."""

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
    "source": {"name": "OpenAlex", "field": "cited_by_count", "retrieved_on": "2026-12-31"},
    "papers": {
        "2605.21858": {"cited_by_count": 42, "openalex": "W1"},
        "2401.00001": {"cited_by_count": 0, "openalex": "W2"},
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


def test_counts_reach_records_by_their_paper_and_zero_is_a_count():
    records = [
        _record("counted", _paper("arxiv:2605.21858")),
        _record("zero", _paper(url="https://arxiv.org/abs/2401.00001")),
        _record("not-returned", _paper("arxiv:2509.99999")),
        _record("no-paper", {"kind": "repo", "id": "gh:a/b"}),
    ]
    assigned = assign_paper_citations(records, DOCUMENT)
    assert assigned["counted"] == {
        "cited_by_count": 42,
        "arxiv": "2605.21858",
        "openalex": "W1",
        "retrieved_on": "2026-12-31",
    }
    assert assigned["zero"]["cited_by_count"] == 0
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
    assert by_key["counted"]["paper_citations"]["cited_by_count"] == 42
    assert by_key["unknown"]["paper_citations"] is None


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


def test_the_fetcher_keys_works_by_their_arxiv_doi_only():
    works = [
        {
            "id": "https://openalex.org/W1",
            "doi": "https://doi.org/10.48550/arXiv.2605.21858",
            "cited_by_count": 42,
        },
        # A journal version has another DOI and is not the arXiv paper's count.
        {
            "id": "https://openalex.org/W9",
            "doi": "https://doi.org/10.1000/journal",
            "cited_by_count": 900,
        },
        {
            "id": "https://openalex.org/W3",
            "doi": "https://doi.org/10.48550/arxiv.2401.00001",
            "cited_by_count": None,
        },
    ]
    assert _script().papers_from_works(works) == {
        "2605.21858": {"cited_by_count": 42, "openalex": "W1"}
    }


def test_the_library_offers_the_citation_sort_and_lists_unknown_records_last():
    page = Path("site/index.html").read_text(encoding="utf-8")
    app = Path("site/assets/app.js").read_text(encoding="utf-8")
    assert '<option value="cited"' in page
    assert re.search(r"const LIBRARY_SORTS = \[[^\]]*\"cited\"", app)
    # The comparator puts a record without a count after every counted one.
    block = app[app.index('if (sort === "cited")') :]
    block = block[: block.index("\n  }\n")]
    assert "paper_citations?.cited_by_count" in block and "=== null" in block
