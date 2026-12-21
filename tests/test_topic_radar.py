"""Tests for reusable topic radars, direction filters, saved watches, and RSS feeds (#1591)."""

from __future__ import annotations

import json
import threading
import urllib.request
from datetime import date
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from benchmark_radar.query import QueryError, QueryPaths, QueryService
from benchmark_radar.query_cli import run_query_cli
from benchmark_radar.query_http import create_query_server
from benchmark_radar.topic_radar import (
    SavedRadarStore,
    build_topic_radar,
    classify_catalog_freshness,
    classify_radar_freshness,
    render_topic_radar_rss,
    write_direction_feeds,
)


def _sample_fixture(tmp_path: Path) -> tuple[QueryPaths, dict, list[dict]]:
    index_path = tmp_path / "benchmark-index.json"
    shards_dir = tmp_path / "benchmarks"
    snapshots_dir = tmp_path / "snapshots"
    shards_dir.mkdir(parents=True, exist_ok=True)
    snapshots_dir.mkdir(parents=True, exist_ok=True)

    index_payload = {
        "schema_version": 1,
        "count": 4,
        "library_taxonomy": {
            "groups": [
                {"id": "safety", "name": "Safety & Security"},
                {"id": "domains", "name": "Domains"},
            ],
            "categories": [
                {"id": "cybersecurity", "group": "safety", "name": "Cybersecurity & CTF"},
                {"id": "finance-legal", "group": "domains", "name": "Finance & Law"},
            ],
        },
        "benchmarks": [
            {
                "key": "model-reports:patchbench",
                "slug": "patchbench",
                "name": "PatchBench",
                "description": "Vulnerability repair benchmark in C/C++ repositories.",
                "source": "model_reports",
                "categories": ["security"],
                "languages": ["en"],
                "has_paper": True,
                "has_repo": True,
                "has_dataset": False,
                "has_size": True,
                "released": "2026-12-10",
                "collected_at": "2026-12-17",
                "source_url": "https://arxiv.org/abs/2609.04075",
                "library_direction": {"primary": "cybersecurity", "categories": ["cybersecurity"]},
                "impact": 0.8,
            },
            {
                "key": "model-reports:old_ctf",
                "slug": "old-ctf",
                "name": "LegacyCTF",
                "description": "Exploitation and reverse engineering challenges.",
                "source": "model_reports",
                "categories": ["security"],
                "languages": ["en"],
                "has_paper": False,
                "has_repo": True,
                "has_dataset": False,
                "has_size": False,
                "released": "2024-03-01",
                "collected_at": "2026-12-17",
                "source_url": "https://github.com/example/legacy-ctf",
                "library_direction": {"primary": "cybersecurity", "categories": ["cybersecurity"]},
                "impact": 0.6,
            },
            {
                "key": "model-reports:undated_sec",
                "slug": "undated-sec",
                "name": "MysterySec",
                "description": "Incident response triage scenarios.",
                "source": "model_reports",
                "categories": ["security"],
                "languages": ["en"],
                "has_paper": False,
                "has_repo": False,
                "has_dataset": False,
                "has_size": False,
                "released": None,
                "collected_at": "2026-12-17",
                "source_url": "https://example.org/mystery-sec",
                "library_direction": {"primary": "cybersecurity", "categories": ["cybersecurity"]},
                "impact": 0.5,
            },
            {
                "key": "model-reports:finqa",
                "slug": "finqa",
                "name": "FinQA",
                "description": "Financial question answering.",
                "source": "model_reports",
                "categories": ["finance"],
                "languages": ["en"],
                "has_paper": True,
                "has_repo": True,
                "has_dataset": True,
                "has_size": True,
                "released": "2021-09-01",
                "collected_at": "2026-09-01",
                "source_url": "https://arxiv.org/abs/2109.00122",
                "library_direction": {"primary": "finance-legal", "categories": ["finance-legal"]},
                "impact": 0.9,
            },
        ],
    }
    index_path.write_text(json.dumps(index_payload), encoding="utf-8")
    for record in index_payload["benchmarks"]:
        (shards_dir / f"{record['slug']}.json").write_text(
            json.dumps({"record": record}), encoding="utf-8"
        )

    def _evidence_item(**fields: object) -> dict:
        return {
            "metrics": {},
            "evidence_score": 10.0,
            "relevance_score": 10.0,
            "recency_score": 10.0,
            "adoption_score": 0.0,
            "total_score": 30.0,
            "rationale": "fixture",
            **fields,
        }

    snapshots = [
        {
            "schema_version": 2,
            "date": "2026-11-01",
            "generated_at": "2026-11-01T06:00:00Z",
            "since": "2026-10-31T06:00:00Z",
            "ingest_health": [],
            "producer_health": [],
            "attention": {"observations": []},
            "discovery_state": {},
            "evidence_items": [
                _evidence_item(
                    source="GitHub",
                    source_id="example/legacy-ctf",
                    title="LegacyCTF",
                    summary="Exploitation benchmark repo.",
                    url="https://github.com/example/legacy-ctf",
                    event_kind="released",
                    published_at="2024-03-01T00:00:00Z",
                    categories=["benchmark"],
                )
            ],
        },
        {
            "schema_version": 2,
            "date": "2026-12-20",
            "generated_at": "2026-12-20T06:00:00Z",
            "since": "2026-12-19T06:00:00Z",
            "ingest_health": [],
            "producer_health": [],
            "attention": {"observations": []},
            "discovery_state": {},
            "evidence_items": [
                _evidence_item(
                    source="arXiv",
                    source_id="2612.99999",
                    title="VulnRepairBench: Automated Vulnerability Repair",
                    summary="New vulnerability repair benchmark released this week.",
                    url="https://arxiv.org/abs/2612.99999",
                    event_kind="released",
                    published_at="2026-12-18T00:00:00Z",
                    categories=["benchmark"],
                ),
                _evidence_item(
                    source="GitHub",
                    source_id="example/legacy-ctf",
                    title="LegacyCTF v2 tasks",
                    summary="Added new tasks to existing repo.",
                    url="https://github.com/example/legacy-ctf",
                    event_kind="updated",
                    published_at="2024-03-01T00:00:00Z",
                    updated_at="2026-12-19T12:00:00Z",
                    categories=["benchmark"],
                ),
                _evidence_item(
                    source="DataCite",
                    source_id="10.5281/zenodo.12345",
                    title="Old Exploitation Dataset",
                    summary="Historical exploitation corpus newly deposited.",
                    url="https://doi.org/10.5281/zenodo.12345",
                    event_kind="released",
                    published_at="2026-12-19T00:00:00Z",
                    published_basis="created",
                    published_source_value=None,
                    categories=["dataset"],
                ),
                _evidence_item(
                    source="arXiv",
                    source_id="2401.11111",
                    title="Older Vulnerability Corpus Backfill",
                    summary="Vulnerability benchmark from early 2024 newly indexed.",
                    url="https://arxiv.org/abs/2401.11111",
                    event_kind="released",
                    published_at="2024-01-15T00:00:00Z",
                    categories=["benchmark"],
                ),
            ],
        },
    ]
    for snap in snapshots:
        (snapshots_dir / f"{snap['date']}.json").write_text(json.dumps(snap), encoding="utf-8")

    paths = QueryPaths(index=index_path, shards=shards_dir, snapshots=snapshots_dir)
    return paths, index_payload, snapshots


def test_freshness_distinguishes_newly_published_older_added_updated_and_unverified() -> None:
    as_of = date(2026, 12, 20)
    assert (
        classify_catalog_freshness(
            {"released": "2026-12-10", "collected_at": "2026-12-17"},
            as_of_date=as_of,
            window_days=30,
        )
        == "newly_published"
    )
    assert (
        classify_catalog_freshness(
            {"released": "2024-03-01", "collected_at": "2026-12-17"},
            as_of_date=as_of,
            window_days=30,
        )
        == "older_newly_added"
    )
    assert (
        classify_catalog_freshness(
            {"released": "2024-03-01", "collected_at": "2026-08-01"},
            as_of_date=as_of,
            window_days=30,
        )
        == "established"
    )
    assert (
        classify_catalog_freshness(
            {"released": None, "collected_at": "2026-12-17"},
            as_of_date=as_of,
            window_days=30,
        )
        == "release_date_unknown"
    )

    assert (
        classify_radar_freshness(
            {"event_kind": "released", "published_at": "2026-12-18T00:00:00Z"},
            first_seen_date=as_of,
            window_days=30,
        )
        == "newly_published"
    )
    assert (
        classify_radar_freshness(
            {"event_kind": "released", "published_at": "2024-01-15T00:00:00Z"},
            first_seen_date=as_of,
            window_days=30,
        )
        == "older_newly_added"
    )
    assert (
        classify_radar_freshness(
            {"event_kind": "updated", "published_at": "2024-01-15T00:00:00Z"},
            first_seen_date=as_of,
            window_days=30,
        )
        == "updated"
    )
    # Creation-dated Zenodo deposits without a source publication date must not
    # be mislabelled as newly published.
    assert (
        classify_radar_freshness(
            {
                "event_kind": "released",
                "published_at": "2026-12-19T00:00:00Z",
                "published_basis": "created",
                "published_source_value": None,
            },
            first_seen_date=as_of,
            window_days=30,
        )
        == "date_unverified"
    )


def test_build_topic_radar_keeps_populations_separate_and_matches_anchors_and_terms(
    tmp_path: Path,
) -> None:
    _, index_payload, snapshots = _sample_fixture(tmp_path)
    result = build_topic_radar(
        index_payload,
        snapshots,
        directions=["cybersecurity"],
        terms=["vulnerability", "exploitation"],
        days=30,
        limit=20,
    )
    assert result["catalog"]["direction_total"] == 3
    assert result["catalog"]["total_matching"] == 2
    assert result["catalog"]["summary_counts"] == {
        "newly_published": 1,
        "older_newly_added": 1,
        "established": 0,
        "release_date_unknown": 0,
    }
    # Radar updates stay strictly separate from catalog totals and carry all four
    # distinct freshness states cleanly.
    radar = result["radar_updates"]
    assert radar["total_matching"] == 4
    assert radar["summary_counts"] == {
        "newly_published": 1,
        "older_newly_added": 1,
        "updated": 1,
        "date_unverified": 1,
    }
    by_id = {item["source_id"]: item for item in radar["items"]}
    assert by_id["example/legacy-ctf"]["freshness"] == "updated"
    assert by_id["example/legacy-ctf"]["first_seen_date"] == "2026-11-01"
    assert "catalog_anchor" in by_id["example/legacy-ctf"]["match_basis"]
    assert by_id["2612.99999"]["freshness"] == "newly_published"
    assert by_id["2401.11111"]["freshness"] == "older_newly_added"
    assert by_id["10.5281/zenodo.12345"]["freshness"] == "date_unverified"

    with pytest.raises(ValueError, match="unknown direction"):
        build_topic_radar(index_payload, snapshots, directions=["nonexistent"])


def test_search_direction_and_topic_radar_parity_between_service_and_http(tmp_path: Path) -> None:
    paths, _, _ = _sample_fixture(tmp_path)
    service = QueryService(paths)

    filtered = service.search("benchmark", scope="catalog", direction="cybersecurity")
    assert all(
        "cybersecurity" in (item.get("library_direction") or {}).get("categories", [])
        for item in filtered["results"]
    )
    assert filtered["filters"]["direction"] == "cybersecurity"

    expected_radar = service.topic_radar(
        directions=["cybersecurity"], terms=["vulnerability"], days=30, limit=10
    )
    assert expected_radar["retrieval_mode"] == "topic_radar"
    assert expected_radar["required_citations"]

    server = create_query_server(service, host="127.0.0.1", port=0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with urllib.request.urlopen(
            f"http://127.0.0.1:{port}/api/v1/search?q=benchmark&direction=cybersecurity"
        ) as resp:
            http_search = json.loads(resp.read().decode("utf-8"))
        assert http_search == filtered

        with urllib.request.urlopen(
            f"http://127.0.0.1:{port}/api/v1/topic-radar?direction=cybersecurity&term=vulnerability&days=30&limit=10"
        ) as resp:
            http_radar = json.loads(resp.read().decode("utf-8"))
        assert http_radar == expected_radar
    finally:
        server.shutdown()
        server.server_close()

    with pytest.raises(QueryError) as exc_info:
        service.topic_radar(directions=["unknown-dir"])
    assert exc_info.value.code == "invalid_direction"


def test_cli_watch_save_list_run_rss_and_delete(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    paths, _, _ = _sample_fixture(tmp_path)
    data_home = tmp_path / "home"
    common = [
        "--data-dir",
        str(data_home),
        "--index",
        str(paths.index),
        "--shards",
        str(paths.shards),
        "--snapshots",
        str(paths.snapshots),
    ]

    assert (
        run_query_cli(
            [
                "watch",
                "save",
                "cyber",
                "--direction",
                "cybersecurity",
                "--term",
                "vulnerability",
                "--term",
                "exploitation",
                *common,
                "--json",
            ]
        )
        == 0
    )
    saved = json.loads(capsys.readouterr().out)
    assert saved["saved"] is True
    assert saved["radar"]["name"] == "cyber"
    assert saved["feed_urls"] == ["https://benchmark-radar.org/feeds/directions/cybersecurity.xml"]

    assert run_query_cli(["watch", "list", "--data-dir", str(data_home), "--json"]) == 0
    listed = json.loads(capsys.readouterr().out)
    assert [entry["name"] for entry in listed["radars"]] == ["cyber"]

    assert run_query_cli(["watch", "run", "cyber", *common, "--json"]) == 0
    ran = json.loads(capsys.readouterr().out)
    assert ran["saved_radar"] == "cyber"
    assert ran["catalog"]["total_matching"] == 2
    assert ran["radar_updates"]["total_matching"] == 4

    assert run_query_cli(["watch", "run", "cyber", *common, "--rss"]) == 0
    rss_xml = capsys.readouterr().out
    root = ET.fromstring(rss_xml)
    assert root.tag == "rss"
    items = root.findall("./channel/item")
    assert len(items) == 6

    assert run_query_cli(["watch", "delete", "cyber", "--data-dir", str(data_home), "--json"]) == 0
    deleted = json.loads(capsys.readouterr().out)
    assert deleted == {"deleted": True, "name": "cyber"}

    # Reject path-traversal radar names cleanly.
    store = SavedRadarStore(data_home)
    with pytest.raises(ValueError):
        store.save("../escape", directions=["cybersecurity"])


def test_write_direction_feeds_is_deterministic_and_valid_rss(tmp_path: Path) -> None:
    _, index_payload, snapshots = _sample_fixture(tmp_path)
    out_a = tmp_path / "feeds_a"
    out_b = tmp_path / "feeds_b"
    report_a = write_direction_feeds(index_payload, snapshots, out_a)
    report_b = write_direction_feeds(index_payload, snapshots, out_b)
    assert report_a["directions"] == ["cybersecurity", "finance-legal"]
    assert report_a["feed_count"] == report_b["feed_count"] == 2
    xml_a = (out_a / "cybersecurity.xml").read_text(encoding="utf-8")
    xml_b = (out_b / "cybersecurity.xml").read_text(encoding="utf-8")
    assert xml_a == xml_b
    root = ET.fromstring(xml_a)
    assert root.findtext("./channel/title")
    assert len(root.findall("./channel/item")) >= 3

    # render_topic_radar_rss works cleanly when terms refine the feed.
    refined = build_topic_radar(
        index_payload, snapshots, directions=["cybersecurity"], terms=["vulnerability"]
    )
    refined_xml = render_topic_radar_rss(refined)
    ET.fromstring(refined_xml)
