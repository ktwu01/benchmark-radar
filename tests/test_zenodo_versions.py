"""Zenodo versions join their deposit through data/zenodo_versions.yml (#1367)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from benchmark_radar import zenodo_versions
from benchmark_radar.corpus import artifact_alias_map, exact_artifact_key
from benchmark_radar.record_pages import assign_slugs
from benchmark_radar.removed_records import page_identity
from benchmark_radar.search_index import record_key
from benchmark_radar.snapshots import dashboard_search_index, mark_zenodo_deposits
from benchmark_radar.zenodo_versions import (
    ZenodoVersionsError,
    concept_from_datacite,
    load_zenodo_versions,
    refresh_versions,
    snapshot_record_ids,
    write_zenodo_versions,
    zenodo_record_id,
)

ROOT = Path(__file__).resolve().parents[1]

# SigNest, as DataCite states it: 24538325 and 23912715 are versions of the
# deposit whose "all versions" record is 23912714.
SIGNEST = {"23912715": "23912714", "24538325": "23912714"}


@pytest.fixture
def signest_map(monkeypatch):
    monkeypatch.setattr(zenodo_versions, "_default_versions", lambda: dict(SIGNEST))


def _datacite(record: str, title: str = "SigNest benchmark dataset", **extra) -> dict:
    doi = f"https://doi.org/10.5281/zenodo.{record}"
    return {
        "source": "DataCite",
        "source_id": f"10.5281/zenodo.{record}",
        "title": title,
        "url": doi,
        "artifact_urls": [doi],
        "summary": "",
        "categories": ["benchmark"],
        **extra,
    }


def _doi(record: str) -> str:
    return f"https://doi.org/10.5281/zenodo.{record}"


def _github(owner: str) -> dict:
    url = f"https://github.com/{owner}/leaderboard"
    return {
        "source": "GitHub",
        "source_id": f"{owner}/leaderboard",
        "title": "leaderboard",
        "url": url,
        "artifact_urls": [url],
        "summary": "",
        "categories": ["benchmark"],
    }


def _datacite_payload(*relations: tuple[str, str, str]) -> dict:
    return {
        "data": {
            "attributes": {
                "relatedIdentifiers": [
                    {
                        "relationType": relation,
                        "relatedIdentifierType": kind,
                        "relatedIdentifier": identifier,
                    }
                    for relation, kind, identifier in relations
                ]
            }
        }
    }


def test_a_zenodo_record_id_is_read_from_a_doi_url_or_bare_id():
    assert zenodo_record_id("10.5281/zenodo.24538325") == "24538325"
    assert zenodo_record_id("https://doi.org/10.5281/ZENODO.24538325") == "24538325"
    assert zenodo_record_id("24538325") == "24538325"
    assert zenodo_record_id("10.48550/arxiv.2502.19187") is None


def test_ids_come_from_zenodo_and_datacite_records_only():
    snapshots = [
        {
            "evidence_items": [
                {"source": "Zenodo", "source_id": "22159711"},
                _datacite("24538325"),
                {"source": "DataCite", "source_id": "10.1234/other.5"},
                {"source": "GitHub", "source_id": "zenodo/12345"},
            ]
        },
        {"evidence_items": [_datacite("24538325"), {"source": "Zenodo", "source_id": "9"}]},
    ]
    assert snapshot_record_ids(snapshots) == ["9", "22159711", "24538325"]


def test_only_a_doi_is_version_of_relation_names_the_deposit():
    payload = _datacite_payload(
        ("Cites", "DOI", "10.5281/zenodo.1"),
        ("IsSupplementTo", "DOI", "10.5281/zenodo.2"),
        ("IsVersionOf", "URL", "https://zenodo.org/records/3"),
        ("IsVersionOf", "DOI", "10.5281/zenodo.23912714"),
    )
    assert concept_from_datacite(payload, "24538325") == "23912714"
    # The deposit's own record lists its versions, not a parent.
    concept = _datacite_payload(("HasVersion", "DOI", "10.5281/zenodo.24538325"))
    assert concept_from_datacite(concept, "23912714") is None
    with pytest.raises(ZenodoVersionsError):
        concept_from_datacite({"errors": []}, "1")


def test_a_failed_lookup_keeps_its_verified_link_and_is_reported():
    answers = {
        "24538325": _datacite_payload(("IsVersionOf", "DOI", "10.5281/zenodo.23912714")),
        "23912714": _datacite_payload(),
        "777": _datacite_payload(),
    }

    def fetch(record):
        if record not in answers:
            raise OSError("timed out")
        return answers[record]

    existing = {"23912715": "23912714", "777": "700", "gone": "1"}
    versions, unresolved = refresh_versions(
        ["23912714", "23912715", "24538325", "777", "888"], existing, fetch
    )
    assert versions == {"23912715": "23912714", "24538325": "23912714"}
    assert unresolved == ["23912715", "888"]


def test_a_rerun_over_the_same_evidence_writes_the_same_bytes(tmp_path):
    path = tmp_path / "zenodo_versions.yml"
    write_zenodo_versions(path, {"24538325": "23912714", "23912715": "23912714", "9": "8"})
    first = path.read_bytes()
    write_zenodo_versions(path, load_zenodo_versions(path))
    assert path.read_bytes() == first
    assert list(load_zenodo_versions(path)) == ["9", "23912715", "24538325"]
    write_zenodo_versions(path, load_zenodo_versions(path), ["700", "12"])
    assert zenodo_versions.load_unresolved(path) == {"12", "700"}
    assert path.read_text(encoding="utf-8").endswith("unresolved:\n- '12'\n- '700'\n")
    assert b"retrieved" not in first and b"checked" not in first


def test_a_malformed_map_is_rejected(tmp_path):
    path = tmp_path / "zenodo_versions.yml"
    path.write_text("schema_version: 1\nversions:\n  '5': '5'\n", encoding="utf-8")
    with pytest.raises(ZenodoVersionsError):
        load_zenodo_versions(path)


def test_the_committed_map_loads():
    versions = load_zenodo_versions(ROOT / "data" / "zenodo_versions.yml")
    assert all(record != concept for record, concept in versions.items())


def test_a_version_joins_its_deposit_and_same_names_stay_apart(signest_map):
    items = [
        _datacite("23912714"),
        _datacite("23912715"),
        # Nov 26's stored record names only its own DOI.
        _datacite("24538325"),
        _github("DialFork"),
        _github("GSMA"),
    ]
    aliases = artifact_alias_map(items)
    identities = [aliases[exact_artifact_key(item)] for item in items]
    assert len(set(identities[:3])) == 1
    assert len(set(identities)) == 3


def test_removing_a_version_does_not_name_its_whole_deposit(signest_map):
    version = page_identity("https://doi.org/10.5281/zenodo.24538325")
    assert "artifact:doi:10.5281/zenodo.23912714" not in version


def _dashboard(days: list[tuple[str, list[dict]]]) -> dict:
    return {
        "generated_at": "build",
        "latest_date": days[-1][0],
        "days": [
            {"date": date, "generated_at": f"{date}T12:00:00Z", "evidence_items": items}
            for date, items in days
        ],
    }


def test_archive_search_shows_one_result_per_deposit_with_every_version_doi(signest_map):
    dashboard = _dashboard(
        [
            ("2026-11-03", [_datacite("23912715"), _github("DialFork")]),
            ("2026-11-04", [_datacite("23912714"), _github("GSMA")]),
            ("2026-11-26", [_datacite("24538325", summary="v2")]),
        ]
    )
    assert mark_zenodo_deposits(dashboard) == 3
    rows = dashboard_search_index(dashboard)["observations"]
    signest = [row for row in rows if row["source"] == "DataCite"]
    # One SigNest result, the latest version, whose links reach every version.
    assert {record_key(row) for row in signest} == {"evidence\0zenodo-deposit:23912714"}
    latest = max(signest, key=lambda row: row["snapshot_date"])
    assert latest["source_id"] == "10.5281/zenodo.24538325"
    assert latest["deposit_records"] == ["23912714", "23912715", "24538325"]
    # Same-named repositories remain separate results.
    leaderboards = {record_key(row) for row in rows if row["source"] == "GitHub"}
    assert len(leaderboards) == 2


def test_a_deleted_version_joins_through_the_concept_doi_it_stored(monkeypatch):
    # Zenodo has deleted 23912715 (410) and DataCite no longer lists it, so
    # the map cannot hold it; its stored copy still links 23912714, a deposit
    # the map verifies through another version.
    monkeypatch.setattr(zenodo_versions, "_default_versions", lambda: {"24538325": "23912714"})
    stored = _datacite("23912715")
    stored["artifact_urls"].append("https://doi.org/10.5281/zenodo.23912714")
    # A record a lookup answered for (no parent) is its own deposit, links aside.
    monkeypatch.setattr(zenodo_versions, "_default_unresolved", lambda: frozenset())
    assert zenodo_versions.record_deposit(stored) is None
    monkeypatch.setattr(
        zenodo_versions, "_default_unresolved", lambda: frozenset({"23912715", "23912716"})
    )
    assert zenodo_versions.record_deposit(stored) == "23912714"
    # A link to an unverified record, or to two deposits, joins nothing.
    other = _datacite("23912716")
    other["artifact_urls"].append("https://doi.org/10.5281/zenodo.99")
    assert zenodo_versions.record_deposit(other) is None
    monkeypatch.setattr(
        zenodo_versions, "_default_versions", lambda: {"24538325": "23912714", "6": "5"}
    )
    stored["artifact_urls"].append("https://doi.org/10.5281/zenodo.5")
    assert zenodo_versions.record_deposit(stored) is None


def test_a_deposit_collected_after_the_backfill_is_one_result(monkeypatch):
    # The map knows neither record: the connector named the version's deposit
    # in version_of, and that alone joins it to the concept record.
    monkeypatch.setattr(zenodo_versions, "_default_versions", lambda: {})
    version = _datacite("30000002", title="NewBench")
    version["version_of"] = {_doi("30000002"): _doi("30000001")}
    concept = _datacite("30000001", title="NewBench")
    dashboard = _dashboard([("2026-12-09", [concept]), ("2026-12-10", [version])])
    assert mark_zenodo_deposits(dashboard) == 2
    rows = dashboard_search_index(dashboard)["observations"]
    assert {record_key(row) for row in rows} == {"evidence\0zenodo-deposit:30000001"}


def test_a_daily_merge_of_two_versions_keeps_its_deposit(monkeypatch):
    # Two versions merged in one run carry the concept and the absorbed
    # version among their links; version_of still names each one's deposit.
    monkeypatch.setattr(zenodo_versions, "_default_versions", lambda: {})
    merged = _datacite("30000003")
    merged["artifact_urls"] += [
        "https://doi.org/10.5281/zenodo.30000001",
        "https://doi.org/10.5281/zenodo.30000002",
    ]
    merged["version_of"] = {
        _doi("30000003"): _doi("30000001"),
        _doi("30000002"): _doi("30000001"),
    }
    later = _datacite("30000004")
    later["version_of"] = {_doi("30000004"): _doi("30000001")}
    groups = zenodo_versions.deposit_groups([merged, later])
    assert groups == {"30000003": "30000001", "30000004": "30000001"}
    # The absorbed 30000002 is listed among the deposit's members too.
    dashboard = _dashboard([("2026-12-10", [merged]), ("2026-12-11", [later])])
    mark_zenodo_deposits(dashboard)
    assert later["deposit_records"] == ["30000001", "30000002", "30000003", "30000004"]


def test_a_concept_row_that_absorbed_its_version_is_the_deposit(monkeypatch):
    # A deposit the backfill never saw: a daily merge kept the concept row
    # 30000001 and folded in its version 30000002, so only the version's
    # version_of entry names the concept. That entry still makes 30000001
    # the deposit, with the absorbed version among its members.
    monkeypatch.setattr(zenodo_versions, "_default_versions", lambda: {})
    monkeypatch.setattr(zenodo_versions, "_default_unresolved", lambda: frozenset())
    concept = _datacite("30000001", title="NewBench")
    concept["artifact_urls"].append(_doi("30000002"))
    concept["version_of"] = {_doi("30000002"): _doi("30000001")}
    assert zenodo_versions.deposit_groups([concept]) == {"30000001": "30000001"}
    dashboard = _dashboard([("2026-12-10", [concept])])
    assert mark_zenodo_deposits(dashboard) == 1
    assert concept["record_identity"] == "zenodo-deposit:30000001"
    assert concept["deposit_records"] == ["30000001", "30000002"]


def test_a_record_removed_on_request_is_no_deposit_member(monkeypatch, tmp_path):
    # #1438: the author asked to remove the concept 30000001, so the pipeline
    # stripped its link from the kept version 30000002. The version still
    # names it in version_of; the members list must not bring it back.
    monkeypatch.setattr(zenodo_versions, "_default_versions", lambda: {})
    version = _datacite("30000002", title="NewBench")
    version["version_of"] = {_doi("30000002"): _doi("30000001")}
    dashboard = _dashboard([("2026-12-10", [version])])
    zenodo_versions.annotate_deposits(
        (item for day in dashboard["days"] for item in day["evidence_items"]),
        removed=lambda record: record == "30000001",
    )
    assert version["record_identity"] == "zenodo-deposit:30000001"
    assert version["deposit_records"] == ["30000002"]
    # The checkout's list is read by default, by DOI or by record page.
    removal = tmp_path / "data" / "removed_records.yml"
    removal.parent.mkdir()
    removal.write_text(
        "records:\n  - url: https://zenodo.org/records/30000001\n    issue: 1\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    from benchmark_radar import removed_records

    removed_records._default_keys.cache_clear()
    try:
        assert zenodo_versions.removed_zenodo_record("30000001")
        assert not zenodo_versions.removed_zenodo_record("30000002")
    finally:
        removed_records._default_keys.cache_clear()


def test_links_a_merge_left_behind_are_not_a_deposit(monkeypatch):
    # 23422659 (resolved, no parent) absorbed 23403674, a version of another
    # deposit, in a daily merge: it carries that record's links and its
    # version_of entry, but both describe 23403674, not 23422659.
    monkeypatch.setattr(zenodo_versions, "_default_versions", lambda: {})
    monkeypatch.setattr(zenodo_versions, "_default_unresolved", lambda: frozenset())
    results = _datacite("23422659")
    results["artifact_urls"] += [_doi("23403673"), _doi("23403674")]
    results["version_of"] = {_doi("23403674"): _doi("23403673")}
    version = _datacite("23403674")
    version["version_of"] = {_doi("23403674"): _doi("23403673")}
    dashboard = _dashboard([("2026-10-16", [version]), ("2026-10-18", [results])])
    mark_zenodo_deposits(dashboard)
    assert "record_identity" not in results
    assert version["deposit_records"] == ["23403673", "23403674"]


def test_each_version_keeps_its_own_record_page(signest_map):
    # Search folds the versions; their permalinks under /records/ stay.
    dashboard = _dashboard(
        [
            ("2026-11-03", [_datacite("23912715")]),
            ("2026-11-04", [_datacite("23912714")]),
            ("2026-11-26", [_datacite("24538325")]),
        ]
    )
    mark_zenodo_deposits(dashboard)
    rows = dashboard_search_index(dashboard)["observations"]
    slugs = sorted(slug for slug, _ in assign_slugs(rows))
    assert slugs == [
        "datacite/10.5281/zenodo.23912714",
        "datacite/10.5281/zenodo.23912715",
        "datacite/10.5281/zenodo.24538325",
    ]


def test_the_fetch_script_writes_links_and_reports_failures(tmp_path, monkeypatch, capsys):
    spec = importlib.util.spec_from_file_location(
        "fetch_zenodo_versions", ROOT / "scripts" / "fetch_zenodo_versions.py"
    )
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    snapshots = tmp_path / "snapshots"
    snapshots.mkdir()
    monkeypatch.setattr(
        script,
        "load_snapshots",
        lambda _: [
            {"evidence_items": [_datacite("24538325"), _datacite("23912714")]},
            {"evidence_items": [_datacite("23912715")]},
        ],
    )

    calls = []

    def get_json(url, params=None, **_):
        calls.append(url)
        if url == zenodo_versions.DATACITE_SEARCH_URL:
            # The search answers one record; the other is looked up alone.
            assert '"10.5281/zenodo.24538325"' in params["query"]
            entry = _datacite_payload(("IsVersionOf", "DOI", "10.5281/zenodo.23912714"))
            return {"data": [{"id": "10.5281/zenodo.24538325", **entry["data"]}]}
        if url == zenodo_versions.ZENODO_RECORD_URL.format(record="23912715"):
            # DataCite no longer has it; Zenodo's own record names its deposit.
            return {"id": 23912715, "conceptrecid": "23912714"}
        raise OSError("unavailable")

    monkeypatch.setattr(script, "get_json", get_json)
    output = tmp_path / "zenodo_versions.yml"
    arguments = ["--snapshots", str(snapshots), "--output", str(output), "--delay", "0"]
    assert script.main(arguments) == 0
    assert load_zenodo_versions(output) == {"23912715": "23912714", "24538325": "23912714"}
    assert zenodo_versions.load_unresolved(output) == {"23912714"}
    errors = capsys.readouterr().err
    assert "unresolved: 23912714" in errors and "unresolved: 23912715" not in errors
    assert calls[0] == zenodo_versions.DATACITE_SEARCH_URL
    assert sorted(calls[1:]) == sorted(
        [
            zenodo_versions.DATACITE_DOI_URL.format(record="23912714"),
            zenodo_versions.ZENODO_RECORD_URL.format(record="23912714"),
            zenodo_versions.DATACITE_DOI_URL.format(record="23912715"),
            zenodo_versions.ZENODO_RECORD_URL.format(record="23912715"),
        ]
    )


def test_zenodos_record_names_the_deposit_when_datacite_has_none():
    version = zenodo_versions.zenodo_answer(
        {"id": 23912715, "conceptrecid": "23912714"}, "23912715"
    )
    assert concept_from_datacite(version, "23912715") == "23912714"
    concept = zenodo_versions.zenodo_answer(
        {"id": 23912714, "conceptrecid": "23912714"}, "23912714"
    )
    assert concept_from_datacite(concept, "23912714") is None
    with pytest.raises(ZenodoVersionsError):
        zenodo_versions.zenodo_answer({"id": 1, "conceptrecid": "2"}, "3")


def test_a_search_answer_counts_only_for_records_it_returns_with_relations():
    query = zenodo_versions.batch_query(["1", "24538325"])
    assert query["query"] == 'doi:("10.5281/zenodo.1" OR "10.5281/zenodo.24538325")'
    version = _datacite_payload(("IsVersionOf", "DOI", "10.5281/zenodo.23912714"))["data"]
    answers = zenodo_versions.split_batch(
        {
            "data": [
                {"id": "10.5281/zenodo.24538325", **version},
                # No relatedIdentifiers field: not an answer, so not "no parent".
                {"id": "10.5281/zenodo.1", "attributes": {}},
                {"id": "10.1234/other", "attributes": {"relatedIdentifiers": []}},
            ]
        }
    )
    assert list(answers) == ["24538325"]
    assert concept_from_datacite(answers["24538325"], "24538325") == "23912714"
    with pytest.raises(ZenodoVersionsError):
        zenodo_versions.split_batch({"errors": [{"title": "bad query"}]})
