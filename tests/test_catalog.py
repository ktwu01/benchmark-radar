"""Tests for the external catalog normalizer.

The assertions here are deliberately about invariants rather than about field
values. Three of them (`comparable_group` always null, `display_scale` always
null, provenance always empty for llm-stats) are the properties the site is
allowed to rely on when it refuses to rank across sources, refuses to draw a
percentage bar, and renders "not established" instead of a guess. If one of
those ever becomes merely usually true, the honesty rules downstream become
advisory, so they are pinned here at 100%.
"""

from pathlib import Path

import pytest
import yaml

from benchmark_radar.catalog import (
    CatalogError,
    assign_slugs,
    https_url,
    normalize_snapshot,
    record_key,
    slugify,
    write_catalog,
)
from benchmark_radar.leaderboard_snapshots import (
    DEFAULT_SNAPSHOTS_PATH,
    LeaderboardSnapshotError,
    load_snapshots,
)

LLM_STATS_SNAPSHOT_ID = "llm_stats_2026-08-17"

# Known defects in the 2026-08-17 crawl, asserted rather than tolerated so a
# future recrawl that silently changes them fails loudly.
ZERO_OBSERVATION_KEYS = {
    "llm-stats:community:07c9946d-dcf0-4977-a640-a6b1356b4f0b",
    "llm-stats:community:2256e9c9-b256-4444-b639-7cc3b1855d96",
    "llm-stats:community:5f95f778-c521-43fa-b80e-6a55465601e3",
    "llm-stats:community:64d67847-06bd-423a-923c-c2acfab82281",
    "llm-stats:community:ed90e889-4678-4fbd-98ab-0e654f4bf35e",
    "llm-stats:community:fd462fc2-283c-4967-bd7d-b39d7c661807",
    "llm-stats:cvtg-2k",
    "llm-stats:longtext-bench",
}
CONTRADICTED_KEYS = {"llm-stats:frontier-swe-impl", "llm-stats:vending-bench-2"}


@pytest.fixture(scope="module")
def normalized() -> dict:
    snapshots = load_snapshots(DEFAULT_SNAPSHOTS_PATH)
    snapshot = next(item for item in snapshots["snapshots"] if item["id"] == LLM_STATS_SNAPSHOT_ID)
    return normalize_snapshot(snapshot)


def test_counts_match_the_declared_snapshot(normalized: dict) -> None:
    assert len(normalized["source_records"]) == 687
    assert len(normalized["score_series"]) == 687
    assert len(normalized["score_observations"]) == 5544


def test_search_index_carries_semantic_source_fields_without_inference(normalized: dict) -> None:
    # Regression: the first CLI search index omitted all descriptive source
    # fields, so non-name queries had nothing meaningful to match.
    from benchmark_radar.catalog import build_benchmark_index

    index = build_benchmark_index(normalized["source_records"])

    assert index
    for row in index:
        assert isinstance(row["description"], str)
        assert isinstance(row["categories"], list)
        assert isinstance(row["languages"], list)


def test_index_model_filter_evidence_is_scoped_to_its_source_record(normalized: dict) -> None:
    from benchmark_radar.catalog import build_benchmark_index

    observations = normalized["score_observations"]
    index = build_benchmark_index(normalized["source_records"], observations=observations)
    by_key = {record["key"]: record for record in index}
    for key, record in by_key.items():
        source_rows = [row for row in observations if row["key"] == key]
        assert {model["name"] for model in record["scored_models"]} == {
            row["model_name"] for row in source_rows
        }
        assert all(
            model["date_precision"] == "model_announcement" for model in record["scored_models"]
        )


def test_obs_id_is_unique(normalized: dict) -> None:
    """Without this a rerun silently duplicates every score row."""
    obs_ids = [row["obs_id"] for row in normalized["score_observations"]]
    assert len(set(obs_ids)) == len(obs_ids)
    assert normalized["validation"]["obs_id_unique"] is True


def test_no_observation_carries_a_comparability_class(normalized: dict) -> None:
    """Null never joins to null, so nothing here can be ranked or trended."""
    assert all(row["comparable_group"] is None for row in normalized["score_observations"])
    assert normalized["validation"]["comparable_group_null_fraction"] == 1.0


def test_no_series_offers_a_display_scale(normalized: dict) -> None:
    """vending-bench-2 declares max 1.0 and carries 8017.59; no bar is drawable."""
    assert all(row["display_scale"] is None for row in normalized["score_series"])
    assert normalized["validation"]["display_scale_null_fraction"] == 1.0


def test_llm_stats_records_claim_no_provenance(normalized: dict) -> None:
    """The API has no author, paper, licence or size field. Empty is the answer."""
    for record in normalized["source_records"]:
        assert record["publisher"] is None
        assert record["artifacts"] == []
        assert record["sizes"] == []
        assert record["openness"]["status"] == "unknown"
        assert record["openness"]["code_license"] is None
        assert record["openness"]["data_license"] is None
        assert record["released"] is None
    assert normalized["validation"]["empty_provenance_fraction"] == 1.0


def test_observations_carry_the_models_own_announcement_date(normalized: dict) -> None:
    """announcement_date is present on effectively every score row (5544/5544 in
    the checked-in snapshot), and it was previously discarded into
    reported_date: None across the whole normalizer -- a bug, not the honest
    absence AUDIT.md documented for shots/harness/tool-access/attempts. It is
    now read through, tagged with date_precision so nothing downstream can
    mistake it for the date the score was measured.
    """
    dated = [row for row in normalized["score_observations"] if row["reported_date"]]
    assert len(dated) / len(normalized["score_observations"]) > 0.99
    assert all(row["date_precision"] == "model_announcement" for row in dated)


def test_metric_stays_unknown_but_llm_stats_direction_is_normalized(normalized: dict) -> None:
    for row in normalized["score_series"]:
        assert row["metric"] is None
        assert row["direction"] == "higher_is_better"
        assert row["direction_basis"] == "source_rank_descending"
        assert row["bounds"]["basis"] == "aggregator_declared"


def test_verified_column_is_dropped(normalized: dict) -> None:
    """It is False on all 5544 rows, so carrying it implies a distinction."""
    assert all("verified" not in row for row in normalized["score_observations"])


def test_reported_by_split_matches_the_source(normalized: dict) -> None:
    assert normalized["validation"]["reported_by_distribution"] == {
        "self_reported": 5410,
        "third_party": 134,
    }


def test_slugs_are_filename_safe_and_unique(normalized: dict) -> None:
    slugs = [record["slug"] for record in normalized["source_records"]]
    assert len(set(slugs)) == len(slugs)
    for slug in slugs:
        assert ":" not in slug
        assert "/" not in slug
        assert slug == slug.lower()
        assert slug.strip("-") == slug


def test_assign_slugs_disambiguates_without_colliding_with_a_natural_slug() -> None:
    """A "-N" suffix must not land on a slug another key already owns.

    "vending bench" and "vending:bench" both slugify to "vending-bench", so the
    second needs a suffix -- but "vending-bench-2" is itself a real key whose
    natural slug is already "vending-bench-2". Appending "-2" blindly would give
    two records the same shard filename, dropping one and tripping the query
    index's uniqueness guard.
    """
    slugs = assign_slugs(["vending bench", "vending-bench-2", "vending:bench"])
    assert len(set(slugs.values())) == len(slugs)


def test_community_uuid_keys_survive_slugging(normalized: dict) -> None:
    """Colon-bearing ids are exactly what a naive filename scheme breaks on."""
    record = next(
        item
        for item in normalized["source_records"]
        if item["key"] == "llm-stats:community:07c9946d-dcf0-4977-a640-a6b1356b4f0b"
    )
    assert record["slug"] == "llm-stats-community-07c9946d-dcf0-4977-a640-a6b1356b4f0b"


def test_known_zero_score_benchmarks_are_kept_not_dropped(normalized: dict) -> None:
    """Counted, not dropped, is the whole point of the external key."""
    keys = {record["key"] for record in normalized["source_records"]}
    assert ZERO_OBSERVATION_KEYS <= keys
    assert set(normalized["validation"]["benchmarks_with_zero_observations"]) == (
        ZERO_OBSERVATION_KEYS
    )


def test_max_score_contradiction_is_recorded_as_fact(normalized: dict) -> None:
    contradicted = {
        row["key"] for row in normalized["score_series"] if row["max_score_contradicted"]
    }
    assert contradicted == CONTRADICTED_KEYS
    assert normalized["validation"]["max_score_contradicted_row_count"] == 5


def test_contradicted_values_are_not_rescaled(normalized: dict) -> None:
    """A declared max of 1.0 does not license rewriting an 8017.59 observation."""
    values = [
        row["value"]
        for row in normalized["score_observations"]
        if row["key"] == "llm-stats:vending-bench-2"
    ]
    assert max(values) == pytest.approx(8017.59)


def test_no_max_score_trustworthy_judgement_is_emitted(normalized: dict) -> None:
    """Mechanically checkable facts only; "obviously a placeholder" is an opinion."""
    for row in normalized["score_series"]:
        assert "max_score_trustworthy" not in row


def test_the_sources_rank_orders_its_own_values(normalized: dict) -> None:
    """The premise of the crawled chart's x axis.

    A crawled row has no evaluation date, so its figure plots rank instead of
    time. That axis only means what its label says if the source's rank really
    is an ordering of the values the source published. In this snapshot it is,
    in all 679 scored series, with no exception. A recrawl that breaks it makes
    the chart rise where the source fell, so it fails here rather than shipping.
    """
    by_series: dict[str, list[dict]] = {}
    for row in normalized["score_observations"]:
        by_series.setdefault(row["series_id"], []).append(row)

    assert by_series
    for rows in by_series.values():
        ranked = sorted(rows, key=lambda row: row["rank_in_source_response"])
        values = [row["value"] for row in ranked]
        assert values == sorted(values, reverse=True)


def test_every_recorded_score_can_be_drawn_as_a_point(normalized: dict) -> None:
    """A point needs a position, and a position needs a number.

    The site draws every crawled score rather than tabulating it, so a row whose
    raw value did not parse would be in the table and absent from the chart. In
    this snapshot no such row exists: all 5,544 observations parsed. The
    renderer still filters for a finite number -- an unparsed value has no
    honest position -- but that filter is a guard here, not a working part.
    """
    values = [row["value"] for row in normalized["score_observations"]]
    assert values
    assert all(isinstance(value, (int, float)) for value in values)
    assert all(row["value_kind"] == "number" for row in normalized["score_observations"])


def test_output_is_byte_identical_across_runs(normalized: dict, tmp_path: Path) -> None:
    first = write_catalog(normalized, tmp_path / "a")
    second = write_catalog(_normalize_llm_stats_again(), tmp_path / "b")
    for name, path in first.items():
        assert path.read_bytes() == second[name].read_bytes()


def _normalize_llm_stats_again() -> dict:
    snapshots = load_snapshots(DEFAULT_SNAPSHOTS_PATH)
    snapshot = next(item for item in snapshots["snapshots"] if item["id"] == LLM_STATS_SNAPSHOT_ID)
    return normalize_snapshot(snapshot)


def test_slugify_rejects_a_key_with_nothing_usable() -> None:
    with pytest.raises(CatalogError):
        slugify(":::")


def write_registry(tmp_path: Path, rows: int) -> Path:
    """A minimal snapshot registry whose declared count can be made to drift."""
    directory = tmp_path / "files"
    directory.mkdir()
    csv_path = directory / "bench.csv"
    lines = ["benchmark_id,name"] + [f"b{index},Bench {index}" for index in range(rows)]
    csv_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    registry = tmp_path / "leaderboard_snapshots.yml"
    registry.write_text(
        yaml.safe_dump(
            {
                "schema_version": 1,
                "snapshots": [
                    {
                        "id": "test",
                        "source": "Test",
                        "source_url": "https://example.invalid/",
                        "crawled_at": "2026-08-17T00:00:00+00:00",
                        "benchmark_file": "files/bench.csv",
                        "benchmark_count": 3,
                        "score_series_policy": "preserve_empty",
                        "columns": {"benchmark_id": "benchmark_id", "benchmark_name": "name"},
                    }
                ],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    return registry


def test_loader_accepts_a_file_matching_its_declaration(tmp_path: Path) -> None:
    loaded = load_snapshots(write_registry(tmp_path, rows=3))
    assert len(loaded["snapshots"][0]["benchmark_rows"]) == 3


def _rewrite_registry(tmp_path: Path, change) -> Path:
    registry = write_registry(tmp_path, rows=3)
    document = yaml.safe_load(registry.read_text(encoding="utf-8"))
    change(document["snapshots"][0])
    registry.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")
    return registry


def test_loader_requires_a_score_series_policy(tmp_path: Path) -> None:
    registry = _rewrite_registry(tmp_path, lambda snapshot: snapshot.pop("score_series_policy"))

    with pytest.raises(LeaderboardSnapshotError, match="score_series_policy"):
        load_snapshots(registry)


def test_loader_rejects_an_unknown_score_series_policy(tmp_path: Path) -> None:
    registry = _rewrite_registry(
        tmp_path, lambda snapshot: snapshot.__setitem__("score_series_policy", "source_specific")
    )

    with pytest.raises(LeaderboardSnapshotError, match="score_series_policy"):
        load_snapshots(registry)


def test_loader_rejects_an_unknown_catalog_adapter(tmp_path: Path) -> None:
    registry = _rewrite_registry(
        tmp_path, lambda snapshot: snapshot.__setitem__("catalog_adapter", "test_only")
    )

    with pytest.raises(LeaderboardSnapshotError, match="catalog_adapter"):
        load_snapshots(registry)


def _synthetic_snapshot(policy: str) -> dict:
    return {
        "id": LLM_STATS_SNAPSHOT_ID,
        "crawled_at": "2026-08-17T00:00:00+00:00",
        "score_series_policy": policy,
        "catalog_adapter": "identity",
        "adapter_options": {},
        "benchmark_rows": [{"benchmark_id": "empty", "name": "Empty Bench"}],
        "score_rows": [],
    }


def test_observed_only_policy_omits_an_empty_series_for_any_source() -> None:
    normalized = normalize_snapshot(_synthetic_snapshot("observed_only"))

    assert len(normalized["source_records"]) == 1
    assert normalized["score_series"] == []


def test_preserve_empty_policy_retains_an_empty_series_for_any_source() -> None:
    normalized = normalize_snapshot(_synthetic_snapshot("preserve_empty"))

    assert len(normalized["score_series"]) == 1
    assert normalized["score_series"][0]["observation_count"] == 0


def test_common_normalizer_consumes_adapter_normalized_dates_and_metadata() -> None:
    snapshot = _synthetic_snapshot("observed_only")
    snapshot["benchmark_rows"][0].update(
        {
            "released": "2026-01-02",
            "released_basis": "first_public",
            "released_source_url": "https://example.org/launch",
            "publication_dates": [
                {
                    "date": "2026-01-09",
                    "basis": "paper_first_version",
                    "source_url": "https://arxiv.org/abs/2601.00001",
                }
            ],
            "extra_json": '{"private": "kept"}',
        }
    )

    [record] = normalize_snapshot(snapshot)["source_records"]

    assert record["released_reference"] == {
        "source_key": "llm-stats:empty",
        "source_url": "https://example.org/launch",
        "basis": "first_public",
    }
    assert record["publication_dates"] == [
        {
            "date": "2026-01-09",
            "basis": "paper_first_version",
            "source_url": "https://arxiv.org/abs/2601.00001",
        }
    ]
    assert record["source_metadata"] == {"llm_stats": {"private": "kept"}}


def test_common_normalizer_rejects_an_invalid_normalized_date_basis() -> None:
    snapshot = _synthetic_snapshot("observed_only")
    snapshot["benchmark_rows"][0].update(
        {
            "released": "2026-01-02",
            "released_basis": "source_specific",
            "released_source_url": "https://example.org/launch",
        }
    )

    with pytest.raises(CatalogError, match="released_basis"):
        normalize_snapshot(snapshot)


@pytest.mark.parametrize(
    ("field", "value", "error"),
    [
        ("released", "2026-02-30", "released"),
        (
            "publication_dates",
            [
                {
                    "date": "not-a-date",
                    "basis": "paper_first_version",
                    "source_url": "https://arxiv.org/abs/2601.00001",
                }
            ],
            "publication_dates\\[0\\].date",
        ),
    ],
)
def test_common_normalizer_rejects_invalid_normalized_dates(field, value, error) -> None:
    snapshot = _synthetic_snapshot("observed_only")
    snapshot["benchmark_rows"][0].update(
        {
            "released": "2026-01-02",
            "released_basis": "first_public",
            "released_source_url": "https://example.org/launch",
            field: value,
        }
    )

    with pytest.raises(CatalogError, match=error):
        normalize_snapshot(snapshot)


def test_loader_rejects_a_file_whose_row_count_drifted(tmp_path: Path) -> None:
    """A truncated copy would otherwise look identical to a complete snapshot."""
    with pytest.raises(LeaderboardSnapshotError, match="registry declares 3"):
        load_snapshots(write_registry(tmp_path, rows=2))


def test_loader_rejects_a_file_whose_declared_hash_drifted(tmp_path: Path) -> None:
    """A same-length edit must not pass merely because its row count is stable."""
    registry = write_registry(tmp_path, rows=3)
    document = yaml.safe_load(registry.read_text(encoding="utf-8"))
    document["snapshots"][0]["benchmark_sha256"] = "0" * 64
    registry.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")

    with pytest.raises(LeaderboardSnapshotError, match="SHA-256 mismatch"):
        load_snapshots(registry)


def test_opencompass_normalizes_and_cleans_licences() -> None:
    """NOASSERTION is the absence of an identification, not a licence."""
    from benchmark_radar.catalog_opencompass import normalize_opencompass

    result = normalize_opencompass()
    assert result["validation"]["source_record_count"] == 461
    for record in result["source_records"]:
        assert record["openness"]["status"] in {"open", "restricted", "unknown"}
        assert record["openness"]["code_license"] != "NOASSERTION"
        assert record["openness"]["data_license"] != "NOASSERTION"
        # A stringified list would make '["mit"]' and 'MIT' two licences.
        for field in ("code_license", "data_license"):
            value = record["openness"][field]
            assert value is None or not value.startswith("[")
    assert result["validation"]["license_file_present_unparsed"] == 32


def test_opencompass_publisher_is_labelled_as_the_hub_publisher() -> None:
    """publishOrg is who posted the card, often not who made the benchmark."""
    from benchmark_radar.catalog_opencompass import normalize_opencompass

    for record in normalize_opencompass()["source_records"]:
        if record["publisher"]:
            assert record["publisher"]["role"] == "hub_publisher"


def test_opencompass_card_metadata_survives_round2_enrichment() -> None:
    """Round 2 enriches the card crawl; it must not replace its search text."""
    from benchmark_radar.catalog_opencompass import normalize_opencompass

    result = normalize_opencompass()
    records = {record["name"]: record for record in result["source_records"]}

    assert result["validation"]["with_description"] == 458
    assert result["validation"]["with_categories"] == 461
    assert result["validation"]["with_modality"] == 138
    climate = records["ClimateViz"]
    assert "scientific fact-checking" in climate["description"]["en"]
    assert "Multimodal" in climate["categories"]
    assert "Fact-Checking" in climate["categories"]
    assert climate["modality"] == "multimodal"
    provenance = climate["provenance"]
    assert provenance["crawl_bundle"] == "OpenCompassHub_Round2_Public_Evidence_2026-08-18"
    assert provenance["inputs"]["catalog_snapshot"] == {
        "id": "opencompass_hub_2026-08-17",
        "source_url": "https://hub.opencompass.org.cn/home",
        "crawled_at": "2026-08-17T18:57:37.200294+00:00",
        "file": "data/leaderboard_snapshots/opencompass_hub_catalog_2026-08-17.csv",
    }
    assert provenance["inputs"]["round2_evidence"]["id"] == (
        "OpenCompassHub_Round2_Public_Evidence_2026-08-18"
    )


def test_opencompass_lists_the_card_declared_paper_first() -> None:
    """A README's citation of an older paper is not the benchmark's paper (#1458)."""
    from benchmark_radar.catalog_opencompass import normalize_opencompass

    records = {r["key"]: r for r in normalize_opencompass()["source_records"]}

    def papers(key: str) -> list[str]:
        return [a["id"] for a in records[key]["artifacts"] if a["kind"] == "paper"]

    # The card declares the AI Language Proficiency Monitor paper; the fork's
    # README also links GPT-3, which is kept but no longer first.
    assert papers("opencompass:2128") == ["arxiv:2507.08538", "arxiv:2005.14165"]
    assert papers("opencompass:1351")[0] == "arxiv:2410.09024"  # AgentHarm
    assert len(records) == 461


def test_opencompass_marks_the_links_its_card_declares() -> None:
    """Round 2 keeps README citations; the card's own links are marked (#1018)."""
    from benchmark_radar.catalog_opencompass import normalize_opencompass

    records = {r["name"]: r for r in normalize_opencompass()["source_records"]}

    def declared(name: str, kind: str) -> dict[str, bool]:
        return {
            a["url"]: bool(a.get("declared"))
            for a in records[name]["artifacts"]
            if a["kind"] == kind
        }

    harness = declared("lm-evaluation-harness", "paper")
    assert harness["https://arxiv.org/abs/2507.08538"] is True
    assert harness["https://arxiv.org/abs/2005.14165"] is False  # GPT-3, cited
    babilong = declared("BABILong", "dataset")
    assert babilong["https://huggingface.co/datasets/RMT-team/babilong"] is True
    assert babilong["https://huggingface.co/datasets/facebook/babi_qa"] is False


def test_index_has_one_row_per_source_record(normalized: dict) -> None:
    """Merging two sources into one row is a claim identity.yml has to make."""
    from benchmark_radar.catalog import build_benchmark_index
    from benchmark_radar.catalog_opencompass import normalize_opencompass

    records = normalized["source_records"] + normalize_opencompass()["source_records"]
    series_by_key = {row["key"]: row for row in normalized["score_series"]}
    unscored_key = next(
        record["key"] for record in records if record["source"] == "opencompass_hub"
    )
    series_by_key[unscored_key] = {"observation_count": 0, "score_summary": {"max": 99}}
    index = build_benchmark_index(
        records, series_by_key, observations=normalized["score_observations"]
    )
    assert len(index) == 1148
    assert len({row["key"] for row in index}) == 1148
    assert len({row["slug"] for row in index}) == 1148
    by_key = {record["key"]: record for record in records}
    for row in index:
        provenance = by_key[row["key"]].get("provenance") or {}
        assert row["collected_at"] == provenance.get("crawled_at")
        assert "first_observed" not in row
        assert row["first_score_reported_at"] is None
        assert row["source_url"] == provenance.get("source_url")
    # Unscored records carry collection provenance, not a fabricated score date.
    unscored = next(row for row in index if row["source"] == "opencompass_hub")
    assert unscored["collected_at"]
    assert unscored["first_score_source_reference"] is None
    assert unscored["first_score_record"] is None
    assert unscored["score_summary"] is None
    assert unscored["scored_models"] == []
    assert any(row["scored_models"] for row in index)
    scored = [row for row in index if row["first_score_record"]]
    assert len(scored) > 600, "the index must preserve dates for the whole scored catalog"
    for row in scored:
        assert row["first_score_record"]["date_precision"] == "model_announcement"
        assert row["first_score_record"]["obs_id"]
        assert row["first_score_record"]["source_url"]


def test_first_score_record_preserves_earliest_evidence_and_date_precision():
    from benchmark_radar.catalog import first_score_record

    rows = [
        {
            "value": 20,
            "reported_date": "2024-03-01",
            "date_precision": "score_publication",
            "obs_id": "later",
        },
        {
            "value": 10,
            "reported_date": "2023-12-31",
            "date_precision": "document_publication",
            "obs_id": "first",
            "source_url": "https://example.org/report",
        },
        {"value": 50, "reported_date": "2018-01-01", "date_precision": "model_announcement"},
        {"value": 30, "reported_date": "2020-01-01", "date_precision": "crawl"},
        {"value": None, "reported_date": "2020-01-01", "date_precision": "day"},
        {"value": True, "reported_date": "2020-01-01", "date_precision": "day"},
        {"value": 0, "reported_date": "2023-02-29", "date_precision": "day"},
    ]
    expected = {
        "reported_at": "2023-12-31",
        "obs_id": "first",
        "source_url": "https://example.org/report",
        "date_precision": "document_publication",
    }
    assert first_score_record(rows, allow_model_dates=False) == expected
    assert first_score_record(list(reversed(rows)), allow_model_dates=False) == expected
    assert first_score_record(rows[2:], allow_model_dates=False) is None
    proxy = first_score_record(rows)
    assert proxy["reported_at"] == "2018-01-01", "choose the earliest date before any 2024 filter"
    assert proxy["date_precision"] == "model_announcement"
    assert first_score_record(list(reversed(rows))) == proxy
    assert first_score_record(rows[3:]) is None, "crawl dates and non-numeric scores never qualify"
    assert (
        first_score_record([{"value": 0, "reported_date": "2024-02-29", "date_precision": "day"}])[
            "reported_at"
        ]
        == "2024-02-29"
    )


@pytest.fixture(scope="module")
def all_records(normalized: dict) -> list[dict]:
    from benchmark_radar.catalog_opencompass import normalize_opencompass

    return normalized["source_records"] + normalize_opencompass()["source_records"]


@pytest.fixture(scope="module")
def full_records() -> list[dict]:
    from benchmark_radar.benchmark_scores import DEFAULT_SCORES_PATH, load_scores
    from benchmark_radar.catalog import snapshot_source
    from benchmark_radar.catalog_opencompass import normalize_opencompass
    from benchmark_radar.catalog_reports import normalize_reports
    from benchmark_radar.model_cards import DEFAULT_REGISTRY_PATH, load_registry

    # The model-report registry is a source record population like the crawls,
    # and `normalize-catalog` resolves identity across all of them. Without it
    # here, a reviewed group naming a registry record passes every test in this
    # file and fails the real build with "not a source record" -- the exact
    # failure the seed test below exists to prevent.
    snapshots = load_snapshots(DEFAULT_SNAPSHOTS_PATH)["snapshots"]
    return (
        [
            record
            for snapshot in snapshots
            if snapshot_source(snapshot["id"]) is not None
            for record in normalize_snapshot(snapshot)["source_records"]
        ]
        + normalize_opencompass()["source_records"]
        + normalize_reports(
            load_registry(DEFAULT_REGISTRY_PATH),
            load_scores(DEFAULT_SCORES_PATH),
        )["source_records"]
    )


# Identity candidate generation


def test_candidates_only_promote_pairs_sharing_two_anchors(all_records: list[dict]) -> None:
    """A shared name is not an anchor; two independent anchors is the bar."""
    from benchmark_radar.catalog_identity import _anchors, build_identity_candidates

    candidates = build_identity_candidates(all_records)
    by_key = {record["key"]: record for record in all_records}
    for candidate in candidates["equivalent_candidates"]:
        left, right = candidate["members"]
        shared = _anchors(by_key[left]) & _anchors(by_key[right])
        assert len(shared) >= 2
        assert set(candidate["anchors"]) == shared


def test_name_only_block_is_cross_source_and_not_anchor_backed(
    all_records: list[dict],
) -> None:
    """The MMLU-Pro-twice case: same name across crawls, no shared anchor."""
    from benchmark_radar.catalog_identity import _anchors, build_identity_candidates

    candidates = build_identity_candidates(all_records)
    by_key = {record["key"]: record for record in all_records}
    names = {pair["name"] for pair in candidates["name_only"]}
    assert "MMLU-Pro" in names
    for pair in candidates["name_only"]:
        left, right = pair["members"]
        assert by_key[left]["source"] != by_key[right]["source"]
        assert len(_anchors(by_key[left]) & _anchors(by_key[right])) < 2


def test_same_source_name_pairs_wait_for_review_apart_from_cross_source_pairs() -> None:
    """Issue #1105: two records of one crawl with one name each have a page."""
    from benchmark_radar.catalog_identity import build_identity_candidates

    def record(key: str, source: str, name: str, *anchors: str) -> dict:
        return {
            "key": key,
            "source": source,
            "name": name,
            "artifacts": [{"id": anchor} for anchor in anchors],
        }

    candidates = build_identity_candidates(
        [
            record("a:1", "a", "Foo Bench"),
            record("a:2", "a", "foo-bench"),
            record("b:1", "b", "FOO BENCH"),
            # Two shared anchors already prove this pair; it needs no name note.
            record("a:3", "a", "Bar", "arxiv:2501.00001", "gh:x/bar"),
            record("a:4", "a", "Bar", "arxiv:2501.00001", "gh:x/bar"),
        ]
    )
    assert [pair["members"] for pair in candidates["same_source_name_only"]] == [["a:1", "a:2"]]
    assert candidates["same_source_name_only_count"] == 1
    assert [pair["members"] for pair in candidates["name_only"]] == [
        ["a:1", "b:1"],
        ["a:2", "b:1"],
    ]
    assert [pair["members"] for pair in candidates["equivalent_candidates"]] == [["a:3", "a:4"]]


def test_llm_stats_records_have_no_anchors(all_records: list[dict]) -> None:
    """llm-stats carries no artifacts, so no llm-stats pair can ever auto-merge."""
    from benchmark_radar.catalog_identity import _anchors

    for record in all_records:
        if record["source"] == "llm_stats":
            assert _anchors(record) == set()


# Identity loader


def _write_identity(tmp_path: Path, payload: dict) -> Path:
    path = tmp_path / "identity.yml"
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    return path


def test_identity_seed_loads_against_the_records(full_records: list[dict]) -> None:
    """The checked-in seed must resolve against the real records or the build lies."""
    from benchmark_radar.catalog_identity import DEFAULT_IDENTITY_PATH, load_identity

    identity = load_identity(full_records, DEFAULT_IDENTITY_PATH)
    # Every seed variant is cross-linked both ways as a sibling.
    assert identity.siblings_for("opencompass:517")  # RACE(Middle) -> RACE(High)
    assert identity.siblings_for("opencompass:516")  # and back


def test_loader_rejects_equivalent_group_with_one_anchor(
    all_records: list[dict], tmp_path: Path
) -> None:
    """One anchor is a candidate, not an equivalence. This is the enforcement point."""
    from benchmark_radar.catalog_identity import IdentityError, load_identity

    member = all_records[0]["key"]
    other = all_records[1]["key"]
    path = _write_identity(
        tmp_path,
        {
            "schema_version": 1,
            "equivalent": [{"group_id": "g", "members": [member, other], "anchors": ["arxiv:1"]}],
        },
    )
    with pytest.raises(IdentityError, match="two independent anchors"):
        load_identity(all_records, path)


def test_loader_rejects_member_that_is_not_a_record(
    all_records: list[dict], tmp_path: Path
) -> None:
    from benchmark_radar.catalog_identity import IdentityError, load_identity

    path = _write_identity(
        tmp_path,
        {
            "schema_version": 1,
            "equivalent": [
                {
                    "group_id": "g",
                    "members": ["llm-stats:does-not-exist", all_records[0]["key"]],
                    "anchors": ["arxiv:1", "gh:a/b"],
                }
            ],
        },
    )
    with pytest.raises(IdentityError, match="not a source record"):
        load_identity(all_records, path)


def test_loader_rejects_duplicate_group_id(all_records: list[dict], tmp_path: Path) -> None:
    from benchmark_radar.catalog_identity import IdentityError, load_identity

    a, b, c = (record["key"] for record in all_records[:3])
    group = {"members": [a, b], "anchors": ["arxiv:1", "gh:a/b"]}
    path = _write_identity(
        tmp_path,
        {
            "schema_version": 1,
            "equivalent": [
                {"group_id": "dup", **group},
                {"group_id": "dup", "members": [c], "anchors": ["arxiv:2", "gh:c/d"]},
            ],
        },
    )
    with pytest.raises(IdentityError, match="duplicate group_id"):
        load_identity(all_records, path)


def test_loader_rejects_key_in_two_equivalent_groups(
    all_records: list[dict], tmp_path: Path
) -> None:
    from benchmark_radar.catalog_identity import IdentityError, load_identity

    a, b, c = (record["key"] for record in all_records[:3])
    path = _write_identity(
        tmp_path,
        {
            "schema_version": 1,
            "equivalent": [
                {"group_id": "g1", "members": [a, b], "anchors": ["arxiv:1", "gh:a/b"]},
                {"group_id": "g2", "members": [a, c], "anchors": ["arxiv:2", "gh:c/d"]},
            ],
        },
    )
    with pytest.raises(IdentityError, match="two equivalent groups"):
        load_identity(all_records, path)


def test_loader_rejects_wrong_schema_version(all_records: list[dict], tmp_path: Path) -> None:
    from benchmark_radar.catalog_identity import IdentityError, load_identity

    path = _write_identity(tmp_path, {"schema_version": 99, "equivalent": []})
    with pytest.raises(IdentityError, match="schema_version"):
        load_identity(all_records, path)


def test_missing_identity_file_is_not_an_error(all_records: list[dict], tmp_path: Path) -> None:
    """The identity layer is the one piece the catalog can ship without."""
    from benchmark_radar.catalog_identity import load_identity

    identity = load_identity(all_records, tmp_path / "absent.yml")
    assert identity.siblings_for(all_records[0]["key"]) == []


# Reviewer-asserted equivalence and identity inheritance (#262)


def _llm_and_oc(all_records: list[dict]) -> tuple[str, str]:
    """One real llm-stats key and one real OpenCompass key, for group fixtures."""
    llm = next(r["key"] for r in all_records if r["source"] == "llm_stats")
    oc = next(r["key"] for r in all_records if r["source"] == "opencompass_hub")
    return llm, oc


def test_reviewer_asserted_group_clears_with_one_donor_anchor(
    all_records: list[dict], tmp_path: Path
) -> None:
    """A signed hand review is the second warrant; one donor anchor is the floor."""
    from benchmark_radar.catalog_identity import load_identity

    llm, oc = _llm_and_oc(all_records)
    path = _write_identity(
        tmp_path,
        {
            "schema_version": 1,
            "equivalent": [
                {
                    "group_id": "g",
                    "basis": "reviewer_asserted",
                    "members": [llm, oc],
                    "inherit_from": oc,
                    "anchors": ["arxiv:1"],
                    "reviewed_by": "ktwu01",
                    "reviewed_at": "2026-08-22",
                }
            ],
        },
    )
    identity = load_identity(all_records, path)
    assert identity.siblings_for(llm)
    assert identity.inheritance_for(llm)["donor_key"] == oc


def test_reviewer_asserted_group_needs_a_signature(all_records: list[dict], tmp_path: Path) -> None:
    from benchmark_radar.catalog_identity import IdentityError, load_identity

    llm, oc = _llm_and_oc(all_records)
    path = _write_identity(
        tmp_path,
        {
            "schema_version": 1,
            "equivalent": [
                {
                    "group_id": "g",
                    "basis": "reviewer_asserted",
                    "members": [llm, oc],
                    "anchors": ["arxiv:1"],
                }
            ],
        },
    )
    with pytest.raises(IdentityError, match="reviewed_by and reviewed_at"):
        load_identity(all_records, path)


def test_reviewer_asserted_group_needs_a_donor_anchor(
    all_records: list[dict], tmp_path: Path
) -> None:
    """Human review relaxes the bar to one anchor, not to a pure-name match."""
    from benchmark_radar.catalog_identity import IdentityError, load_identity

    llm, oc = _llm_and_oc(all_records)
    path = _write_identity(
        tmp_path,
        {
            "schema_version": 1,
            "equivalent": [
                {
                    "group_id": "g",
                    "basis": "reviewer_asserted",
                    "members": [llm, oc],
                    "anchors": [],
                    "reviewed_by": "ktwu01",
                    "reviewed_at": "2026-08-22",
                }
            ],
        },
    )
    with pytest.raises(IdentityError, match="no donor anchor"):
        load_identity(all_records, path)


def test_loader_rejects_inherit_from_that_is_not_a_member(
    all_records: list[dict], tmp_path: Path
) -> None:
    from benchmark_radar.catalog_identity import IdentityError, load_identity

    llm, oc = _llm_and_oc(all_records)
    path = _write_identity(
        tmp_path,
        {
            "schema_version": 1,
            "equivalent": [
                {
                    "group_id": "g",
                    "basis": "reviewer_asserted",
                    "members": [llm, oc],
                    "inherit_from": "opencompass:does-not-exist",
                    "anchors": ["arxiv:1", "gh:a/b"],
                    "reviewed_by": "ktwu01",
                    "reviewed_at": "2026-08-22",
                }
            ],
        },
    )
    with pytest.raises(IdentityError, match="is not one of its members"):
        load_identity(all_records, path)


def test_inheritance_fills_empty_identity_and_attributes_the_donor(
    all_records: list[dict], tmp_path: Path
) -> None:
    """The llm-stats record shows the donor's publisher, flagged as borrowed."""
    from benchmark_radar.catalog_identity import apply_inherited_identity, load_identity

    llm = "llm-stats:gpqa"
    oc = "opencompass:1135"
    path = _write_identity(
        tmp_path,
        {
            "schema_version": 1,
            "equivalent": [
                {
                    "group_id": "gpqa",
                    "basis": "reviewer_asserted",
                    "members": [llm, oc],
                    "inherit_from": oc,
                    "anchors": ["arxiv:2311.12022", "gh:idavidrein/gpqa"],
                    "reviewed_by": "ktwu01",
                    "reviewed_at": "2026-08-22",
                }
            ],
        },
    )
    identity = load_identity(all_records, path)
    resolved = {r["key"]: r for r in apply_inherited_identity(all_records, identity)}
    donor = {r["key"]: r for r in all_records}[oc]

    inherited = resolved[llm]
    assert inherited["publisher"] == donor["publisher"]
    assert inherited["publisher"]["name"] == "Anthropic"
    assert inherited["artifacts"] == donor["artifacts"]
    assert inherited["released"] == donor["released"]
    note = inherited["identity_inheritance"]
    assert note["donor_key"] == oc
    assert note["donor_source"] == "opencompass_hub"
    assert "publisher" in note["fields"]


def test_inheritance_never_touches_scores_or_other_records(
    normalized: dict, all_records: list[dict], tmp_path: Path
) -> None:
    """Only the recipient changes, and only its identity: no series, no donor edit."""
    from benchmark_radar.catalog_identity import apply_inherited_identity, load_identity

    llm = "llm-stats:gpqa"
    oc = "opencompass:1135"
    path = _write_identity(
        tmp_path,
        {
            "schema_version": 1,
            "equivalent": [
                {
                    "group_id": "gpqa",
                    "basis": "reviewer_asserted",
                    "members": [llm, oc],
                    "inherit_from": oc,
                    "anchors": ["arxiv:2311.12022", "gh:idavidrein/gpqa"],
                    "reviewed_by": "ktwu01",
                    "reviewed_at": "2026-08-22",
                }
            ],
        },
    )
    identity = load_identity(all_records, path)
    resolved = {r["key"]: r for r in apply_inherited_identity(all_records, identity)}

    # The donor is unchanged and carries no inheritance note of its own.
    assert "identity_inheritance" not in resolved[oc]
    # A record outside the group is returned untouched (same object).
    by_key = {r["key"]: r for r in all_records}
    other = next(k for k in by_key if k not in {llm, oc})
    assert resolved[other] is by_key[other]
    # No score observation gained a cross-source field; scores stay by source.
    assert all("identity_inheritance" not in obs for obs in normalized["score_observations"])


def test_claire_exact_identity_links_are_reviewed_and_bidirectional(
    full_records: list[dict],
) -> None:
    from benchmark_radar.catalog_identity import DEFAULT_IDENTITY_PATH, load_identity

    # `load_identity` validates every group in the seed, not just the Claire
    # ones, so it needs the same record population `normalize-catalog` resolves
    # against -- model reports included.
    identity = load_identity(full_records, DEFAULT_IDENTITY_PATH)

    expected = {
        "arxiv:2608.05948": "opencompass:2574",
        "arxiv:2608.09548": "opencompass:2571",
        # Codex P2 on #1172: the registry's SWE Refactor Bench entry and the
        # Claire import are the same benchmark (arXiv:2608.23564).
        "arxiv:2608.23564": "model-reports:swe_refactor_bench",
    }
    for left, right in expected.items():
        assert {row["key"] for row in identity.siblings_for(left)} == {right}
        assert {row["key"] for row in identity.siblings_for(right)} == {left}
        assert identity.siblings_for(left)[0]["relation"] == "equivalent"
    assert identity.inheritance_for("arxiv:2608.05948") is None
    assert identity.inheritance_for("arxiv:2608.09548") is None
    assert identity.inheritance_for("arxiv:2608.23564") is None
    assert identity.inheritance_for("model-reports:swe_refactor_bench") is None


def test_seed_inherits_gpqa_identity_and_leaves_near_matches_alone(
    full_records: list[dict],
) -> None:
    """The checked-in seed resolves GPQA's donor and keeps mmbench-v1.1 a variant."""
    from benchmark_radar.catalog_identity import (
        DEFAULT_IDENTITY_PATH,
        apply_inherited_identity,
        load_identity,
    )

    identity = load_identity(full_records, DEFAULT_IDENTITY_PATH)
    resolved = {r["key"]: r for r in apply_inherited_identity(full_records, identity)}

    # An exact-name pair inherits identity and names its donor.
    gpqa = resolved["llm-stats:gpqa"]
    assert gpqa["publisher"]["name"] == "Anthropic"
    assert gpqa["identity_inheritance"]["donor_source"] == "opencompass_hub"

    # A near-match is cross-linked as a variant but inherits nothing: it is
    # related, not the same instrument, so it still has no publisher of its own.
    near = resolved["llm-stats:mmbench-v1.1"]
    assert "identity_inheritance" not in near
    assert near["publisher"] is None
    assert identity.siblings_for("llm-stats:mmbench-v1.1")


def test_all_twenty_one_exact_name_pairs_inherit_a_publisher_or_artifacts(
    full_records: list[dict],
) -> None:
    """Every #262 exact-name recipient stops reading 'not established' somewhere."""
    from benchmark_radar.catalog_identity import (
        DEFAULT_IDENTITY_PATH,
        apply_inherited_identity,
        load_identity,
    )

    identity = load_identity(full_records, DEFAULT_IDENTITY_PATH)
    resolved = {r["key"]: r for r in apply_inherited_identity(full_records, identity)}
    recipients = [key for key in identity.inheritance_by_key if key.startswith("llm-stats:")]
    # The 21 #262 pairs, plus any reviewed since (#1500 adds BIG-Bench Extra
    # Hard); every recipient must read something established.
    assert len(recipients) >= 21
    for key in recipients:
        record = resolved[key]
        assert record.get("identity_inheritance")
        # Each donor supplies at least one of the reader's identity questions.
        assert record["publisher"] or record["artifacts"] or record["released"]


# Shards


@pytest.fixture(scope="module")
def shard_inputs(normalized: dict, all_records: list[dict], tmp_path_factory) -> dict:
    from benchmark_radar.catalog_identity import load_identity

    identity_path = _write_identity(
        tmp_path_factory.mktemp("catalog-shard-identity"),
        {
            "schema_version": 1,
            "equivalent": [
                {
                    "group_id": "gpqa",
                    "basis": "reviewer_asserted",
                    "members": ["llm-stats:gpqa", "opencompass:1135"],
                    "inherit_from": "opencompass:1135",
                    "anchors": ["arxiv:2311.12022", "gh:idavidrein/gpqa"],
                    "reviewed_by": "ktwu01",
                    "reviewed_at": "2026-08-22",
                }
            ],
            "variants": [
                {
                    "of": "opencompass:516",
                    "key": "opencompass:517",
                    "relation": "split_sibling",
                }
            ],
        },
    )
    return {
        "records": all_records,
        "identity": load_identity(all_records, identity_path),
        "series": normalized["score_series"],
        "observations": normalized["score_observations"],
    }


def _build_all_shards(shard_inputs: dict, output_dir: Path) -> dict:
    from benchmark_radar.catalog_shards import write_shards

    return write_shards(
        shard_inputs["records"],
        identity=shard_inputs["identity"],
        series=shard_inputs["series"],
        observations=shard_inputs["observations"],
        output_dir=output_dir,
    )


def test_one_shard_per_source_record(shard_inputs: dict, tmp_path: Path) -> None:
    report = _build_all_shards(shard_inputs, tmp_path / "benchmarks")
    files = list((tmp_path / "benchmarks").glob("*.json"))
    assert report["shard_count"] == 1148
    assert len(files) == 1148


def test_scores_are_a_keyed_object_never_a_flat_array(shard_inputs: dict, tmp_path: Path) -> None:
    """A keyed object cannot be .sort()ed into a cross-source ranking."""
    import json

    _build_all_shards(shard_inputs, tmp_path / "benchmarks")
    for path in (tmp_path / "benchmarks").glob("*.json"):
        shard = json.loads(path.read_text(encoding="utf-8"))
        scores = shard["scores_by_source"]
        assert isinstance(scores, dict)
        for source, block in scores.items():
            # No `source` field lives on a row: the source is the key, so the
            # rows of two sources are never in one flattenable list.
            for row in block["rows"]:
                assert "source" not in row
            assert source == "llm_stats"


def test_llm_stats_shard_carries_its_scores(shard_inputs: dict, tmp_path: Path) -> None:
    import json

    _build_all_shards(shard_inputs, tmp_path / "benchmarks")
    shard = json.loads(
        (tmp_path / "benchmarks" / "llm-stats-gpqa.json").read_text(encoding="utf-8")
    )
    block = shard["scores_by_source"]["llm_stats"]
    assert len(block["rows"]) == 239
    assert block["series"]["display_scale"] is None


def test_declared_series_without_observations_keeps_its_score_bucket() -> None:
    """Zero observations must not erase a source-declared scale (#709).

    A series with no rows is unknown measurements, not an unknown scale: the
    declared bounds and direction still ship so downstream readers can tell
    "not measured" apart from "not comparable".
    """
    from benchmark_radar.catalog_identity import IdentityIndex
    from benchmark_radar.catalog_shards import build_shard

    record = {
        "key": "source:unscored",
        "slug": "source-unscored",
        "source": "source",
    }
    series = {
        "key": record["key"],
        "observation_count": 0,
        "declared_max": 1.0,
        "bounds": {"basis": "aggregator_declared"},
        "direction": "higher_is_better",
        "direction_basis": "source_rank_descending",
    }
    shard = build_shard(
        record,
        identity=IdentityIndex(),
        series_by_key={record["key"]: series},
        observations_by_key={},
    )

    block = shard["scores_by_source"]["source"]
    assert block["rows"] == []
    assert block["series"]["declared_max"] == 1.0
    assert block["series"]["bounds"]["basis"] == "aggregator_declared"
    assert block["series"]["direction"] == "higher_is_better"
    assert block["series"]["direction_basis"] == "source_rank_descending"


def test_record_without_series_or_observations_ships_empty_scores() -> None:
    """The empty branch stays: no declared scale and no rows renders as absence."""
    from benchmark_radar.catalog_identity import IdentityIndex
    from benchmark_radar.catalog_shards import build_shard

    record = {
        "key": "source:unscored",
        "slug": "source-unscored",
        "source": "source",
    }
    shard = build_shard(
        record,
        identity=IdentityIndex(),
        series_by_key={},
        observations_by_key={},
    )

    assert shard["scores_by_source"] == {}


def test_index_keeps_declared_scale_summary_for_zero_observation_series() -> None:
    """#709: the index must not null a summary the shard still publishes.

    A series that declares a scale keeps its summary at zero observations so
    the index agrees with the shard. A count-only stub without declared
    evidence still reads as absent.
    """
    from benchmark_radar.catalog import build_benchmark_index

    record = {
        "key": "source:unscored",
        "slug": "source-unscored",
        "name": "unscored",
        "source": "source",
    }
    declared = {
        "key": record["key"],
        "observation_count": 0,
        "declared_max": 1.0,
        "bounds": {"basis": "aggregator_declared"},
        "direction": "higher_is_better",
        "direction_basis": "source_rank_descending",
        "score_summary": {"numeric_count": 0},
    }
    index = build_benchmark_index([record], {record["key"]: declared})
    assert index[0]["score_summary"] == {"numeric_count": 0}

    bare = {"observation_count": 0, "score_summary": {"max": 99}}
    index = build_benchmark_index([record], {record["key"]: bare})
    assert index[0]["score_summary"] is None


def test_opencompass_shard_has_empty_scores(shard_inputs: dict, tmp_path: Path) -> None:
    """OpenCompass supplies no observations, so absence renders as absence."""
    import json

    _build_all_shards(shard_inputs, tmp_path / "benchmarks")
    shard = json.loads(
        (tmp_path / "benchmarks" / "opencompass-498-mmlu.json").read_text(encoding="utf-8")
    )
    assert shard["scores_by_source"] == {}


def test_zero_score_llm_stats_record_still_gets_a_shard(shard_inputs: dict, tmp_path: Path) -> None:
    """Counted, not dropped: a benchmark with no scores is still addressable."""
    _build_all_shards(shard_inputs, tmp_path / "benchmarks")
    assert (tmp_path / "benchmarks" / "llm-stats-cvtg-2k.json").exists()


def test_variant_siblings_are_cross_linked_in_the_shard(shard_inputs: dict, tmp_path: Path) -> None:
    import json

    _build_all_shards(shard_inputs, tmp_path / "benchmarks")
    shard = json.loads(
        (tmp_path / "benchmarks" / "opencompass-517-race-middle.json").read_text(encoding="utf-8")
    )
    siblings = {sibling["key"] for sibling in shard["siblings"]}
    assert "opencompass:516" in siblings


def test_resolved_shard_serializes_the_inheritance_note(shard_inputs: dict, tmp_path: Path) -> None:
    """The #262 note reaches disk as JSON, dates and all, and names its donor."""
    import json

    from benchmark_radar.catalog_identity import apply_inherited_identity
    from benchmark_radar.catalog_shards import write_shards

    resolved = apply_inherited_identity(shard_inputs["records"], shard_inputs["identity"])
    write_shards(
        resolved,
        identity=shard_inputs["identity"],
        series=shard_inputs["series"],
        observations=shard_inputs["observations"],
        output_dir=tmp_path / "benchmarks",
    )
    shard = json.loads(
        (tmp_path / "benchmarks" / "llm-stats-gpqa.json").read_text(encoding="utf-8")
    )
    record = shard["record"]
    assert record["publisher"]["name"] == "Anthropic"
    note = record["identity_inheritance"]
    assert note["donor_source"] == "opencompass_hub"
    assert isinstance(note["reviewed_at"], str)
    # The scores are still the llm-stats series, untouched by the join.
    assert len(shard["scores_by_source"]["llm_stats"]["rows"]) == 239


def test_stale_shards_are_swapped_out(shard_inputs: dict, tmp_path: Path) -> None:
    """A removed benchmark must not leave a live URL serving last month's data."""
    output_dir = tmp_path / "benchmarks"
    _build_all_shards(shard_inputs, output_dir)
    stale = output_dir / "ghost-benchmark.json"
    stale.write_text("{}", encoding="utf-8")
    _build_all_shards(shard_inputs, output_dir)
    assert not stale.exists()


def test_shards_are_byte_identical_across_runs(shard_inputs: dict, tmp_path: Path) -> None:
    _build_all_shards(shard_inputs, tmp_path / "a")
    _build_all_shards(shard_inputs, tmp_path / "b")
    for path in (tmp_path / "a").glob("*.json"):
        assert path.read_bytes() == (tmp_path / "b" / path.name).read_bytes()


def test_vendor_organization_aliases_are_merged_to_one_canonical_name():
    """Issue #261: one organization, one name, across both layers.

    The aggregator spells organizations its own way, and an unmapped spelling
    is a second organization to every count, color and brand glyph on the
    site. `Alibaba Cloud / Qwen Team` and `Qwen` were the two largest crawled
    publishers between them, and neither drew a mark.
    """
    from benchmark_radar.catalog import (
        CANONICAL_ORGANIZATIONS,
        canonical_organization,
    )

    assert canonical_organization("Alibaba Cloud / Qwen Team") == "Qwen"
    assert canonical_organization("Mistral AI") == "Mistral"
    assert canonical_organization("Zhipu AI") == "Z.ai"
    # Google is canonical over the curated layer's former "Google DeepMind",
    # and the vendor already says Google, so it needs no alias at all.
    assert canonical_organization("Google") == "Google"
    assert "Google" not in CANONICAL_ORGANIZATIONS

    # An unmapped name is a distinct organization, not an error: 29 of the 33
    # crawled publishers are exactly that, and a merge asserts same publisher.
    assert canonical_organization("ByteDance") == "ByteDance"
    assert canonical_organization("Microsoft") == "Microsoft"
    assert canonical_organization(None) is None
    assert canonical_organization("   ") is None
    # Whitespace is not identity.
    assert canonical_organization("  Mistral AI  ") == "Mistral"


def test_no_curated_layer_still_attributes_a_model_to_google_deepmind():
    """The rename runs curated-side, so the YAML is the thing to assert on."""
    from pathlib import Path

    for name in ("data/benchmark_scores.yml", "data/model_cards.yml"):
        text = Path(name).read_text(encoding="utf-8")
        assert "Google DeepMind" not in text, name


def test_https_url_upgrades_only_hosts_that_redirect_to_https():
    assert https_url("http://arxiv.org/abs/2608.23390v1") == "https://arxiv.org/abs/2608.23390v1"
    assert https_url("HTTP://github.com/a/b") == "https://github.com/a/b"
    assert https_url("https://arxiv.org/abs/1") == "https://arxiv.org/abs/1"
    # A host not known to serve https keeps its scheme: rewriting it could break the link.
    assert https_url("http://example.org/bench") == "http://example.org/bench"
    assert https_url("http://arxiv.org.evil.example/x") == "http://arxiv.org.evil.example/x"
    assert https_url("") == ""


def test_registry_audits_reach_the_catalog_record_index_and_shard() -> None:
    """The catalog is built from normalized records, so an audit the
    normalizer drops never reaches the index, the shard, or any page or
    client built from them, however faithfully the ranking carries it."""
    import json

    from benchmark_radar.benchmark_scores import DEFAULT_SCORES_PATH, load_scores
    from benchmark_radar.catalog import build_benchmark_index
    from benchmark_radar.catalog_identity import IdentityIndex
    from benchmark_radar.catalog_reports import normalize_reports
    from benchmark_radar.catalog_shards import build_shard
    from benchmark_radar.model_cards import DEFAULT_REGISTRY_PATH, load_registry

    normalized = normalize_reports(
        load_registry(DEFAULT_REGISTRY_PATH), load_scores(DEFAULT_SCORES_PATH)
    )
    records = {record["key"]: record for record in normalized["source_records"]}

    record = records["model-reports:programbench"]
    assert len(record["audits"]) == 1
    audit = record["audits"][0]
    assert audit["auditor"] == "June Kim"
    assert audit["audit_date"] == "2026-06-27"
    assert audit["receipts"]

    audited_keys = {
        "deepswe",
        "frontiercode",
        "mirrorcode",
        "programbench",
        "slopcodebench",
        "swe_bench_pro",
        "terminal_bench",
    }
    for key, item in records.items():
        # DeepSWE carries two audit passes; Terminal-Bench carries its own
        # 2.1 audit plus the Frontier-Bench audit, Frontier-Bench being this
        # series' next version rather than a separate benchmark.
        expected = 2 if key in {"model-reports:deepswe", "model-reports:terminal_bench"} else 1
        if key.removeprefix("model-reports:") in audited_keys:
            assert len(item["audits"]) == expected, key
        else:
            # Present and empty, like the record's other list fields, so a
            # consumer never has to guess whether the field exists.
            assert item["audits"] == [], key

    index = {item["key"]: item for item in build_benchmark_index(normalized["source_records"])}
    assert index["model-reports:programbench"]["audits"] == record["audits"]

    # A record from a source that records no audits still indexes, with the
    # field empty rather than missing.
    bare = {"key": "other:x", "slug": "x", "name": "X", "source": "other"}
    assert build_benchmark_index([bare])[0]["audits"] == []

    shard = build_shard(
        record,
        identity=IdentityIndex(),
        series_by_key={},
        observations_by_key={},
    )
    assert shard["record"]["audits"] == record["audits"]
    json.dumps(shard)


@pytest.mark.parametrize(
    ("row", "expected"),
    [
        ({"benchmark_id": "2610.07423"}, "arxiv:2610.07423"),
        ({"benchmark_id": "github:owner/repo"}, "github:owner/repo"),
        ({"benchmark_id": "huggingface:org/data"}, "huggingface:org/data"),
        (
            {
                "benchmark_id": "vendor-bench-2026",
                "repo_url": "https://github.com/Kotlin/kotlin-swe-bench",
            },
            "github:kotlin/kotlin-swe-bench",
        ),
        (
            {
                "benchmark_id": "vendor-bench-2026",
                "paper_url": "http://arxiv.org/abs/2605.00001v2",
                "repo_url": "https://github.com/o/r",
            },
            "arxiv:2605.00001",
        ),
    ],
)
def test_claire_radar_records_are_named_after_their_own_link(row, expected):
    # Issue #1589: the arXiv paper or GitHub repository names the record, not
    # the importer that found it. Other sources keep their own prefix.
    assert record_key("claire_radar", "claire-radar", row) == expected
    assert record_key("llm_stats", "llm-stats", row) == f"llm-stats:{row['benchmark_id']}"


def test_claire_radar_row_without_a_named_link_stops_the_build():
    row = {"benchmark_id": "vendor-bench", "project_url": "https://example.org/bench"}
    with pytest.raises(CatalogError, match="no arXiv, GitHub or Hugging Face link"):
        record_key("claire_radar", "claire-radar", row)
