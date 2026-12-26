"""Reviewed OpenCompass publishers replace the scraped hub publisher (#599)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from benchmark_radar.catalog_opencompass import normalize_opencompass
from benchmark_radar.catalog_overrides import (
    DEFAULT_OPENCOMPASS_OVERRIDES_PATH,
    IdentityOverrideError,
    apply_opencompass_overrides,
    load_opencompass_overrides,
)


@pytest.fixture(scope="module")
def records() -> list[dict]:
    return normalize_opencompass()["source_records"]


def _by_id(records: list[dict], benchmark_id: str) -> dict:
    return next(r for r in records if str(r["source_benchmark_id"]) == benchmark_id)


def test_mteb_is_credited_to_the_mteb_organization(records) -> None:
    scraped = _by_id(records, "2034")
    assert scraped["publisher"]["role"] == "hub_publisher"

    overrides = load_opencompass_overrides(records, DEFAULT_OPENCOMPASS_OVERRIDES_PATH)
    enriched = apply_opencompass_overrides(records, overrides)

    mteb = _by_id(enriched, "2034")
    assert mteb["publisher"]["name"] == "MTEB"
    assert mteb["publisher"]["role"] == "maintainer"
    assert mteb["publisher"]["locator"].endswith("#benchmarks.2034.publisher")
    # Only the publisher and the review behind it change, and only for
    # reviewed records.
    reviewed = {"publisher", "identity_override"}
    assert {k: v for k, v in mteb.items() if k not in reviewed} == {
        k: v for k, v in scraped.items() if k not in reviewed
    }
    untouched = [r for r in records if str(r["source_benchmark_id"]) != "2034"]
    assert [r for r in enriched if str(r["source_benchmark_id"]) != "2034"] == untouched


def test_the_page_links_the_review_behind_the_credit(records) -> None:
    # The evidence rides on the record, so the page, and an installed archive
    # that ships shards but not the YAML, can show where the credit came from.
    from benchmark_radar.site_pages import _makers_answer

    overrides = load_opencompass_overrides(records, DEFAULT_OPENCOMPASS_OVERRIDES_PATH)
    mteb = _by_id(apply_opencompass_overrides(records, overrides), "2034")

    evidence = mteb["identity_override"]["evidence"]
    assert [item["url"] for item in evidence] == [
        "https://github.com/ktwu01/benchmark-radar/issues/599"
    ]
    assert "https://github.com/ktwu01/benchmark-radar/issues/599" in (_makers_answer(mteb) or "")


def test_editing_the_overrides_redeploys_the_site() -> None:
    workflow = yaml.safe_load(Path(".github/workflows/pages.yml").read_text(encoding="utf-8"))
    triggers = workflow.get("on") or workflow.get(True)
    assert str(DEFAULT_OPENCOMPASS_OVERRIDES_PATH) in triggers["push"]["paths"]


def _write(tmp_path: Path, rows: dict) -> Path:
    path = tmp_path / "opencompass_overrides.yml"
    path.write_text(yaml.safe_dump({"schema_version": 1, "benchmarks": rows}), encoding="utf-8")
    return path


GOOD = {
    "publisher": {"name": "MTEB", "role": "maintainer"},
    "evidence_url": "https://github.com/ktwu01/benchmark-radar/issues/599",
    "note": "Asked for by the benchmark's makers.",
}


@pytest.mark.parametrize(
    ("row_id", "row"),
    [
        ("999999", GOOD),  # not a current OpenCompass id
        ("2034", {**GOOD, "evidence_url": None}),
        ("2034", {**GOOD, "note": " "}),
        ("2034", {**GOOD, "publisher": {"name": "MTEB", "role": "hub_publisher"}}),
        ("2034", {**GOOD, "publisher": {"name": "", "role": "maintainer"}}),
        ("2034", {**GOOD, "released": "2022-10-13"}),  # only reviewed publishers here
    ],
    ids=["unknown-id", "no-evidence", "no-note", "hub-role", "no-name", "extra-field"],
)
def test_the_loader_rejects_rows_it_cannot_stand_behind(tmp_path, records, row_id, row) -> None:
    with pytest.raises(IdentityOverrideError):
        load_opencompass_overrides(records, _write(tmp_path, {row_id: row}))


def test_a_reviewed_row_whose_record_is_gone_fails_the_build(tmp_path, records) -> None:
    overrides = load_opencompass_overrides(records, _write(tmp_path, {"2034": GOOD}))
    others = [r for r in records if str(r["source_benchmark_id"]) != "2034"]

    with pytest.raises(IdentityOverrideError, match="not applied"):
        apply_opencompass_overrides(others, overrides)
