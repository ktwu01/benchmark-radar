"""Records removed at their authors' request stay out of the committed data (#1438)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from benchmark_radar.removed_records import (
    RemovedRecordsError,
    is_removed_on_request,
    load_removed_records,
    page_key,
    removal_keys,
)

ROOT = Path(__file__).resolve().parents[1]


def test_every_listed_removal_names_a_page_and_its_request():
    records = load_removed_records()
    assert records
    for record in records:
        assert page_key(record["url"])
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


def test_matching_is_on_the_exact_page_and_host():
    url = "https://huggingface.co/datasets/someone/Thing"
    keys = removal_keys([{"url": url, "issue": 1}])
    assert is_removed_on_request("https://www.huggingface.co/datasets/someone/thing/", keys=keys)
    assert is_removed_on_request(
        "https://huggingface.co/datasets/someone/Thing/tree/main", "someone/Thing", keys=keys
    )
    # A same-named repository on another host, or a neighbour, is not removed.
    assert not is_removed_on_request("https://github.com/someone/Thing", "someone/Thing", keys=keys)
    assert not is_removed_on_request("https://huggingface.co/datasets/someone/Thing2", keys=keys)


def test_no_committed_snapshot_holds_a_removed_record():
    pages = [page_key(record["url"]) for record in load_removed_records()]
    for path in sorted((ROOT / "data" / "snapshots").glob("*.json")):
        text = path.read_text(encoding="utf-8").lower()
        found = [page for page in pages if page.split("/", 1)[1] in text]
        assert not found, f"{path.name} still holds {found}"
