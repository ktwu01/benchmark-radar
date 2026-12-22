"""Independent audits for any catalog record (#1547)."""

from pathlib import Path

import pytest
import yaml

from benchmark_radar.catalog import CatalogError
from benchmark_radar.catalog_audits import (
    DEFAULT_AUDITS_PATH,
    apply_benchmark_audits,
    load_benchmark_audits,
)
from benchmark_radar.query import _trace_record_changes

RECORDS = [
    {"key": "llm-stats:example", "name": "Example", "score_count": 3},
    {"key": "model-reports:swe", "name": "SWE", "audits": [{"audit_url": "https://a.org/x"}]},
]


def audit(**changes):
    return {
        "auditor": "Jane Doe (University)",
        "audit_date": "2026-12-01",
        "audit_url": "https://example.org/audit",
        "finding": "12 of 500 test items have incorrect reference answers.",
        **changes,
    }


def write(tmp_path, benchmarks):
    path = tmp_path / "benchmark_audits.yml"
    path.write_text(
        yaml.safe_dump({"schema_version": 1, "benchmarks": benchmarks}), encoding="utf-8"
    )
    return path


def test_an_audit_reaches_a_record_from_any_source_and_changes_nothing_else(tmp_path):
    path = write(
        tmp_path, {"llm-stats:example": [audit(receipts=["https://github.com/x/y/issues/1"])]}
    )

    enriched = apply_benchmark_audits(RECORDS, load_benchmark_audits(RECORDS, path))

    assert enriched[0]["audits"] == [
        {
            "auditor": "Jane Doe (University)",
            "audit_date": "2026-12-01",
            "audit_url": "https://example.org/audit",
            "finding": "12 of 500 test items have incorrect reference answers.",
            "receipts": ["https://github.com/x/y/issues/1"],
        }
    ]
    assert {k: v for k, v in enriched[0].items() if k != "audits"} == RECORDS[0]
    assert enriched[1] is RECORDS[1]


def test_registry_audits_stay_first_and_are_not_repeated(tmp_path):
    path = write(
        tmp_path,
        {
            "model-reports:swe": [
                audit(audit_url="https://a.org/x"),
                audit(audit_url="https://b.org/y"),
            ]
        },
    )

    merged = apply_benchmark_audits(RECORDS, load_benchmark_audits(RECORDS, path))[1]["audits"]

    assert [item["audit_url"] for item in merged] == ["https://a.org/x", "https://b.org/y"]


@pytest.mark.parametrize(
    ("entry", "message"),
    [
        ({"llm-stats:missing": [audit()]}, "unknown benchmark key"),
        ({"llm-stats:example": [audit(audit_url="http://example.org/a")]}, "HTTPS audit_url"),
        ({"llm-stats:example": [audit(audit_date="Dec 2026")]}, "exact ISO date"),
        ({"llm-stats:example": [audit(finding=" ")]}, "non-empty finding"),
        ({"llm-stats:example": [audit(auditor="")]}, "non-empty auditor"),
        ({"llm-stats:example": [audit(receipts=["ftp://x"])]}, "receipts"),
        ({"llm-stats:example": [audit(score=1)]}, "unknown fields"),
        ({"llm-stats:example": [audit(), audit()]}, "repeats audit_url"),
        ({"llm-stats:example": []}, "non-empty list"),
    ],
)
def test_an_audit_must_be_cited_dated_and_specific(tmp_path, entry, message):
    # Each audit is a published finding a reader can check, never a rating.
    with pytest.raises(CatalogError, match=message):
        load_benchmark_audits(RECORDS, write(tmp_path, entry))


def test_the_committed_file_loads():
    payload = yaml.safe_load(DEFAULT_AUDITS_PATH.read_text(encoding="utf-8"))
    assert payload["schema_version"] == 1
    assert isinstance(payload["benchmarks"], dict)


def test_a_missing_file_adds_nothing(tmp_path):
    assert load_benchmark_audits(RECORDS, tmp_path / "absent.yml") == {}


def test_the_audit_form_asks_for_a_link_and_a_specific_finding():
    form_path = Path(".github/ISSUE_TEMPLATE/submit-audit.yml")
    form = yaml.safe_load(form_path.read_text(encoding="utf-8"))
    required = {
        field["id"] for field in form["body"] if field.get("validations", {}).get("required")
    }
    assert required == {"benchmark", "audit_url", "auditor", "finding"}


@pytest.mark.parametrize(
    ("stored", "published"),
    [
        ({"key": "llm-stats:example"}, {"key": "llm-stats:example", "audits": [audit()]}),
        ({"key": "llm-stats:example", "audits": [audit()]}, {"key": "llm-stats:example"}),
    ],
    ids=["first audit added", "last audit removed"],
)
def test_trace_reports_an_audit_that_appears_or_disappears(tmp_path, stored, published):
    # Codex on #1712: with no `audits` key on one side, a key-intersection
    # comparison saw no change, so stale audit evidence traced as unchanged.
    changes = _trace_record_changes(stored, published, tmp_path / "normalized.json")

    assert [change["field"] for change in changes] == ["audits"]
