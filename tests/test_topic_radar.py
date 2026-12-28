"""Tests for reusable topic radars, direction filters, saved watches, and RSS feeds (#1591)."""

from __future__ import annotations

import io
import json
import sys
import threading
import urllib.request
from datetime import date, datetime
from email.utils import parsedate_to_datetime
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
    load_catalog_anchors,
    radar_date_text,
    render_topic_radar_rss,
    write_direction_feeds,
)

_NO_BENCHMARKS = {
    "benchmarks": [],
    "library_taxonomy": {
        "categories": [
            {"id": direction, "name": direction}
            for direction in ("agentic-coding", "composite-index", "cybersecurity", "speech-audio")
        ]
    },
}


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
    # As in the real build, the index row carries no artifact links: a record's
    # paper, repository and dataset are only in its detail shard.
    artifacts = {
        "patchbench": [
            {"kind": "paper", "url": "https://arxiv.org/abs/2609.04075"},
            {"kind": "dataset", "url": "https://huggingface.co/datasets/Example/PatchBench"},
        ]
    }
    for record in index_payload["benchmarks"]:
        detail = {**record, "artifacts": artifacts.get(record["slug"], [])}
        (shards_dir / f"{record['slug']}.json").write_text(
            json.dumps({"record": detail}), encoding="utf-8"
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


def _anchors(paths: QueryPaths, index_payload: dict) -> dict[str, set[str]]:
    return load_catalog_anchors(index_payload, paths.shards, directions=["cybersecurity"])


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
        == "older_recently_collected"
    )
    # Released before an 80-day window and collected inside it, although the two
    # dates are less than 80 days apart (arxiv:2608.03070).
    assert (
        classify_catalog_freshness(
            {"released": "2026-08-04", "collected_at": "2026-10-14"},
            as_of_date=as_of,
            window_days=80,
        )
        == "older_recently_collected"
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

    def radar(published_at: str | None, *, revised: bool = False) -> str:
        return classify_radar_freshness(
            published_at=published_at, first_seen_date=as_of, revised=revised, window_days=30
        )

    assert radar("2026-12-18T00:00:00Z") == "newly_published"
    assert radar("2024-01-15T00:00:00Z") == "older_newly_added"
    assert radar("2026-12-18T00:00:00Z", revised=True) == "updated"
    assert radar(None) == "date_unverified"


def test_build_topic_radar_keeps_populations_separate_and_matches_anchors_and_terms(
    tmp_path: Path,
) -> None:
    paths, index_payload, snapshots = _sample_fixture(tmp_path)
    anchors = _anchors(paths, index_payload)
    result = build_topic_radar(
        index_payload,
        snapshots,
        catalog_anchors=anchors,
        directions=["cybersecurity"],
        terms=["vulnerability", "exploitation"],
        days=30,
        limit=20,
    )
    assert result["catalog"]["direction_total"] == 3
    assert result["catalog"]["total_matching"] == 2
    assert result["catalog"]["summary_counts"] == {
        "newly_published": 1,
        "older_recently_collected": 1,
        "established": 0,
        "release_date_unknown": 0,
    }
    # Only the record that shares a link with a cybersecurity benchmark is known
    # to be about cybersecurity. The other three match a word and are listed apart.
    [update] = result["radar_updates"]["items"]
    assert update["source_id"] == "example/legacy-ctf"
    assert update["freshness"] == "updated"
    assert update["first_seen_date"] == "2026-11-01"
    assert update["matched_catalog_keys"] == ["model-reports:old_ctf"]
    term_matches = result["radar_term_matches"]
    assert term_matches["summary_counts"] == {
        "newly_published": 1,
        "older_newly_added": 1,
        "updated": 0,
        "date_unverified": 1,
    }
    by_id = {item["source_id"]: item for item in term_matches["items"]}
    assert by_id["2612.99999"]["freshness"] == "newly_published"
    assert by_id["2401.11111"]["freshness"] == "older_newly_added"
    assert by_id["10.5281/zenodo.12345"]["freshness"] == "date_unverified"

    with pytest.raises(ValueError, match="unknown direction"):
        build_topic_radar(
            index_payload, snapshots, catalog_anchors=anchors, directions=["nonexistent"]
        )


def test_an_update_from_another_direction_is_a_term_match(tmp_path: Path) -> None:
    paths, index_payload, snapshots = _sample_fixture(tmp_path)

    def watch(direction: str) -> dict:
        return build_topic_radar(
            index_payload,
            snapshots,
            catalog_anchors=_anchors(paths, index_payload),
            directions=[direction],
            terms=["LegacyCTF"],
        )

    [update] = watch("cybersecurity")["radar_updates"]["items"]
    other = watch("finance-legal")
    [match] = other["radar_term_matches"]["items"]
    assert match["source_id"] == update["source_id"]
    assert other["radar_updates"]["items"] == []


def test_a_term_finds_a_secondary_direction(tmp_path: Path) -> None:
    paths, index_payload, _ = _sample_fixture(tmp_path)
    record = next(row for row in index_payload["benchmarks"] if row["name"] == "PatchBench")
    record["primary_direction"] = "cybersecurity"
    record["library_direction"]["categories"] = ["cybersecurity", "finance-legal"]
    paths.index.write_text(json.dumps(index_payload), encoding="utf-8")
    result = QueryService(paths).topic_radar(directions=["cybersecurity"], terms=["finance legal"])
    assert [item["name"] for item in result["catalog"]["items"]] == ["PatchBench"]


@pytest.mark.parametrize(
    ("term", "text", "found"),
    [
        # 2026-12-21: a German summary that has the exact word.
        ("schließt", "Der Datensatz schließt eine Lücke.", True),
        ("SCHLIESST", "Der Datensatz schließt eine Lücke.", True),
        ("évaluation", "Une e\u0301valuation des mode\u0300les.", True),
        ("valuation", "Une évaluation des modèles.", False),
        ("漏洞", "面向漏洞检测的测试集", True),
        ("漏洞", "LLM漏洞检测", True),
        ("llm", "面向LLM漏洞检测", True),
        ("취약점", "소프트웨어 취약점을 찾는 과제", True),
        # 23948559: a longer Russian word.
        ("анализ", "Проанализированы результаты", False),
        ("анализ", "Анализ результатов", True),
        ("हिन्द", "हिन्दी में प्रश्न", False),
        ("हिन्दी", "हिन्दी में प्रश्न", True),
        ("हिन्दी", "प्रश्न हिन्दी।", True),
        ("reverse engineering", "Reverse\u2011Engineering tasks", True),
        ("human-AI", "A human\u2013AI study", True),
        ("zero-day", "Finding zero day flaws", True),
        ("ctf", "Benchmarks on CTFs", False),
    ],
)
def test_a_term_is_found_however_the_text_writes_it(term: str, text: str, found: bool) -> None:
    item = {**_doi("10.1234/x", "2026-12-20T00:00:00Z"), "title": "Record", "summary": text}
    payload = build_topic_radar(
        _NO_BENCHMARKS,
        _history({"2026-12-20": [item]}),
        catalog_anchors={},
        directions=["agentic-coding"],
        terms=[term],
    )
    assert bool(payload["radar_term_matches"]["items"]) is found


def test_a_term_narrows_the_direction(tmp_path: Path) -> None:
    paths, _, _ = _sample_fixture(tmp_path)
    service = QueryService(paths)

    def updates(*terms: str) -> list[str]:
        result = service.topic_radar(directions=["cybersecurity"], terms=terms)
        return [item["source_id"] for item in result["radar_updates"]["items"]]

    assert updates() == ["example/legacy-ctf"]
    # "reverse engineering" is in the benchmark's description, not in the update.
    assert updates("reverse engineering") == ["example/legacy-ctf"]
    assert updates("incident response") == []


def _history(days: dict[str, list[dict]]) -> list[dict]:
    return [{"date": day, "evidence_items": items} for day, items in days.items()]


def test_a_dataset_and_a_space_of_one_name_stay_two_records() -> None:
    # RyeAI/danish-asr-leaderboard is both on the Hub, first seen on different days.
    hub = {
        "source": "Hugging Face",
        "source_id": "RyeAI/danish-asr-leaderboard",
        "title": "Danish ASR leaderboard",
        "event_kind": "released",
        "published_at": "2026-12-19T00:00:00Z",
    }
    dataset = {**hub, "url": f"https://huggingface.co/datasets/{hub['source_id']}"}
    space = {**hub, "url": f"https://huggingface.co/spaces/{hub['source_id']}"}
    result = build_topic_radar(
        _NO_BENCHMARKS,
        _history({"2026-12-19": [dataset], "2026-12-20": [dataset, space]}),
        catalog_anchors={},
        directions=["speech-audio"],
        terms=["ASR"],
    )
    items = result["radar_term_matches"]["items"]
    assert {item["url"]: item["first_seen_date"] for item in items} == {
        dataset["url"]: "2026-12-19",
        space["url"]: "2026-12-20",
    }
    assert len({item["key"] for item in items}) == 2


# Each case is a source's real behaviour: (event_kind, published_at, updated_at)
# per day, then what the record is and whether the last day announces it again.
@pytest.mark.parametrize(
    ("source", "sightings", "freshness", "published_at", "announced_again"),
    [
        pytest.param(
            "Hugging Face",
            [
                ("released", "2026-12-18T13:11:05Z", "2026-12-19T07:20:07Z"),
                ("updated", "2026-12-18T13:11:05Z", "2026-12-19T07:20:07Z"),
            ],
            "newly_published",
            "2026-12-18T13:11:05Z",
            False,
            id="only-the-label-changed",
        ),
        pytest.param(
            "GitHub Organization",
            [
                ("released", "2026-12-19T05:41:27Z", "2026-12-19T06:00:00Z"),
                ("released", "2026-12-19T05:41:27Z", "2026-12-20T14:24:35Z"),
            ],
            "updated",
            "2026-12-19T05:41:27Z",
            True,
            id="a-revision-still-labelled-released",
        ),
        pytest.param(
            "Kaggle Dataset",
            [
                ("discovered", "2026-12-19T05:40:00Z", "2026-12-19T05:40:00Z"),
                ("discovered", "2026-12-19T23:15:46Z", "2026-12-19T23:15:46Z"),
            ],
            "updated",
            None,
            True,
            id="a-revision-later-on-the-first-day",
        ),
        pytest.param(
            "arXiv",
            [
                ("released", "2026-08-05T04:00:00Z", "2026-08-05T04:00:00Z"),
                ("updated", "2026-12-20T05:00:00Z", "2026-12-20T05:00:00Z"),
            ],
            "updated",
            "2026-08-05T04:00:00Z",
            True,
            id="a-replacement-keeps-the-original-date",
        ),
        pytest.param(
            "arXiv",
            [("updated", "2026-12-20T05:00:00Z", "2026-12-20T05:00:00Z")],
            "updated",
            None,
            True,
            id="a-paper-first-seen-as-a-replacement",
        ),
        pytest.param(  # 2612.16742, which has one version.
            "arXiv",
            [
                ("released", "2026-12-19T05:00:00Z", "2026-12-19T05:00:00Z"),
                ("released", "2026-12-20T05:00:00Z", "2026-12-20T05:00:00Z"),
            ],
            "newly_published",
            "2026-12-19T05:00:00Z",
            False,
            id="a-paper-listed-the-next-day-in-another-category",
        ),
        pytest.param(  # As 2607.00711 on 2026-10-05, over a month after its last version.
            "arXiv",
            [
                ("released", "2026-11-15T05:00:00Z", "2026-11-15T05:00:00Z"),
                ("released", "2026-12-20T05:00:00Z", "2026-12-20T05:00:00Z"),
            ],
            "older_newly_added",
            "2026-11-15T05:00:00Z",
            False,
            id="a-paper-listed-weeks-later-with-the-same-text",
        ),
        pytest.param(  # 2611.25249: submitted, then dated by arXiv's listing.
            "XBsleepy",
            [
                ("discovered", "2026-12-17T22:35:01Z", "2026-12-17T22:35:01Z"),
                ("updated", "2026-12-19T05:00:00Z", "2026-12-19T05:00:00Z"),
            ],
            "newly_published",
            "2026-12-17T22:35:01Z",
            False,
            id="a-listing-date-in-place-of-the-submission-date",
        ),
        pytest.param(  # 2612.26249: the day, then the time on that day.
            "Hugging Face Papers",
            [
                ("discovered", "2026-12-18T00:00:00Z", "2026-12-18T00:00:00Z"),
                ("discovered", "2026-12-18T09:52:04Z", "2026-12-18T09:52:04Z"),
            ],
            "newly_published",
            "2026-12-18T00:00:00Z",
            False,
            id="a-date-given-more-exactly",
        ),
    ],
)
def test_a_record_is_updated_only_when_its_source_time_moves(
    source: str,
    sightings: list[tuple[str, str, str]],
    freshness: str,
    published_at: str | None,
    announced_again: bool,
) -> None:
    days = {
        f"2026-12-{19 + offset}": [
            {
                "source": source,
                "source_id": "owner/livebench",
                "title": "LiveBench",
                "url": "https://example.org/owner/livebench",
                "event_kind": kind,
                "published_at": published,
                "updated_at": updated,
            }
        ]
        for offset, (kind, published, updated) in enumerate(sightings)
    }

    def last(history: dict[str, list[dict]]) -> tuple[dict, str | None]:
        payload = build_topic_radar(
            _NO_BENCHMARKS,
            _history(history),
            catalog_anchors={},
            directions=["composite-index"],
            terms=["LiveBench"],
        )
        items = payload["radar_term_matches"]["items"]
        guid = ET.fromstring(render_topic_radar_rss(payload)).findtext("./channel/item/guid")
        return (items[0] if items else {}), guid

    entry, guid = last(days)
    assert (entry["freshness"], entry["published_at"]) == (freshness, published_at)
    _, earlier_guid = last(dict(list(days.items())[:-1]))
    assert (guid != earlier_guid) is announced_again


def _zenodo(record: int, concept: int, published: str) -> dict:
    doi = "https://doi.org/10.5281/zenodo."
    return {
        "source": "Zenodo",
        "source_id": str(record),
        "title": "Harness deposit",
        "url": f"https://zenodo.org/records/{record}",
        "event_kind": "updated",
        "published_at": published,
        "published_basis": "publication_date",
        "updated_at": published,
        "version_of": {f"{doi}{record}": f"{doi}{concept}"},
    }


def _paper(source: str, arxiv_id: str, published: str, **extra: str) -> dict:
    link = f"https://arxiv.org/abs/{arxiv_id}"
    return {
        "source": source,
        "source_id": arxiv_id,
        "title": "Harness paper",
        "url": link if source == "arXiv" else f"https://example.org/{arxiv_id}",
        "artifact_urls": [link],
        "event_kind": "released",
        "published_at": published,
        "updated_at": published,
        **extra,
    }


def _doi(doi: str, published: str) -> dict:
    return {
        "source": "Crossref",
        "source_id": doi,
        "title": "Harness preprint",
        "url": f"https://doi.org/{doi}",
        "event_kind": "released",
        "published_at": published,
        "updated_at": published,
    }


def _only_entry(days: dict[str, list[dict]]) -> tuple[dict, str]:
    payload = build_topic_radar(
        _NO_BENCHMARKS,
        _history(days),
        catalog_anchors={},
        directions=["agentic-coding"],
        terms=["harness"],
    )
    [entry] = payload["radar_term_matches"]["items"]
    guid = ET.fromstring(render_topic_radar_rss(payload)).findtext("./channel/item/guid")
    return entry, guid


# What each source's date means for a record first seen on 2026-12-05.
@pytest.mark.parametrize(
    ("item", "freshness", "published_at", "first_seen"),
    [
        pytest.param(  # RealICU: from May, with one version, and now in another category.
            _paper("arXiv", "2605.13542", "2026-12-04T05:00:00Z"),
            "older_newly_added",
            "2026-05",
            "2026-12-05",
            id="arxiv-older-paper-listed-as-released",
        ),
        pytest.param(  # Submitted on the last day of a month, announced on the next.
            _paper("arXiv", "2611.30001", "2026-12-01T05:00:00Z"),
            "newly_published",
            "2026-12-01T05:00:00Z",
            "2026-12-05",
            id="arxiv-month-end",
        ),
        pytest.param(  # OcuBench: published 2026-10-07, revised on 2026-11-21.
            _paper("Hugging Face Papers", "2610.10703", "2026-11-21T09:00:00Z"),
            "updated",
            "2026-10",
            "2026-12-05",
            id="hugging-face-papers-revision",
        ),
        pytest.param(  # The arXiv API gives both dates.
            _paper(
                "arXiv",
                "2607.18300",
                "2026-07-23T18:00:00Z",
                event_kind="updated",
                updated_at="2026-12-04T10:00:00Z",
            ),
            "updated",
            "2026-07-23T18:00:00Z",
            "2026-12-05",
            id="arxiv-api-revision",
        ),
        pytest.param(  # GoodCodeBench: listed as version 2, with both dates.
            _paper(
                "XBsleepy",
                "2612.07307",
                "2026-12-03T00:00:00Z",
                url="https://arxiv.org/abs/2612.07307v2",
                updated_at="2026-12-04T00:00:00Z",
            ),
            "updated",
            "2026-12-03T00:00:00Z",
            "2026-12-05",
            id="xbsleepy-second-version",
        ),
        pytest.param(
            _paper(
                "XBsleepy",
                "2612.07307",
                "2026-12-03T00:00:00Z",
                url="https://arxiv.org/abs/2612.07307v1",
            ),
            "newly_published",
            "2026-12-03T00:00:00Z",
            "2026-12-05",
            id="xbsleepy-first-version",
        ),
        pytest.param(  # DataCite's own date is the DOI registration.
            _paper("DataCite", "2611.27106", "2026-11-23T00:00:00Z"),
            "newly_published",
            "2026-11",
            "2026-12-05",
            id="doi-registration-of-an-arxiv-paper",
        ),
        pytest.param(  # AgentRE-Bench: Agent Studies gives an update, but no publication.
            {
                "source": "Agent Studies",
                "source_id": "cybersecurity-agent-benchmarks:agentre-bench",
                "title": "Harness benchmark",
                "url": "https://github.com/agentrebench/agentre-bench",
                "event_kind": "released",
                "published_at": "2026-12-04T00:00:00Z",
                "published_basis": "activity",
                "updated_at": "2026-12-04T00:00:00Z",
            },
            "date_unverified",
            None,
            "2026-12-05",
            id="activity-in-place-of-a-publication-date",
        ),
        pytest.param(  # PrimeVul: Agent Studies gives only the month of publication.
            {
                "source": "Agent Studies",
                "source_id": "cybersecurity-agent-benchmarks:primevul",
                "title": "Harness benchmark",
                "url": "https://arxiv.org/pdf/2403.18624",
                "event_kind": "updated",
                "published_at": "2024-03-01T00:00:00Z",
                "published_basis": "month",
                "published_source_value": "2024-03",
                "updated_at": "2026-12-04T00:00:00Z",
            },
            "older_newly_added",
            "2024-03",
            "2026-12-05",
            id="month-only-publication-date",
        ),
        pytest.param(  # Semantic Scholar joins two arXiv papers in one record.
            {
                **_paper("Semantic Scholar", "e9d0a9c8", "2026-12-04T00:00:00Z"),
                "url": "https://www.semanticscholar.org/paper/e9d0a9c8",
                "artifact_urls": [
                    "https://arxiv.org/abs/2612.04311",
                    "https://doi.org/10.48550/arXiv.2507.06506",
                ],
            },
            "newly_published",
            "2026-12-04T00:00:00Z",
            "2026-12-05",
            id="two-arxiv-identifiers",
        ),
        pytest.param(  # The journal version of a paper that is a year older.
            _paper("Semantic Scholar", "2512.01234", "2026-12-04T00:00:00Z"),
            "older_newly_added",
            "2025-12",
            "2026-12-05",
            id="journal-version",
        ),
        pytest.param(
            {
                "source": "DataCite",
                "source_id": "10.1234/old",
                "title": "Harness dataset",
                "url": "https://doi.org/10.1234/old",
                "event_kind": "released",
                "published_at": "2026-12-04T00:00:00Z",
                "updated_at": "2026-12-04T00:00:00Z",
            },
            "date_unverified",
            None,
            "2026-12-05",
            id="doi-registration",
        ),
        pytest.param(  # Zenodo labels almost every new deposit "updated".
            _zenodo(99000001, 99000000, "2026-12-04T00:00:00Z"),
            "newly_published",
            "2026-12-04T00:00:00Z",
            "2026-12-05",
            id="first-version-of-a-deposit",
        ),
        pytest.param(
            _zenodo(99000001, 98000000, "2026-12-04T00:00:00Z"),
            "updated",
            None,
            "2026-12-05",
            id="later-version-of-a-deposit",
        ),
        pytest.param(  # 22655056 is v1.1.0 of its deposit.
            _zenodo(22655056, 22655002, "2026-12-04T00:00:00Z"),
            "updated",
            None,
            "2026-12-05",
            id="later-version-with-a-close-number",
        ),
        pytest.param(  # 25229193: a first version that another upload came between.
            _zenodo(25229193, 25229191, "2026-12-04T00:00:00Z"),
            "newly_published",
            "2026-12-04T00:00:00Z",
            "2026-12-05",
            id="first-version-two-numbers-apart",
        ),
        pytest.param(
            {**_zenodo(99000001, 98000000, "2026-12-04T00:00:00Z"), "version_of": {}},
            "date_unverified",
            None,
            "2026-12-05",
            id="zenodo-record-without-a-verified-deposit",
        ),
        pytest.param(
            _doi("10.21203/rs.3.rs-9904774/v1", "2026-12-04T00:00:00Z"),
            "newly_published",
            "2026-12-04T00:00:00Z",
            "2026-12-05",
            id="first-version-in-the-doi",
        ),
        *(
            pytest.param(
                _doi(doi, "2026-12-04T00:00:00Z"), "updated", None, "2026-12-05", id=f"later-{doi}"
            )
            for doi in (
                "10.26434/chemrxiv.15001616/v4",
                "10.20944/preprints202604.0428.v4",
                "10.31234/osf.io/tyjcs_v3",
                "10.6084/m9.figshare.33191484.v10",
                "10.17632/wsxmhf8sgv.3",
            )
        ),
        pytest.param(  # The DOI of all versions, with a link to the fifth.
            {
                **_doi("10.31234/osf.io/3ytf6", "2026-12-04T00:00:00Z"),
                "artifact_urls": ["https://doi.org/10.31234/osf.io/3ytf6_v5"],
            },
            "updated",
            None,
            "2026-12-05",
            id="doi-of-all-versions",
        ),
        pytest.param(  # A random DOI that only looks like one with a version.
            _doi("10.21227/61s2-v975", "2026-12-04T00:00:00Z"),
            "newly_published",
            "2026-12-04T00:00:00Z",
            "2026-12-05",
            id="doi-without-a-version",
        ),
        pytest.param(
            {
                **_doi("10.1234/x", "2026-12-04T00:00:00Z"),
                "source": "GitHub Release",
                "source_id": "embeddings-benchmark/mteb@2.18.20",
                "url": "https://github.com/embeddings-benchmark/mteb/releases/tag/2.18.20",
            },
            "updated",
            None,
            "2026-12-05",
            id="release-of-a-repository",
        ),
    ],
)
def test_only_a_first_publication_is_newly_published(
    item: dict, freshness: str, published_at: str | None, first_seen: str
) -> None:
    entry, _ = _only_entry({"2026-12-05": [item]})
    assert (entry["freshness"], entry["published_at"], entry["first_seen_date"]) == (
        freshness,
        published_at,
        first_seen,
    )


# The arXiv discovery state holds a paper before its first row in a snapshot.
@pytest.mark.parametrize(
    ("kind", "listed", "freshness", "revised_at"),
    [
        # 2612.12073: replaced nine days after Radar discovered it.
        ("updated", "2026-12-18T05:00:00Z", "updated", "2026-12-18T05:00:00Z"),
        # 2612.16947: one version, listed in a second category the next day.
        ("released", "2026-12-10T05:00:00Z", "newly_published", None),
    ],
)
def test_a_first_row_after_the_discovery_is_a_revision_only_for_a_new_version(
    kind: str, listed: str, freshness: str, revised_at: str | None
) -> None:
    paper = _paper(
        "arXiv", "2612.12073", listed, event_kind=kind, discovered_at="2026-12-09T18:34:25Z"
    )
    entry, _ = _only_entry({listed[:10]: [paper]})
    assert (entry["first_seen_date"], entry["freshness"], entry["revised_at"]) == (
        "2026-12-09",
        freshness,
        revised_at,
    )


def test_a_version_that_a_source_no_longer_names_stays_known() -> None:
    # W7201866319: OpenAlex linked version 2 on one day only.
    row = {**_doi("10.17632/c7d2mcp99w", "2026-12-09T00:00:00Z"), "source": "OpenAlex"}
    named = {**row, "artifact_urls": [f"{row['url']}.2"]}
    entry, guid = _only_entry({"2026-12-10": [named]})
    assert (entry["freshness"], entry["published_at"]) == ("updated", None)
    history = {"2026-12-10": [named], "2026-12-11": [row], "2026-12-12": [row]}
    later, same_guid = _only_entry(history)
    assert (later["freshness"], later["published_at"], same_guid) == ("updated", None, guid)


def test_a_version_named_in_a_later_link_is_a_revision() -> None:
    link = "https://arxiv.org/abs/2612.02042"
    first = _paper("XBsleepy", "2612.02042", "2026-12-02T05:00:00Z", url=link)
    second = {**first, "url": f"{link}v2", "updated_at": "2026-12-02T12:01:07Z"}
    entry, _ = _only_entry({"2026-12-03": [first], "2026-12-04": [second]})
    assert (entry["freshness"], entry["revised_at"]) == ("updated", "2026-12-02T12:01:07Z")


def test_a_paper_listed_the_next_day_with_new_text_is_a_revision() -> None:
    # 2505.11146: versions 3 and 4 were announced on two days in a row.
    first = _paper("arXiv", "2505.11146", "2026-08-11T04:00:00Z")
    second = _paper("arXiv", "2505.11146", "2026-08-12T04:00:00Z", title="Renamed harness paper")
    entry, guid = _only_entry({"2026-08-11": [first], "2026-08-12": [second]})
    _, earlier_guid = _only_entry({"2026-08-11": [first]})
    assert (entry["freshness"], entry["revised_at"]) == ("updated", "2026-08-12T04:00:00Z")
    assert guid != earlier_guid
    # The feed gives the day of the announcement, and no date at all for version 1.
    assert (entry["published_at"], entry["published_basis"], entry["revised_basis"]) == (
        "2025-05",
        "arxiv_identifier_month",
        "arxiv_announcement",
    )


@pytest.mark.parametrize(
    ("arxiv_url", "freshness", "published"),
    [
        # 10.1177/15578666261499737: OpenAlex added the preprint of January on day three.
        ("https://arxiv.org/pdf/2601.23212", "older_newly_added", "2026-01"),
        # A preprint of the same month does not replace the day of the article.
        ("https://arxiv.org/pdf/2611.23212", "newly_published", "2026-11-13T00:00:00Z"),
    ],
)
@pytest.mark.parametrize("source", ["Crossref", "Semantic Scholar"])
def test_a_preprint_found_later_dates_the_paper(
    source: str, arxiv_url: str, freshness: str, published: str
) -> None:
    doi = "https://doi.org/10.1177/15578666261499737"
    scholar = "https://www.semanticscholar.org/paper/15d2643225e28ced36f1713c245f342a6e5c0144"
    item = {
        **_doi("10.1177/15578666261499737", "2026-11-13T00:00:00Z"),
        "title": "An agent harness",
        "source": source,
    }
    links = [[doi], [doi, scholar], [doi, scholar, arxiv_url]]
    days = ["2026-11-13", "2026-11-14", "2026-11-15"]
    entry, _ = _only_entry(
        {day: [{**item, "artifact_urls": urls}] for day, urls in zip(days, links, strict=True)}
    )
    assert (entry["freshness"], entry["published_at"]) == (freshness, published)


@pytest.mark.parametrize(
    ("source", "published", "basis"),
    [
        ("arXiv", "2026-12-04T05:00:00Z", "arxiv_announcement"),
        ("arXiv", "2026-12-03T00:00:00Z", "source_date"),  # A reviewed backfill row.
        ("XBsleepy", "2026-12-04T05:00:00Z", "arxiv_announcement"),
        ("XBsleepy", "2026-12-03T14:28:38Z", "source_date"),
        ("Hugging Face Papers", "2026-12-03T00:00:00Z", "source_date"),
    ],
)
def test_an_announcement_is_not_given_as_the_publication_date(
    source: str, published: str, basis: str
) -> None:
    entry, _ = _only_entry({"2026-12-05": [_paper(source, "2612.07307", published)]})
    assert (entry["published_at"], entry["published_basis"]) == (published, basis)
    assert (entry["revised_at"], entry["revised_basis"]) == (None, None)


def test_hugging_face_date_of_a_later_version_is_not_the_publication_date() -> None:
    # 2612.07307: submitted on December 4. Hugging Face gives version 2's date.
    hub = _paper("Hugging Face Papers", "2612.07307", "2026-12-08T00:00:00Z")
    listed = _paper("XBsleepy", "2612.07307", "2026-12-04T11:20:05Z")

    def hub_entry(days: dict[str, list[dict]]) -> tuple[str, str, str | None]:
        items = build_topic_radar(
            _NO_BENCHMARKS,
            _history(days),
            catalog_anchors={},
            directions=["agentic-coding"],
            terms=["harness"],
        )["radar_term_matches"]["items"]
        [entry] = [item for item in items if item["source"] == "Hugging Face Papers"]
        return entry["freshness"], entry["published_at"], entry["revised_at"]

    revision = ("updated", "2026-12-04T11:20:05Z", "2026-12-08T00:00:00Z")
    assert hub_entry({"2026-12-08": [listed], "2026-12-11": [hub]}) == revision
    assert hub_entry({"2026-12-11": [hub, listed]}) == revision
    # An earlier date that arrives later corrects the date, and announces nothing.
    assert hub_entry({"2026-12-11": [hub], "2026-12-12": [listed]}) == (
        "newly_published",
        "2026-12-04T11:20:05Z",
        None,
    )


def test_a_hugging_face_date_after_the_paper_existed_is_a_later_version() -> None:
    def hub(arxiv_id: str, published: str) -> dict:
        return _paper("Hugging Face Papers", arxiv_id, published)

    days = {
        "2026-11-17": [_paper("arXiv", "2611.20100", "2026-11-17T05:00:00Z")],
        "2026-12-03": [
            # 2611.40556: version 1 is from November 30, version 2 from December 1.
            hub("2611.40556", "2026-12-01T00:00:00Z"),
            # Its number was passed on November 17.
            hub("2611.20050", "2026-11-20T00:00:00Z"),
            hub("2611.20060", "2026-11-13T00:00:00Z"),
        ],
    }
    items = build_topic_radar(
        _NO_BENCHMARKS,
        _history(days),
        catalog_anchors={},
        directions=["agentic-coding"],
        terms=["harness"],
    )["radar_term_matches"]["items"]
    assert {
        item["source_id"]: (item["freshness"], item["published_at"])
        for item in items
        if item["source"] == "Hugging Face Papers"
    } == {
        "2611.40556": ("updated", "2026-11"),
        "2611.20050": ("updated", "2026-11"),
        "2611.20060": ("newly_published", "2026-11-13T00:00:00Z"),
    }


def test_an_old_arxiv_number_listed_as_released_shows_only_its_month() -> None:
    # 2609.03203: version 1 is from September 2, which this listing does not say.
    days = {
        "2026-09-04": [_paper("arXiv", "2609.04410", "2026-09-04T04:00:00Z")],
        "2026-09-22": [
            _paper("arXiv", "2609.03203", "2026-09-22T04:00:00Z"),
            _paper("arXiv", "2609.22212", "2026-09-22T04:00:00Z"),
        ],
        # Listed again in another category: still no publication date.
        "2026-09-23": [_paper("arXiv", "2609.03203", "2026-09-23T04:00:00Z")],
    }
    items = build_topic_radar(
        _NO_BENCHMARKS,
        _history(days),
        catalog_anchors={},
        directions=["agentic-coding"],
        terms=["harness"],
    )["radar_term_matches"]["items"]
    assert {
        item["source_id"]: (item["freshness"], item["published_at"], item["revised_at"])
        for item in items
    } == {
        "2609.04410": ("newly_published", "2026-09-04T04:00:00Z", None),
        "2609.03203": ("newly_published", "2026-09", None),
        "2609.22212": ("newly_published", "2026-09-22T04:00:00Z", None),
    }


def test_two_versions_in_one_snapshot_read_the_same_in_any_order() -> None:
    # As records 23638189 and 23646908 of one deposit did on 2026-10-25. The ids here
    # are not real, so the committed version map says nothing about them.
    first = _zenodo(99000001, 99000000, "2026-12-03T00:00:00Z")
    second = _zenodo(99000005, 99000000, "2026-12-04T00:00:00Z")
    forward = _only_entry({"2026-12-05": [first, second]})
    assert forward == _only_entry({"2026-12-05": [second, first]})
    entry, _ = forward
    assert entry["source_id"] == "99000005"
    # The second is a later version, although the two ids are close.
    assert (entry["freshness"], entry["published_at"], entry["revised_at"]) == (
        "updated",
        "2026-12-03T00:00:00Z",
        "2026-12-04T00:00:00Z",
    )


def test_a_later_version_keeps_the_date_of_the_first_one() -> None:
    # PlantMetBench: Crossref listed version 1 in October and version 2 in December.
    payload = build_topic_radar(
        _NO_BENCHMARKS,
        _history(
            {
                "2026-10-28": [_doi("10.26434/chemrxiv.15011165/v1", "2026-10-27T00:00:00Z")],
                "2026-12-09": [_doi("10.26434/chemrxiv.15011165/v2", "2026-12-08T00:00:00Z")],
            }
        ),
        catalog_anchors={},
        directions=["agentic-coding"],
        terms=["harness"],
    )
    [entry] = payload["radar_term_matches"]["items"]
    assert entry["source_id"].endswith("/v2")
    assert (entry["freshness"], entry["published_at"], entry["revised_at"]) == (
        "updated",
        "2026-10-27T00:00:00Z",
        "2026-12-08T00:00:00Z",
    )


@pytest.mark.parametrize(
    ("first", "again", "revised"),
    [
        # 10.1145/3859880: the accepted manuscript, then the article in its issue.
        ({"source": "Crossref"}, {"source": "Crossref"}, False),
        # 10.1142/s2010135x26200018: typeset, with another case in the title.
        ({"source": "Crossref"}, {"source": "Crossref", "title": "An Agent Harness"}, False),
        (
            {"source": "OpenAlex", "updated_at": None},
            {"source": "OpenAlex", "updated_at": None},
            False,
        ),
        # LangChain's feed gave its old posts the day the site was published again.
        ({"source": "First-party feed"}, {"source": "First-party feed"}, False),
        # NVIDIA's gives the time of a change beside the publication date.
        (
            {"source": "First-party feed"},
            {"source": "First-party feed", "published_at": "2026-11-06T00:00:00Z"},
            True,
        ),
        # W7167687123: OpenAlex linked the dataset, and a month later its version 4.
        (
            {"source": "OpenAlex", "updated_at": None},
            {
                "source": "OpenAlex",
                "updated_at": None,
                "artifact_urls": ["https://doi.org/10.17632/r43v452t29.4"],
            },
            True,
        ),
    ],
    ids=["crossref", "typeset", "openalex", "feed", "feed-update-time", "doi-version"],
)
def test_a_moved_publication_date_is_no_revision(first: dict, again: dict, revised: bool) -> None:
    row = {**_doi("10.17632/r43v452t29", "2026-11-06T00:00:00Z"), "title": "An agent harness"}
    later = {**row, "published_at": "2026-12-18T00:00:00Z", "updated_at": "2026-12-18T00:00:00Z"}
    entry, guid = _only_entry({"2026-11-28": [{**row, **first}]})
    seen_again, new_guid = _only_entry(
        {"2026-11-28": [{**row, **first}], "2026-12-19": [{**later, **again}]}
    )
    assert entry["freshness"] != "updated"
    assert (seen_again["freshness"] == "updated", new_guid != guid) == (revised, revised)


def _datacite(record: int, concept: int, registered: str) -> dict:
    return {
        **_zenodo(record, concept, registered),
        "source": "DataCite",
        "source_id": f"10.5281/zenodo.{record}",
        "event_kind": "released",
        "published_basis": None,
    }


def test_a_new_version_has_the_time_of_its_change_not_the_date_of_publication() -> None:
    # 23112227: published on October 3 in its depositor's time zone.
    item = _zenodo(99000500, 99000000, "2026-12-03T00:00:00Z")
    item["updated_at"] = "2026-12-02T23:17:29Z"
    entry, _ = _only_entry({"2026-12-03": [item]})
    assert (entry["freshness"], entry["revised_at"]) == ("updated", "2026-12-02T23:17:29Z")


@pytest.mark.parametrize("sources", [(_zenodo, _datacite), (_datacite, _zenodo)])
def test_the_same_version_from_another_source_is_no_revision(sources) -> None:
    # Deposit 25024889: Zenodo listed a version, and DataCite registered it later.
    earlier, later = sources
    first = earlier(99000500, 99000000, "2026-12-03T00:00:00Z")
    again = later(99000500, 99000000, "2026-12-07T10:00:00Z")
    entry, guid = _only_entry({"2026-12-03": [first]})
    seen_again, same_guid = _only_entry({"2026-12-03": [first], "2026-12-07": [again]})
    assert (seen_again["revised_at"], same_guid) == (entry["revised_at"], guid)
    # Only a version with a higher number is one.
    newer = _datacite(99000900, 99000000, "2026-12-09T10:00:00Z")
    revised, new_guid = _only_entry(
        {"2026-12-03": [first], "2026-12-07": [again], "2026-12-09": [newer]}
    )
    assert (revised["freshness"], revised["revised_at"]) == ("updated", "2026-12-09T10:00:00Z")
    assert revised["revised_basis"] == "doi_registration"
    assert new_guid != guid


def test_the_registration_of_a_doi_is_not_shown_as_the_time_of_a_change() -> None:
    # 25145229, a second version that only DataCite listed.
    row = _datacite(99000500, 99000000, "2026-12-12T10:00:00Z")
    entry, guid = _only_entry({"2026-12-13": [row]})
    assert (entry["freshness"], entry["revised_basis"]) == ("updated", "doi_registration")
    note = radar_date_text(entry, "revised").removeprefix(entry["revised_at"])
    assert "DOI" in note
    # Zenodo's own row of that version does not turn the registration into a change.
    zenodo = _zenodo(99000500, 99000000, "2026-12-11T10:00:00Z")
    later, same_guid = _only_entry({"2026-12-13": [row], "2026-12-14": [zenodo]})
    assert (later["revised_basis"], same_guid) == ("doi_registration", guid)
    # A change that Zenodo dates has no such note.
    direct, _ = _only_entry({"2026-12-13": [zenodo]})
    assert (direct["freshness"], direct["revised_basis"]) == ("updated", "source_date")


@pytest.mark.parametrize(
    "declared",
    [
        "https://zenodo.org/records/99000001",
        "https://zenodo.org/record/99000001/files/data.zip",
        "https://doi.org/10.5281/zenodo.99000005",
        "https://doi.org/10.5281/zenodo.99000000",  # The DOI of all versions.
    ],
)
def test_a_new_version_of_a_deposit_matches_a_link_to_any_version(
    tmp_path: Path, declared: str
) -> None:
    paths, index_payload, _ = _sample_fixture(tmp_path)
    record = index_payload["benchmarks"][0]
    record["source_url"] = declared
    result = build_topic_radar(
        index_payload,
        _history(
            {
                "2026-12-05": [_zenodo(99000001, 99000000, "2026-12-03T00:00:00Z")],
                "2026-12-19": [
                    _zenodo(99000005, 99000000, "2026-12-18T00:00:00Z"),
                    _zenodo(99000010, 99000009, "2026-12-18T00:00:00Z"),
                ],
            }
        ),
        catalog_anchors=_anchors(paths, index_payload),
        directions=["cybersecurity"],
    )
    assert [
        (item["source_id"], item["freshness"], item["matched_catalog_keys"])
        for item in result["radar_updates"]["items"]
    ] == [("99000005", "updated", [record["key"]])]


def test_a_date_that_is_not_the_publication_date_is_not_shown_as_one() -> None:
    created = "2026-12-19T09:30:00Z"
    deposit = {
        "source": "Zenodo",
        "source_id": "24530550",
        "title": "Exploitation deposit",
        "url": "https://zenodo.org/records/24530550",
        "event_kind": "released",
        "published_at": created,
        "published_basis": "created",
        "published_source_value": "2016",
        "updated_at": created,
    }
    payload = build_topic_radar(
        _NO_BENCHMARKS,
        _history({"2026-12-19": [deposit]}),
        catalog_anchors={},
        directions=["cybersecurity"],
        terms=["exploitation"],
    )
    [item] = payload["radar_term_matches"]["items"]
    assert (item["freshness"], item["published_at"]) == ("date_unverified", None)
    assert created not in render_topic_radar_rss(payload)


def test_an_unchanged_sighting_is_not_recent_activity() -> None:
    post = {
        "source": "First-party feed",
        "source_id": "sakana-security",
        "title": "Introducing Sakana AI's Security Research Group",
        "url": "https://sakana.ai/security/",
        "event_kind": "released",
        "published_at": "2026-11-19T00:00:00Z",
    }
    history = _history({"2026-11-20": [post], "2026-11-21": [post], "2026-12-21": []})

    def total(days: int) -> int:
        payload = build_topic_radar(
            _NO_BENCHMARKS,
            history,
            catalog_anchors={},
            directions=["cybersecurity"],
            terms=["security"],
            days=days,
        )
        return payload["radar_term_matches"]["total_matching"]

    assert total(31) == 0  # 31 dates open on 2026-11-21.
    assert total(32) == 1
    assert total(10**9) == 1


def test_radar_update_matches_a_dataset_only_the_detail_shard_declares(tmp_path: Path) -> None:
    paths, index_payload, snapshots = _sample_fixture(tmp_path)
    snapshots[-1]["evidence_items"].append(
        {
            **snapshots[-1]["evidence_items"][0],
            "source": "Hugging Face",
            "source_id": "Example/PatchBench",
            "title": "PatchBench",
            "summary": "",
            "url": "https://huggingface.co/datasets/Example/PatchBench",
        }
    )
    (paths.snapshots / "2026-12-20.json").write_text(json.dumps(snapshots[-1]), encoding="utf-8")

    result = QueryService(paths).topic_radar(directions=["cybersecurity"])

    by_id = {item["source_id"]: item for item in result["radar_updates"]["items"]}
    assert by_id["Example/PatchBench"]["matched_catalog_keys"] == ["model-reports:patchbench"]


def test_radar_update_matches_a_repository_only_the_attention_signals_name(tmp_path: Path) -> None:
    paths, index_payload, _ = _sample_fixture(tmp_path)
    snapshot_path = paths.snapshots / "2026-12-20.json"
    snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
    repository = {
        "source": "GitHub",
        "source_id": "Example/Undated-Sec",
        "title": "undated-sec",
        "url": "https://github.com/Example/Undated-Sec",
        "event_kind": "updated",
        "published_at": "2026-12-01T00:00:00Z",
        "updated_at": "2026-12-20T00:00:00Z",
    }
    snapshot["evidence_items"].append({**snapshot["evidence_items"][0], **repository})
    snapshot_path.write_text(json.dumps(snapshot), encoding="utf-8")

    def matched() -> list[list[str]]:
        items = QueryService(paths).topic_radar(directions=["cybersecurity"])["radar_updates"]
        return [i["matched_catalog_keys"] for i in items["items"] if i["title"] == "undated-sec"]

    assert matched() == []
    key = "model-reports:undated_sec"
    record = next(row for row in index_payload["benchmarks"] if row["key"] == key)
    record["attention_signals"] = {"repository": "gh:example/other,gh:example/undated-sec"}
    paths.index.write_text(json.dumps(index_payload), encoding="utf-8")
    assert matched() == [[key]]

    # AIME 2024: the signals count the stars of a harness that runs the benchmark,
    # and the review found no repository of its own.
    record["attention_signals"]["join"] = "llm_stats_id"
    paths.index.write_text(json.dumps(index_payload), encoding="utf-8")
    assert matched() == []
    record["attention_signals"]["join"] = "claire_record_id"
    record["repo_resolution_status"] = "not_found"
    paths.index.write_text(json.dumps(index_payload), encoding="utf-8")
    assert matched() == []


@pytest.mark.parametrize("kind", ["benchmark_source", "harness_only", "monorepo_subdir"])
def test_a_harness_or_monorepo_identifies_no_benchmark(tmp_path: Path, kind: str) -> None:
    paths, index_payload, _ = _sample_fixture(tmp_path)
    reviewed, other = index_payload["benchmarks"][:2]
    reviewed.update(repo_kind=kind, repo_resolution_status="resolved")
    # The other record gets the same repository from an unreviewed source.
    other["attention_signals"] = {"repository": "gh:openai/simple-evals", "join": "artifact:hf:a/b"}
    shard_path = paths.shards / f"{reviewed['slug']}.json"
    shard = json.loads(shard_path.read_text(encoding="utf-8"))
    link = "https://github.com/openai/simple-evals"
    paper = "https://arxiv.org/abs/2411.04368"
    shard["record"]["artifacts"] = [{"kind": "repo", "url": link}, {"kind": "paper", "url": paper}]
    shard_path.write_text(json.dumps(shard), encoding="utf-8")

    anchors = _anchors(paths, index_payload)
    assert "arxiv:2411.04368" in anchors[reviewed["key"]]
    own = {"gh:openai/simple-evals", "page:github.com/openai/simple-evals"}
    found = own & (anchors[reviewed["key"]] | anchors[other["key"]])
    assert found == (own if kind == "benchmark_source" else set())


@pytest.mark.parametrize(
    ("source", "observed", "declared"),
    [
        (  # VideoArgus: OpenAlex links the paper only by arXiv's DOI.
            "OpenAlex",
            "https://doi.org/10.48550/arxiv.2608.05485",
            "https://arxiv.org/abs/2608.05485v2",
        ),
        (  # CyberStrike: the benchmark is published on a page of its own.
            "Agent Studies",
            "https://www.turing.com/blog/cyberstrike-cybersecurity-benchmark-ai-agents/",
            "https://turing.com/blog/cyberstrike-cybersecurity-benchmark-ai-agents",
        ),
    ],
)
def test_radar_update_matches_the_same_paper_or_page(
    tmp_path: Path, source: str, observed: str, declared: str
) -> None:
    paths, index_payload, _ = _sample_fixture(tmp_path)
    record = index_payload["benchmarks"][0]
    record["source_url"] = declared
    items = [
        {**_paper(source, name, "2026-12-20T00:00:00Z"), "url": url, "artifact_urls": links}
        for name, url, links in (
            ("same", observed, []),
            # A page that the record only links is not its own.
            ("links-it", "https://example.org/other", [observed.replace("doi.org", "x.org")]),
        )
    ]
    result = build_topic_radar(
        index_payload,
        _history({"2026-12-20": items}),
        catalog_anchors=_anchors(paths, index_payload),
        directions=["cybersecurity"],
    )
    assert [
        (item["source_id"], item["matched_catalog_keys"])
        for item in result["radar_updates"]["items"]
    ] == [("same", [record["key"]])]


def test_a_doi_names_the_same_paper_in_any_case_and_from_any_source(tmp_path: Path) -> None:
    # C-CyberBattleSim: Crossref writes the DOI in lower case, and Semantic Scholar
    # links it from a page of its own.
    paths, index_payload, _ = _sample_fixture(tmp_path)
    record = index_payload["benchmarks"][0]
    record["source_url"] = "https://doi.org/10.1109/RAID67961.2025.00029"
    on_scholar = {
        **_paper("Semantic Scholar", "scholar", "2026-12-20T00:00:00Z"),
        "artifact_urls": ["https://doi.org/10.1109/raid67961.2025.00029"],
    }
    items = [
        _doi("10.1109/raid67961.2025.00029", "2026-12-20T00:00:00Z"),
        _doi("10.1109/raid67961.2025.00030", "2026-12-20T00:00:00Z"),
        on_scholar,
    ]
    result = build_topic_radar(
        index_payload,
        _history({"2026-12-20": items}),
        catalog_anchors=_anchors(paths, index_payload),
        directions=["cybersecurity"],
    )
    assert {
        item["source_id"]: item["matched_catalog_keys"] for item in result["radar_updates"]["items"]
    } == {"10.1109/raid67961.2025.00029": [record["key"]], "scholar": [record["key"]]}


def test_every_key_of_a_watch_can_be_traced(tmp_path: Path) -> None:
    # A watch names a Zenodo deposit by one key, which search has per version.
    paths, _, snapshots = _sample_fixture(tmp_path)
    for snapshot, record in zip(snapshots, (99000001, 99000500), strict=True):
        deposit = _zenodo(record, 99000000, f"{snapshot['date']}T00:00:00Z")
        snapshot["evidence_items"].append({**snapshot["evidence_items"][0], **deposit})
        path = paths.snapshots / f"{snapshot['date']}.json"
        path.write_text(json.dumps(snapshot), encoding="utf-8")

    service = QueryService(paths)
    result = service.topic_radar(directions=["cybersecurity"], terms=["harness", "vulnerability"])
    entries = [
        entry
        for section in ("catalog", "radar_updates", "radar_term_matches")
        for entry in result[section]["items"]
    ]
    traced = {entry["key"]: service.trace(entry["key"]) for entry in entries}
    assert {trace["status"] for trace in traced.values()} == {"present"}
    stages = traced["radar:zenodo-deposit:99000000"]["stages"]
    assert "99000500" in {(stage["output"] or {}).get("source_id") for stage in stages}
    # No other record stands in for a deposit that does not exist.
    for unknown in ("radar:zenodo-deposit:98000000", "radar:None", "radar:"):
        assert service.trace(unknown)["status"] == "missing"


def test_a_folder_of_a_repository_matches_only_as_that_page(tmp_path: Path) -> None:
    # Agent Studies gives SecRespond's folder in a repository for other things too.
    paths, index_payload, _ = _sample_fixture(tmp_path)
    record = index_payload["benchmarks"][0]
    folder = "https://github.com/Alibaba-NLP/qqr/tree/main/data/secrespond"
    shard_path = paths.shards / f"{record['slug']}.json"
    shard = json.loads(shard_path.read_text(encoding="utf-8"))
    shard["record"]["radar_links"] = [folder]
    shard_path.write_text(json.dumps(shard), encoding="utf-8")
    items = [
        {**_paper("GitHub", name, "2026-12-20T00:00:00Z"), "url": url, "artifact_urls": []}
        for name, url in (("folder", folder), ("Alibaba-NLP/qqr", folder.partition("/tree/")[0]))
    ]
    result = build_topic_radar(
        index_payload,
        _history({"2026-12-20": items}),
        catalog_anchors=_anchors(paths, index_payload),
        directions=["cybersecurity"],
    )
    assert [item["source_id"] for item in result["radar_updates"]["items"]] == ["folder"]


def test_radar_update_matches_the_benchmark_a_reviewer_tied_it_to(tmp_path: Path) -> None:
    # ExploitGym: Agent Studies links the paper, and the registry the repository.
    # CyberBinGym: the registry links the paper, and Agent Studies the repository.
    paths, index_payload, _ = _sample_fixture(tmp_path)
    record = index_payload["benchmarks"][0]
    shard_path = paths.shards / f"{record['slug']}.json"
    shard = json.loads(shard_path.read_text(encoding="utf-8"))
    shard["record"]["radar_keys"] = ["radar:agent studies:cybersecurity-agent-benchmarks:gym"]
    shard["record"]["radar_links"] = ["https://github.com/sunblaze-ucb/gym"]
    shard_path.write_text(json.dumps(shard), encoding="utf-8")
    items = [
        {
            **_paper("Agent Studies", f"{study}:gym", "2026-12-20T00:00:00Z"),
            "url": "https://arxiv.org/pdf/2612.11086",
        }
        for study in ("cybersecurity-agent-benchmarks", "another-study")
    ]
    items.append(
        {
            **_paper("GitHub Organization", "sunblaze-ucb/gym", "2026-12-20T00:00:00Z"),
            "url": "https://github.com/sunblaze-ucb/gym",
            "artifact_urls": [],
        }
    )
    result = build_topic_radar(
        index_payload,
        _history({"2026-12-20": items}),
        catalog_anchors=_anchors(paths, index_payload),
        directions=["cybersecurity"],
    )
    assert {
        item["source_id"]: item["matched_catalog_keys"] for item in result["radar_updates"]["items"]
    } == {
        "cybersecurity-agent-benchmarks:gym": [record["key"]],
        "sunblaze-ucb/gym": [record["key"]],
    }


def test_every_match_is_retrievable_past_two_hundred(tmp_path: Path) -> None:
    paths, index_payload, snapshots = _sample_fixture(tmp_path)
    template = snapshots[-1]["evidence_items"][0]
    snapshots[-1]["evidence_items"] = [
        {**template, "source_id": f"2612.{n:05d}", "url": f"https://arxiv.org/abs/2612.{n:05d}"}
        for n in range(250)
    ]
    (paths.snapshots / "2026-12-20.json").write_text(json.dumps(snapshots[-1]), encoding="utf-8")
    service = QueryService(paths)
    query = {"directions": ["cybersecurity"], "terms": ["vulnerability"]}

    first = service.topic_radar(**query)["radar_term_matches"]
    assert first["count"] == len(first["items"]) < first["total_matching"] == 250

    everything = service.topic_radar(**query, limit=250)["radar_term_matches"]
    assert len({item["source_id"] for item in everything["items"]}) == 250


def test_rss_announces_a_record_again_only_when_its_source_changes(tmp_path: Path) -> None:
    paths, index_payload, snapshots = _sample_fixture(tmp_path)
    anchors = _anchors(paths, index_payload)

    def entries(history: list[dict]) -> dict[str, tuple[str, str]]:
        payload = build_topic_radar(
            index_payload,
            history,
            catalog_anchors=anchors,
            directions=["cybersecurity"],
            terms=["vulnerability", "exploitation"],
        )
        root = ET.fromstring(render_topic_radar_rss(payload))
        return {
            item.findtext("link"): (item.findtext("guid"), item.findtext("pubDate"))
            for item in root.findall("./channel/item")
            if item.findtext("guid").startswith("radar:")
        }

    before = entries(snapshots)
    assert len(before) == 4

    # The next day's collection observes the same records, unchanged.
    next_day = {**snapshots[-1], "date": "2026-12-21", "generated_at": "2026-12-21T06:00:00Z"}
    assert entries([*snapshots, next_day]) == before

    # One repository publishes a new revision: only that entry is new.
    repo = "https://github.com/example/legacy-ctf"
    revised = [
        {**item, "updated_at": "2026-12-21T02:00:00Z"} if item["url"] == repo else item
        for item in next_day["evidence_items"]
    ]
    after = entries([*snapshots, {**next_day, "evidence_items": revised}])
    assert {url for url in after if after[url] != before[url]} == {repo}
    assert after[repo][0] != before[repo][0]


def test_a_feed_was_built_when_its_latest_data_was_collected(tmp_path: Path) -> None:
    paths, index_payload, snapshots = _sample_fixture(tmp_path)
    anchors = _anchors(paths, index_payload)
    latest = snapshots[-1]
    repo = "https://github.com/example/legacy-ctf"
    latest["evidence_items"] = [
        {**item, "updated_at": f"{latest['date']}T05:00:00Z"} if item["url"] == repo else item
        for item in latest["evidence_items"]
    ]

    def dates(generated_at: str, history: list[dict]) -> tuple[datetime, datetime]:
        latest["generated_at"] = generated_at
        payload = build_topic_radar(
            index_payload, history, catalog_anchors=anchors, directions=["cybersecurity"]
        )
        channel = ET.fromstring(render_topic_radar_rss(payload)).find("channel")
        built = parsedate_to_datetime(channel.findtext("lastBuildDate"))
        return built, max(parsedate_to_datetime(date.text) for date in channel.iter("pubDate"))

    built, newest = dates(f"{latest['date']}T12:27:00Z", snapshots)
    assert (built.hour, built.minute, newest.hour) == (12, 27, 5)
    # A second collection on the same day is a new build.
    assert dates(f"{latest['date']}T18:00:00Z", snapshots)[0] > built
    # Zenodo and GitHub can give a time some minutes after the collection began.
    assert dates(f"{latest['date']}T04:58:00Z", snapshots)[0] == newest
    # A benchmark released after the last snapshot, or a direction without any.
    for history in (snapshots[:1], []):
        built, newest = dates(latest["generated_at"], history)
        assert built >= newest


def test_learning_the_deposit_of_a_record_announces_nothing_again() -> None:
    # 25025324: DataCite named its deposit only a day after Radar first saw it.
    first = _datacite(99000001, 99000000, "2026-12-09T22:15:19Z")
    unlinked = {key: value for key, value in first.items() if key != "version_of"}
    before, guid = _only_entry({"2026-12-10": [unlinked]})
    after, same_guid = _only_entry({"2026-12-10": [unlinked], "2026-12-11": [first]})
    assert before["key"] != after["key"] == "radar:zenodo-deposit:99000000"
    assert same_guid == guid

    # Nor does it announce a second version again, which had been a record of its own.
    second = _datacite(99000500, 99000000, "2026-12-10T22:15:19Z")
    alone = {key: value for key, value in second.items() if key != "version_of"}
    _, second_guid = _only_entry({"2026-12-11": [alone]})
    joined = {"2026-12-10": [unlinked], "2026-12-11": [alone], "2026-12-12": [first, second]}
    entry, same_guid = _only_entry(joined)
    assert (entry["source_id"], entry["freshness"]) == (second["source_id"], "updated")
    assert same_guid == second_guid != guid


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


def test_a_window_of_n_days_covers_n_dates() -> None:
    as_of = date(2026, 12, 21)
    for released, days, expected in (
        ("2026-11-08", 44, "newly_published"),
        ("2026-11-07", 44, "established"),
        ("2026-12-21", 1, "newly_published"),
    ):
        status = classify_catalog_freshness(
            {"released": released}, as_of_date=as_of, window_days=days
        )
        assert status == expected, (released, days)


def test_exported_rss_is_utf8_whatever_stdout_uses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths, _, snapshots = _sample_fixture(tmp_path)
    latest = snapshots[-1]
    item = next(row for row in latest["evidence_items"] if row["source"] == "arXiv")
    item["title"] = "Évaluation 評価"
    (paths.snapshots / f"{latest['date']}.json").write_text(json.dumps(latest), encoding="utf-8")
    redirected = io.BytesIO()
    monkeypatch.setattr("sys.stdout", io.TextIOWrapper(redirected, encoding="cp1252"))
    code = run_query_cli(
        [
            "watch",
            "run",
            "--direction",
            "cybersecurity",
            "--term",
            "vulnerability",
            "--rss",
            "--data-dir",
            str(tmp_path / "home"),
            "--index",
            str(paths.index),
            "--shards",
            str(paths.shards),
            "--snapshots",
            str(paths.snapshots),
        ]
    )
    assert code == 0
    titles = ET.fromstring(redirected.getvalue()).findall("./channel/item/title")
    assert any(item["title"] in title.text for title in titles)


@pytest.mark.parametrize("encoding", ["cp1252", "cp936", "utf-16", "utf-8"])
def test_a_term_the_code_page_lacks_does_not_stop_the_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, encoding: str
) -> None:
    paths, _, _ = _sample_fixture(tmp_path)
    data = ["--index", str(paths.index), "--shards", str(paths.shards)]
    data += ["--snapshots", str(paths.snapshots)]

    def redirected(*command: str) -> str:
        output = io.BytesIO()
        monkeypatch.setattr("sys.stdout", io.TextIOWrapper(output, encoding=encoding))
        assert run_query_cli([*command, "--data-dir", str(tmp_path / "home")]) == 0
        sys.stdout.flush()
        return output.getvalue().decode("utf-8")

    terms = ["漏洞", "évaluation"]
    setup = ["--direction", "cybersecurity", "--term", terms[0], "--term", terms[1], *data]
    assert (
        json.loads(redirected("watch", "save", "zh", *setup, "--json"))["radar"]["terms"] == terms
    )
    [saved] = json.loads(redirected("watch", "list", "--json"))["radars"]
    assert saved["terms"] == terms
    run = json.loads(redirected("watch", "run", "zh", *data, "--json"))
    assert run["topic"]["terms"] == terms
    found = json.loads(redirected("search", terms[0], *data, "--json"))
    assert found["query"] == terms[0]

    monkeypatch.setattr("sys.stdout", io.TextIOWrapper(io.BytesIO(), encoding=encoding))
    for command in (["save", "zh", *setup], ["list"], ["run", "zh", *data]):
        assert run_query_cli(["watch", *command, "--data-dir", str(tmp_path / "home")]) == 0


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
    assert ran["radar_updates"]["total_matching"] == 1
    assert ran["radar_term_matches"]["total_matching"] == 3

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


@pytest.mark.parametrize(
    "damage",
    [
        "{",
        "[]",
        '{"name": "broken", "directions": ["cybersecurity"]}',
        {"name": "good"},
        {"directions": None},
        {"directions": []},
        {"directions": [None]},
        {"terms": "vulnerability"},
        {"terms": None},
        {"days": None},
        {"days": "7"},
        {"days": 0},
        {"limit": True},
        {"limit": 1.5},
    ],
)
def test_a_damaged_saved_radar_is_named_not_skipped(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], damage: str | dict[str, object]
) -> None:
    store = SavedRadarStore(tmp_path)
    store.save("good", directions=["cybersecurity"])
    whole = store.save("broken", directions=["cybersecurity"], terms=["exploit"])
    assert store.load("broken") == whole
    path = store.root / "broken.json"
    content = damage if isinstance(damage, str) else json.dumps({**whole, **damage})
    path.write_text(content, encoding="utf-8")
    where = ["--data-dir", str(tmp_path)]
    assert run_query_cli(["watch", "list", *where, "--json"]) == 0
    listed = json.loads(capsys.readouterr().out)
    assert [radar["name"] for radar in listed["radars"]] == ["good"]
    assert listed["damaged_files"] == [str(path)]
    assert run_query_cli(["watch", "list", *where]) == 0
    assert str(path) in capsys.readouterr().out
    with pytest.raises(ValueError, match="broken.json"):
        store.load("broken")


def test_write_direction_feeds_is_deterministic_and_valid_rss(tmp_path: Path) -> None:
    paths, index_payload, snapshots = _sample_fixture(tmp_path)
    out_a = tmp_path / "feeds_a"
    out_b = tmp_path / "feeds_b"
    report_a = write_direction_feeds(index_payload, snapshots, out_a, shard_dir=paths.shards)
    report_b = write_direction_feeds(index_payload, snapshots, out_b, shard_dir=paths.shards)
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
        index_payload,
        snapshots,
        catalog_anchors=_anchors(paths, index_payload),
        directions=["cybersecurity"],
        terms=["vulnerability"],
    )
    refined_xml = render_topic_radar_rss(refined)
    ET.fromstring(refined_xml)

    # Only a published feed names its own address: a local export of a refined
    # radar must not send a reader to the feed without its terms.
    self_link = "./channel/{http://www.w3.org/2005/Atom}link"
    published = root.find(self_link)
    assert published is not None
    assert published.get("href").endswith("/feeds/directions/cybersecurity.xml")
    assert ET.fromstring(refined_xml).find(self_link) is None


def test_unclassified_search_finds_the_catalog_records_the_library_lists(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    paths, index_payload, _ = _sample_fixture(tmp_path)
    record = next(row for row in index_payload["benchmarks"] if row["name"] == "LegacyCTF")
    record["library_direction"] = None
    paths.index.write_text(json.dumps(index_payload), encoding="utf-8")
    service = QueryService(paths)

    def kinds(payload: dict) -> list[tuple[str, str]]:
        return [(row["kind"], row["key"]) for row in payload["results"]]

    # The name is also in Radar, whose records have no direction to be missing.
    assert {kind for kind, _ in kinds(service.search("LegacyCTF", scope="all"))} == {
        "catalog",
        "radar",
    }
    expected = [("catalog", record["key"])]
    for scope in ("catalog", "all"):
        assert kinds(service.search("LegacyCTF", scope=scope, direction="unclassified")) == expected
    assert not service.search("LegacyCTF", scope="all", direction="cybersecurity")["results"]

    files = ["--index", str(paths.index), "--shards", str(paths.shards)]
    files += ["--snapshots", str(paths.snapshots)]
    options = ["--scope", "all", "--direction", "unclassified", "--json"]
    assert run_query_cli(["search", "LegacyCTF", *files, *options]) == 0
    assert kinds(json.loads(capsys.readouterr().out)) == expected

    server = create_query_server(service, host="127.0.0.1", port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}/api/v1/search"
        with urllib.request.urlopen(f"{url}?q=LegacyCTF&scope=all&direction=unclassified") as resp:
            assert kinds(json.loads(resp.read())) == expected
    finally:
        server.shutdown()
        server.server_close()


def test_a_direction_cannot_filter_radar_records(tmp_path: Path) -> None:
    paths, _, _ = _sample_fixture(tmp_path)
    with pytest.raises(QueryError) as error:
        QueryService(paths).search("vulnerability", scope="radar", direction="cybersecurity")
    assert error.value.code == "invalid_filter"


def test_a_direction_the_library_does_not_have_is_rejected(tmp_path: Path) -> None:
    paths, index_payload, _ = _sample_fixture(tmp_path)

    def codes() -> set[str]:
        service = QueryService(paths)
        errors = set()
        for call in (
            lambda: service.search("vulnerability", direction="security"),
            lambda: service.topic_radar(directions=["security"]),
        ):
            with pytest.raises(QueryError) as error:
                call()
            errors.add(error.value.code)
        return errors

    assert codes() == {"invalid_direction"}
    # An index without the taxonomy cannot tell, so it says that instead.
    for taxonomy in (None, [], {"categories": []}):
        index_payload["library_taxonomy"] = taxonomy
        paths.index.write_text(json.dumps(index_payload), encoding="utf-8")
        assert codes() == {"invalid_data"}


@pytest.mark.parametrize(
    "value",
    [
        "cybersecurity",
        {},
        {"categories": "cybersecurity"},
        {"categories": [1]},
        {"primary": "cybersecurity", "categories": []},
        {"categories": ["cyber"]},
    ],
)
def test_a_malformed_direction_is_an_error_not_an_unclassified_record(
    tmp_path: Path, value: object
) -> None:
    paths, index_payload, _ = _sample_fixture(tmp_path)
    index_payload["benchmarks"][0]["library_direction"] = value
    paths.index.write_text(json.dumps(index_payload), encoding="utf-8")
    for direction in ("cybersecurity", "unclassified"):
        with pytest.raises(QueryError) as error:
            QueryService(paths).search("benchmark", direction=direction)
        assert error.value.code == "invalid_data"


def test_a_detail_shard_of_another_benchmark_is_rejected(tmp_path: Path) -> None:
    paths, index_payload, _ = _sample_fixture(tmp_path)
    key = next(iter(_anchors(paths, index_payload)))
    record = next(row for row in index_payload["benchmarks"] if row["key"] == key)
    shard_path = paths.shards / f"{record['slug']}.json"
    shard = json.loads(shard_path.read_text(encoding="utf-8"))
    shard["record"]["key"] = "another:benchmark"
    shard_path.write_text(json.dumps(shard), encoding="utf-8")
    with pytest.raises(QueryError) as error:
        QueryService(paths).topic_radar(directions=["cybersecurity"])
    assert error.value.code == "invalid_data"
