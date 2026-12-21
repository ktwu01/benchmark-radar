import csv
import hashlib
import importlib.util
import json
from pathlib import Path

import pytest
import yaml

from benchmark_radar.catalog import artifact_identifier, normalize_snapshot
from benchmark_radar.leaderboard_snapshots import load_snapshots

ROOT = Path(__file__).resolve().parents[1]


def test_claire_artifact_urls_use_catalog_identity_anchors():
    assert artifact_identifier("https://arxiv.org/abs/2406.01574v2") == "arxiv:2406.01574"
    assert artifact_identifier("https://arxiv.org/pdf/2406.01574.pdf") == "arxiv:2406.01574"
    assert artifact_identifier("https://github.com/TIGER-AI-Lab/MMLU-Pro") == (
        "gh:tiger-ai-lab/mmlu-pro"
    )
    assert artifact_identifier("https://huggingface.co/datasets/xai-org/RealworldQA") == (
        "hf:xai-org/realworldqa"
    )
    assert artifact_identifier("https://github.com/org/repo/tree/main/data") is None


def _export_module():
    path = ROOT / "scripts" / "export_claire_radar_snapshot.py"
    spec = importlib.util.spec_from_file_location("export_claire_radar_snapshot", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _registered_snapshot():
    # A refresh renames the snapshot after its crawl date (#1661), so the test
    # finds it by its adapter, not by one dated id.
    [snapshot] = [
        row
        for row in load_snapshots()["snapshots"]
        if row.get("catalog_adapter") == "claire_radar_v1"
    ]
    return snapshot


def test_export_preserves_every_record_with_exact_source_ids_and_review_states():
    module = _export_module()
    document = {
        "records": [
            {
                "id": "accepted",
                "name": "Accepted Bench",
                "displayEligible": True,
                "releasedAt": "2026-09-24",
                "aliases": ["Accepted Evaluation"],
                "whyItMatters": "A fixture-only extra field.",
                "source": {
                    "id": "github:owner/accepted",
                    "type": "github",
                    "url": "https://github.com/owner/accepted",
                },
                "curation": {
                    "state": "ai-reviewed",
                    "reviewedAt": "2026-09-24T12:00:00Z",
                    "model": "claude-haiku",
                },
            },
            {
                "id": "deferred",
                "name": "Deferred Bench",
                "displayEligible": False,
                "source": {
                    "id": "github:owner/deferred",
                    "type": "github",
                    "url": "https://github.com/owner/deferred",
                },
                "curation": {"state": "ai-name-audit-deferred"},
            },
            {
                "id": "unreviewed",
                "name": "Unreviewed Bench",
                "source": {
                    "id": "2609.99999",
                    "type": "arxiv",
                    "url": "https://arxiv.org/abs/2609.99999",
                },
            },
        ]
    }

    rows = module.export_rows(document)

    assert [row["benchmark_id"] for row in rows] == [
        "2609.99999",
        "github:owner/accepted",
        "github:owner/deferred",
    ]
    by_id = {row["benchmark_id"]: row for row in rows}
    assert by_id["github:owner/accepted"]["review_model"] == "claude-haiku"
    assert by_id["github:owner/accepted"]["aliases"] == '["Accepted Evaluation"]'
    assert (
        json.loads(by_id["github:owner/accepted"]["extra_json"])["whyItMatters"]
        == "A fixture-only extra field."
    )
    assert by_id["github:owner/accepted"]["display_eligible"] == "true"
    assert by_id["github:owner/deferred"]["review_state"] == "ai-name-audit-deferred"
    assert by_id["github:owner/deferred"]["display_eligible"] == "false"
    assert by_id["2609.99999"]["review_state"] == "unreviewed"
    assert by_id["2609.99999"]["display_eligible"] == "unknown"
    assert all(len(row["record_sha256"]) == 64 for row in rows)


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:8737",
        "http://sub.localhost/path",
        "http://127.0.0.2",
        "http://127.1",
        "http://2130706433",
        "http://0x7f000001",
        "http://0177.0.0.1",
        "http://127.0.0.1.",
        "http://2130706433.",
        "http://0x7f000001.",
        "http://0177.0.0.1.",
        "http://127%2e0%2e0%2e1",
        "http://127.0.0.1%2e",
        "http://127。0。0。1/",
        "http://１２７.０.０.１/",
        "http://ｌｏｃａｌｈｏｓｔ/",
        "http://ⓛⓞⓒⓐⓛⓗⓞⓢⓣ/",
        "http://127%E3%80%820%E3%80%820%E3%80%821/",
        "http://exa mple.com/",
        "http://example.com:bad/",
        "http://example.com%00.evil/",
        "http://127.0.0.1\\@example.com/",
        "http://localhost\\@example.com/",
        "http://2130706433\\@example.com/",
        "http://0x7f000001\\@example.com/",
        "http://127%2e0%2e0%2e1\\@example.com/",
        "http://example.com:",
        f"http://{'1' * 4301}",
        "http://[::1]",
        "http://[::ffff:127.0.0.1]",
        "http://0.0.0.0",
        "http://[::]",
        "http://[",
    ],
)
def test_export_rejects_local_or_malformed_project_links(url):
    module = _export_module()
    document = {
        "records": [
            {
                "id": "local-project",
                "name": "Local Project Bench",
                "source": {
                    "id": "github:owner/local-project",
                    "type": "github",
                    "url": "https://github.com/owner/local-project",
                },
                "links": {"project": url},
            }
        ]
    }

    [row] = module.export_rows(document)

    assert row["project_url"] == ""


def test_registered_snapshot_preserves_review_provenance_and_links():
    snapshot = _registered_snapshot()

    normalized = normalize_snapshot(snapshot)

    count = snapshot["benchmark_count"]
    assert normalized["validation"]["source_record_count"] == count
    assert normalized["validation"]["score_observation_count"] == 0
    assert normalized["validation"]["score_series_count"] == 0
    assert len(normalized["validation"]["benchmarks_with_zero_observations"]) == count
    # Every row keeps the review and display state upstream gave it, whatever
    # that state is, so deferred and unreviewed records stay inspectable.
    rows = {row["benchmark_id"]: row for row in snapshot["benchmark_rows"]}
    for record in normalized["source_records"]:
        row = rows[record["source_benchmark_id"]]
        provenance = record["provenance"]
        assert provenance.get("review_state", "") == row["review_state"].strip()
        assert provenance.get("display_eligible", "") == row["display_eligible"].strip()
        assert provenance.get("origin_source", "") == row["origin_source"].strip()
        assert record["source_metadata"]["claire_radar"]["id"] == row["origin_record_id"]
        assert all("localhost" not in artifact["url"] for artifact in record["artifacts"])
        assert all("127.0.0.1" not in artifact["url"] for artifact in record["artifacts"])


def test_registered_snapshot_declares_source_neutral_normalization_contract():
    snapshot = _registered_snapshot()

    assert snapshot["score_series_policy"] == "observed_only"
    assert snapshot["catalog_adapter"] == "claire_radar_v1"
    assert snapshot["adapter_options"]["first_public_evidence"] == {
        "2607.05155": "https://edge-bench.org/",
        "2607.07946": "https://datacurve.ai/research",
        "2608.00267": "https://github.com/microsoft/Loopsbench",
    }
    assert "release_evidence" not in snapshot


def test_claire_adapter_translates_every_private_release_date():
    snapshot = _registered_snapshot()
    records = {
        row["source_benchmark_id"]: row for row in normalize_snapshot(snapshot)["source_records"]
    }
    rows_with_dates = {
        row["benchmark_id"]: json.loads(row["extra_json"])["releaseDates"]
        for row in snapshot["benchmark_rows"]
        if (json.loads(row["extra_json"]).get("releaseDates") or {}).get("firstPublicAt")
    }

    assert rows_with_dates
    for source_id, dates in rows_with_dates.items():
        record = records[source_id]
        assert record["released"] == dates["firstPublicAt"]
        assert record["released_reference"]["basis"] == "first_public"
        if dates.get("paperV1At"):
            assert record["publication_dates"][0]["date"] == dates["paperV1At"]
            assert record["publication_dates"][0]["basis"] == "paper_first_version"


def test_catalog_normalizer_contains_no_claire_private_schema_or_series_branch():
    source = (ROOT / "src" / "benchmark_radar" / "catalog.py").read_text(encoding="utf-8")

    assert "releaseDates" not in source
    assert "firstPublicAt" not in source
    assert "paperV1At" not in source
    assert 'source != "claire_radar"' not in source


def test_claire_dates_distinguish_first_public_evidence_from_paper_dates():
    snapshot = _registered_snapshot()
    records = {row["name"]: row for row in normalize_snapshot(snapshot)["source_records"]}

    expected = {
        "DeepSWE": ("2026-05-18", "2026-07-08", "https://datacurve.ai/research"),
        "LoopsBench": ("2026-07-03", "2026-07-31", "https://github.com/microsoft/Loopsbench"),
        "EdgeBench": ("2026-07-02", "2026-07-06", "https://edge-bench.org/"),
    }
    for name, (released, paper_date, source_url) in expected.items():
        record = records[name]
        assert record["source_metadata"]["claire_radar"]["releaseDates"] == {
            "firstPublicAt": released,
            "paperV1At": paper_date,
        }
        assert record["released"] == released
        assert record["released_reference"] == {
            "source_key": record["key"],
            "source_url": source_url,
            "basis": "first_public",
        }
        assert record["publication_dates"] == [
            {
                "date": paper_date,
                "basis": "paper_first_version",
                "source_url": next(
                    artifact["url"]
                    for artifact in record["artifacts"]
                    if artifact["kind"] == "paper"
                ),
            }
        ]


def test_registered_snapshot_retains_every_original_object_losslessly():
    snapshot = _registered_snapshot()

    originals = []
    for row in snapshot["benchmark_rows"]:
        original = json.loads(row["extra_json"])
        payload = json.dumps(
            original, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode()
        assert hashlib.sha256(payload).hexdigest() == row["record_sha256"]
        assert original["id"] == row["origin_record_id"]
        originals.append(original["id"])

    assert len(originals) == snapshot["benchmark_count"]
    assert len(set(originals)) == snapshot["benchmark_count"]


def test_refresh_carries_forward_records_the_upstream_window_dropped():
    # The 2026-10-14 upstream export no longer listed 156 reviewed,
    # display-eligible records from the 2026-09-25 export (AgroVG, KGI-Bench,
    # ...). A source that stops repeating a record must not delete it from the
    # corpus, so the exporter copies those rows unchanged.
    module = _export_module()
    exported = [{"benchmark_id": "b", **{field: "new" for field in module.FIELDS[1:]}}]
    previous = [
        {field: "old-a" if field != "benchmark_id" else "a" for field in module.FIELDS},
        {field: "old-b" if field != "benchmark_id" else "b" for field in module.FIELDS},
    ]

    rows = module.carry_forward(exported, previous)

    assert [row["benchmark_id"] for row in rows] == ["a", "b"]
    assert rows[0] == previous[0]
    assert rows[1]["name"] == "new"


def test_registered_snapshot_keeps_every_record_of_the_previous_export():
    snapshot = _registered_snapshot()
    ids = {row["benchmark_id"] for row in snapshot["benchmark_rows"]}

    # Records only the previous export listed, kept by carry-forward.
    for source_id in ("2605.22034", "2605.22304", "2605.24043"):
        assert source_id in ids


def test_carried_forward_rows_keep_their_original_crawl_time():
    # A row the upstream export no longer lists was last collected in the crawl
    # its cohort names; labelling it with the newest crawl would claim a
    # collection that never happened.
    snapshot = _registered_snapshot()
    records = {
        row["source_benchmark_id"]: row for row in normalize_snapshot(snapshot)["source_records"]
    }
    carried = {
        source_id: cohort["crawled_at"]
        for cohort in snapshot["adapter_options"]["carried_forward"]
        for source_id in cohort["benchmark_ids"]
    }

    for source_id, record in records.items():
        assert record["provenance"]["crawled_at"] == carried.get(source_id, snapshot["crawled_at"])


def test_a_row_in_two_carried_forward_cohorts_is_rejected():
    from benchmark_radar.catalog_snapshot_adapters import (
        CatalogSnapshotAdapterError,
        adapt_catalog_row,
    )

    row = {"benchmark_id": "x", "extra_json": "{}"}
    cohort = {"from_snapshot": "a", "crawled_at": "2026-01-01T00:00:00Z", "benchmark_ids": ["x"]}
    with pytest.raises(CatalogSnapshotAdapterError):
        adapt_catalog_row(
            row,
            adapter="claire_radar_v1",
            adapter_options={"carried_forward": [cohort, {**cohort, "from_snapshot": "b"}]},
            snapshot_id="s",
        )
    adapted = adapt_catalog_row(
        row,
        adapter="claire_radar_v1",
        adapter_options={"carried_forward": [cohort]},
        snapshot_id="s",
    )
    assert adapted["crawled_at"] == "2026-01-01T00:00:00Z"


def test_refresh_moves_returned_records_out_of_old_cohorts():
    # A carried record that upstream lists again was just recollected; leaving
    # it in its old cohort would stamp the fresh row with the old crawl time.
    module = _export_module()
    cohorts = [
        {"from_snapshot": "s1", "crawled_at": "2026-09-25T00:00:00Z", "benchmark_ids": ["a", "b"]}
    ]

    updated = module.update_cohorts(
        cohorts,
        upstream_ids={"b", "x"},
        carried_ids={"a", "c"},
        from_snapshot="s2",
        crawled_at="2026-10-14T00:00:00Z",
    )

    assert updated == [
        {"from_snapshot": "s1", "crawled_at": "2026-09-25T00:00:00Z", "benchmark_ids": ["a"]},
        {"from_snapshot": "s2", "crawled_at": "2026-10-14T00:00:00Z", "benchmark_ids": ["c"]},
    ]


def test_registered_snapshot_names_each_record_after_its_own_link():
    # Issue #1589: every record is keyed by the arXiv paper, GitHub repository
    # or Hugging Face dataset it links, and keeps its former key so its old
    # address can forward to it.
    snapshot = _registered_snapshot()
    records = normalize_snapshot(snapshot)["source_records"]
    spelled = {"arxiv": "arxiv", "github": "gh", "huggingface": "hf"}
    for record in records:
        kind, _, value = record["key"].partition(":")
        linked = {item.get("id") for item in record["artifacts"]}
        assert f"{spelled[kind]}:{value}" in linked, record["key"]
        assert record["former_keys"] == [f"claire-radar:{record['source_benchmark_id']}"]
    kotlin = next(
        r for r in records if r["source_benchmark_id"] == "jetbrains-kotlin-benchmark-2026"
    )
    assert kotlin["key"] == "github:kotlin/kotlin-swe-bench"


def test_a_refreshed_source_keeps_its_name_under_every_crawl_date():
    from benchmark_radar.catalog import snapshot_source

    assert snapshot_source("claire_radar_2026-12-20") == ("claire_radar", "claire-radar")
    assert snapshot_source("claire_radar_2027-01-05") == ("claire_radar", "claire-radar")
    assert snapshot_source("aider_2026-11-27") == ("aider", "aider")
    assert snapshot_source("aider_2026-12-01") is None
    assert snapshot_source("claire_radar") is None


def _refresh_module():
    path = ROOT / "scripts" / "refresh_claire_radar_snapshot.py"
    spec = importlib.util.spec_from_file_location("refresh_claire_radar_snapshot", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _upstream(source_id, name):
    return {
        "id": f"bm_{source_id}",
        "name": name,
        "source": {"id": source_id, "type": "arxiv", "url": f"https://arxiv.org/abs/{source_id}"},
    }


_REGISTRY = """schema_version: 1

snapshots:
  - id: claire_radar_2026-10-14
    source: External arXiv/GitHub/HF index (snapshot)
    crawled_at: "2026-10-14T09:44:51Z"
    description: >-
      The 2026-10-14 export.
    benchmark_file: leaderboard_snapshots/claire_radar_benchmarks_2026-10-14.csv
    benchmark_sha256: {sha}
    benchmark_count: 3
    catalog_adapter: claire_radar_v1
    adapter_options:
      first_public_evidence:
        "2601.00001": https://example.org/
      # Kept through every refresh.
      carried_forward:
        - from_snapshot: claire_radar_2026-09-25
          crawled_at: "2026-09-25T04:40:22Z"
          benchmark_ids:
            - "2601.00002"
    columns:
      benchmark_id: benchmark_id

  # The next source.
  - id: other_2026-01-01
    source: Other
    crawled_at: "2026-01-01T00:00:00Z"
"""


_ONE, _TWO, _FOUR = (
    _upstream("2601.00001", "One"),
    _upstream("2601.00002", "Two"),
    _upstream("2601.00004", "Four"),
)


def _registered(tmp_path, module):
    """A registry whose Claire Radar snapshot holds One and Four, and carries Two."""
    old_rows = _export_module().export_rows({"records": [_ONE, _TWO, _FOUR]})
    old_csv = tmp_path / "leaderboard_snapshots" / "claire_radar_benchmarks_2026-10-14.csv"
    old_csv.parent.mkdir()
    old_csv.write_bytes(module._csv_bytes(old_rows))
    registry = tmp_path / "leaderboard_snapshots.yml"
    registry.write_text(
        _REGISTRY.format(sha=hashlib.sha256(old_csv.read_bytes()).hexdigest()), encoding="utf-8"
    )
    return registry, old_csv, old_rows


def test_refresh_rewrites_only_the_claire_entry_and_keeps_records_upstream_dropped(tmp_path):
    module = _refresh_module()
    registry, old_csv, old_rows = _registered(tmp_path, module)
    # Upstream renamed One, listed Two again, added Three and dropped Four.
    upstream = {
        "records": [
            _upstream("2601.00001", "One, renamed"),
            _upstream("2601.00002", "Two"),
            _upstream("2601.00003", "Three"),
        ]
    }
    commit = "a" * 40

    result = module.refresh(
        upstream, commit=commit, crawled_at="2026-12-20T16:09:55Z", registry=registry
    )

    assert result["added"] == ["2601.00003"]
    assert result["updated"] == 1
    assert result["changed_columns"] == {"name": 1}
    assert result["changed_fields"] == {"name": 1}
    assert result["newly_carried"] == ["2601.00004"]
    assert not old_csv.exists()
    new_csv = tmp_path / "leaderboard_snapshots" / "claire_radar_benchmarks_2026-12-20.csv"
    text = registry.read_text(encoding="utf-8")
    [entry, other] = yaml.safe_load(text)["snapshots"]
    assert entry["id"] == "claire_radar_2026-12-20"
    assert entry["crawled_at"] == "2026-12-20T16:09:55Z"
    assert entry["benchmark_sha256"] == hashlib.sha256(new_csv.read_bytes()).hexdigest()
    assert entry["benchmark_count"] == 4
    assert commit in entry["description"]
    assert entry["adapter_options"]["first_public_evidence"] == {
        "2601.00001": "https://example.org/"
    }
    # Two was collected again, so it leaves its old cohort; Four was last seen
    # in the 2026-10-14 crawl and keeps that crawl's time.
    assert entry["adapter_options"]["carried_forward"] == [
        {
            "from_snapshot": "claire_radar_2026-10-14",
            "crawled_at": "2026-10-14T09:44:51Z",
            "benchmark_ids": ["2601.00004"],
        }
    ]
    assert entry["columns"] == {"benchmark_id": "benchmark_id"}
    assert other == {
        "id": "other_2026-01-01",
        "source": "Other",
        "crawled_at": "2026-01-01T00:00:00Z",
    }
    assert "      # Kept through every refresh.\n" in text
    assert text.endswith(_REGISTRY[_REGISTRY.index("  # The next source.") :])
    with new_csv.open(encoding="utf-8", newline="") as handle:
        rows = {row["benchmark_id"]: row for row in csv.DictReader(handle)}
    assert rows["2601.00004"] == next(
        row for row in old_rows if row["benchmark_id"] == "2601.00004"
    )
    assert rows["2601.00001"]["name"] == "One, renamed"

    # The same upstream commit again changes nothing.
    assert (
        module.refresh(
            upstream, commit=commit, crawled_at="2026-12-20T16:09:55Z", registry=registry
        )
        is None
    )
    assert registry.read_text(encoding="utf-8") == text
    # An older upstream commit never replaces a newer snapshot.
    with pytest.raises(ValueError, match="older"):
        module.refresh(
            {"records": [_upstream("2601.00009", "Nine")]},
            commit=commit,
            crawled_at="2026-11-01T00:00:00Z",
            registry=registry,
        )


def test_a_record_that_only_drops_out_or_comes_back_still_moves_cohort(tmp_path):
    # Two comes back and Four drops out, both unchanged: every row stays byte
    # for byte the same, but Two was collected again and Four was last seen in
    # the 2026-10-14 crawl.
    module = _refresh_module()
    registry, _, _ = _registered(tmp_path, module)

    result = module.refresh(
        {"records": [_ONE, _TWO]},
        commit="b" * 40,
        crawled_at="2026-12-20T16:09:55Z",
        registry=registry,
    )

    assert result["added"] == []
    assert result["updated"] == 0
    assert result["returned"] == ["2601.00002"]
    assert result["newly_carried"] == ["2601.00004"]
    module.pr_body_markdown(result, "https://example.org/run")
    [entry, _] = yaml.safe_load(registry.read_text(encoding="utf-8"))["snapshots"]
    assert entry["crawled_at"] == "2026-12-20T16:09:55Z"
    assert entry["adapter_options"]["carried_forward"] == [
        {
            "from_snapshot": "claire_radar_2026-10-14",
            "crawled_at": "2026-10-14T09:44:51Z",
            "benchmark_ids": ["2601.00004"],
        }
    ]


def test_a_refresh_that_carries_nothing_writes_an_empty_cohort_list(tmp_path):
    module = _refresh_module()
    registry, _, _ = _registered(tmp_path, module)

    module.refresh(
        {"records": [_ONE, _TWO, _FOUR]},
        commit="c" * 40,
        crawled_at="2026-12-20T16:09:55Z",
        registry=registry,
    )

    text = registry.read_text(encoding="utf-8")
    [entry, _] = yaml.safe_load(text)["snapshots"]
    assert entry["adapter_options"]["carried_forward"] == []
    assert "      carried_forward: []\n    columns:\n" in text


def test_a_refresh_refuses_a_previous_snapshot_the_registry_does_not_certify(tmp_path):
    # Carry-forward copies rows from the registered file; a truncated copy
    # would be certified under a new hash with records missing.
    module = _refresh_module()
    registry, old_csv, _ = _registered(tmp_path, module)
    old_csv.write_bytes(old_csv.read_bytes().rsplit(b"\n", 2)[0] + b"\n")

    with pytest.raises(ValueError, match="benchmark_sha256"):
        module.refresh(
            {"records": [_ONE]},
            commit="d" * 40,
            crawled_at="2026-12-20T16:09:55Z",
            registry=registry,
        )
