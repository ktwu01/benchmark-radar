"""Records removed at their authors' request stay out of the committed data (#1438)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from benchmark_radar.removed_records import (
    RemovedRecordsError,
    is_removed_on_request,
    load_removed_records,
    page_identity,
    removal_keys,
)

ROOT = Path(__file__).resolve().parents[1]


def test_every_listed_removal_names_a_page_and_its_request():
    records = load_removed_records()
    assert records
    for record in records:
        assert page_identity(record["url"])
        assert record["issue"]


@pytest.mark.parametrize("missing", ["url", "issue"])
def test_an_entry_without_its_page_or_request_is_rejected(tmp_path, missing):
    entry = {"url": "https://huggingface.co/datasets/someone/thing", "issue": 1}
    entry.pop(missing)
    path = tmp_path / "removed_records.yml"
    path.write_text(json.dumps({"records": [entry]}), encoding="utf-8")
    with pytest.raises(RemovedRecordsError):
        load_removed_records(path)


def test_a_missing_list_is_an_error_not_an_empty_list(tmp_path):
    # An empty list would quietly let removed records back in.
    with pytest.raises(RemovedRecordsError):
        load_removed_records(tmp_path / "absent.yml")


def test_matching_is_on_the_exact_page_identity():
    keys = removal_keys(
        [
            {"url": "https://huggingface.co/datasets/someone/Thing", "issue": 1},
            {"url": "https://openreview.net/forum?id=abc", "issue": 1},
        ]
    )
    # The same page, written differently.
    assert is_removed_on_request("https://www.huggingface.co/datasets/someone/thing/", keys=keys)
    assert is_removed_on_request(
        "https://huggingface.co/datasets/someone/Thing/tree/main", keys=keys
    )
    assert is_removed_on_request("https://openreview.net/forum?id=abc&utm_source=feed", keys=keys)
    # Other pages: a Space sharing the dataset's owner/name, another forum, a
    # same-named GitHub repository, and a neighbouring dataset.
    assert not is_removed_on_request(
        "https://huggingface.co/spaces/someone/Thing", "Hugging Face", "someone/Thing", keys=keys
    )
    assert not is_removed_on_request("https://openreview.net/forum?id=other", keys=keys)
    assert not is_removed_on_request("https://github.com/someone/Thing", keys=keys)
    assert not is_removed_on_request("https://huggingface.co/datasets/someone/Thing2", keys=keys)


def test_no_committed_snapshot_holds_a_removed_record():
    # Only identity-bearing fields are checked: a record that merely mentions a
    # removed page in its text is allowed to stay.
    for path in sorted((ROOT / "data" / "snapshots").glob("*.json")):
        snapshot = json.loads(path.read_text(encoding="utf-8"))
        for item in snapshot.get("evidence_items") or []:
            assert not is_removed_on_request(
                item.get("url"), item.get("source"), item.get("source_id")
            ), f"{path.name} publishes {item.get('url')}"
            linked = [url for url in item.get("artifact_urls") or [] if is_removed_on_request(url)]
            assert not linked, f"{path.name} links {linked}"
        observations = (snapshot.get("benchmark_attention") or {}).get("observations") or []
        for observation in observations:
            assert not is_removed_on_request(observation.get("source_url")), (
                f"{path.name} observes {observation.get('source_url')}"
            )
