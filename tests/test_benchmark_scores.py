from pathlib import Path

import pytest
import yaml

from benchmark_radar.benchmark_scores import (
    DEFAULT_SCORES_PATH,
    BenchmarkScoreError,
    build_score_progression,
    load_scores,
    score_progression,
)
from benchmark_radar.model_cards import DEFAULT_REGISTRY_PATH, load_registry


def write_scores(tmp_path: Path, document: dict) -> Path:
    path = tmp_path / "benchmark_scores.yml"
    path.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")
    return path


def result(**overrides) -> dict:
    row = {
        "benchmark_id": "alpha",
        "instrument": "alpha",
        "protocol": "0-shot",
        "model": "Model One",
        "organization": "Org A",
        "source_id": "card_one",
        "reported_at": "2025-01-01",
        "value": 50.0,
        "read_from": "pdf_text",
    }
    row.update(overrides)
    return row


def minimal_scores(**overrides) -> dict:
    document = {
        "schema_version": 1,
        "benchmarks": [
            {
                "benchmark_id": "alpha",
                "metric": "accuracy",
                "direction": "higher_is_better",
                "unit": "percent",
            }
        ],
        "results": [result()],
    }
    document.update(overrides)
    return document


def external_source(**overrides) -> dict:
    source = {
        "id": "alpha_leaderboard",
        "name": "Alpha benchmark leaderboard",
        "publisher": "Alpha Research",
        "document_type": "benchmark_leaderboard",
        "url": "https://example.com/alpha/leaderboard",
        "benchmarks": ["alpha"],
        "retrieved_at": "2026-09-02",
    }
    source.update(overrides)
    return source


def test_load_scores_rejects_a_result_naming_an_undeclared_benchmark(tmp_path):
    # The benchmarks block is where metric, direction and unit live, so a row
    # without one would be plotted on an axis whose meaning nobody declared.
    path = write_scores(tmp_path, minimal_scores(results=[result(benchmark_id="ghost")]))
    with pytest.raises(BenchmarkScoreError, match="unknown benchmark_id 'ghost'"):
        load_scores(path)


def test_load_scores_rejects_an_unrecognized_direction(tmp_path):
    # An unrecognized direction defaulting to higher-is-better would silently
    # invert a chart for any metric where lower is the better score.
    document = minimal_scores()
    document["benchmarks"][0]["direction"] = "bigger_number_wins"
    path = write_scores(tmp_path, document)
    with pytest.raises(BenchmarkScoreError, match="direction must be one of"):
        load_scores(path)


def test_load_scores_rejects_a_percent_outside_its_own_range(tmp_path):
    # Caught here rather than on the axis: a 964 would rescale the whole plot
    # and make every real value look flat.
    path = write_scores(tmp_path, minimal_scores(results=[result(value=964.0)]))
    with pytest.raises(BenchmarkScoreError, match="outside 0-100"):
        load_scores(path)


@pytest.mark.parametrize("bound,value,display", [(1, 0.768, 76.8), (100, 91.27, 91.27)])
def test_reported_score_bound_preserves_raw_value_and_display_scale(
    tmp_path, bound, value, display
):
    document = minimal_scores(results=[result(value=value)])
    document["benchmarks"][0].update(unit="score", min_score=0, max_score=bound)
    scores = load_scores(write_scores(tmp_path, document))
    track = score_progression(scores)["benchmarks"]["alpha"]
    assert track["observations"][0]["value"] == value
    assert track["bounds"]["max"] == bound
    assert track["score_summary"]["display_max"] == pytest.approx(display)
    from benchmark_radar.catalog_reports import normalize_reports

    registry = {
        "benchmarks": [
            {"id": "alpha", "name": "Alpha", "domain": "reasoning", "caveat": "Fixture"}
        ],
        "model_cards": [],
        "source_documents": [external_source(id="card_one")],
    }
    series = normalize_reports(registry, scores)["score_series"][0]
    assert series["declared_max"] == bound
    assert series["score_summary"]["display_max"] == pytest.approx(display)


@pytest.mark.parametrize("bound", [0, -1, True, "unknown", float("nan"), float("inf")])
def test_reported_score_bound_must_be_positive_and_finite(tmp_path, bound):
    document = minimal_scores()
    document["benchmarks"][0]["max_score"] = bound
    with pytest.raises(BenchmarkScoreError, match="max_score"):
        load_scores(write_scores(tmp_path, document))


def test_reported_score_cannot_exceed_its_declared_bound(tmp_path):
    document = minimal_scores(results=[result(value=1.1)])
    document["benchmarks"][0].update(unit="score", min_score=0, max_score=1)
    with pytest.raises(BenchmarkScoreError, match="max_score"):
        load_scores(write_scores(tmp_path, document))


def test_fractional_headroom_is_not_rounded_across_the_five_percent_threshold(tmp_path):
    document = minimal_scores(results=[result(value=0.946)])
    document["benchmarks"][0].update(unit="score", min_score=0, max_score=1)
    track = score_progression(load_scores(write_scores(tmp_path, document)))["benchmarks"]["alpha"]
    assert track["saturation"]["headroom"] == pytest.approx(0.054)
    assert track["saturation"]["headroom_unrounded"] == 0.054


def test_a_ceiling_alone_cannot_establish_fractional_headroom(tmp_path):
    document = minimal_scores(results=[result(value=0.768)])
    document["benchmarks"][0].update(unit="score", max_score=1)
    track = score_progression(load_scores(write_scores(tmp_path, document)))["benchmarks"]["alpha"]
    assert track["saturation"]["headroom"] is None
    assert track["score_summary"]["display_max"] == 0.768


@pytest.mark.parametrize("floor", [True, float("nan"), float("inf"), 100, 101])
def test_score_floor_must_be_finite_and_below_the_ceiling(tmp_path, floor):
    document = minimal_scores()
    document["benchmarks"][0].update(min_score=floor, max_score=100)
    with pytest.raises(BenchmarkScoreError, match="min_score"):
        load_scores(write_scores(tmp_path, document))


def test_load_scores_rejects_a_non_finite_value(tmp_path):
    # Codex P2. YAML's `.nan` and `.inf` parse as floats, and NaN fails every
    # range comparison silently rather than tripping the percent check. Either
    # would reach json.dumps as the bare tokens NaN / Infinity, which are not
    # valid JSON: the browser's response.json() rejects the file and the
    # dashboard's init catch then hides every view. One value takes the site down.
    # Written as real float values so PyYAML emits the bare `.nan` / `.inf`
    # tokens: a quoted string would be caught by float() instead, which is a
    # different code path from the one under test.
    for value in (float("nan"), float("inf"), float("-inf")):
        document = minimal_scores(results=[result(value=value)])
        # An unbounded unit, so the percent range check cannot be what catches it.
        document["benchmarks"][0]["unit"] = "elo"
        path = write_scores(tmp_path, document)
        assert ".nan" in path.read_text() or ".inf" in path.read_text()
        with pytest.raises(BenchmarkScoreError, match="must be a finite number"):
            load_scores(path)


def test_the_published_payload_contains_no_non_finite_tokens():
    # The end-to-end consequence: radar.json has to be parseable by the browser.
    import json

    progression = build_score_progression(DEFAULT_SCORES_PATH, load_registry(DEFAULT_REGISTRY_PATH))
    encoded = json.dumps(progression)
    assert "NaN" not in encoded
    assert "Infinity" not in encoded


def test_a_gain_endpoint_does_not_depend_on_a_model_name(tmp_path):
    # Codex P2. `points` is ordered by (date, organization, model), so when a date
    # carries several models the endpoint fell out lexically: renaming a model
    # could change `improvement` while every value and date stayed identical.
    # The policy is the best value on each endpoint date.
    def gain_for(late_model_name: str) -> float:
        path = write_scores(
            tmp_path,
            minimal_scores(
                results=[
                    result(model="Start", reported_at="2025-01-01", value=40.0),
                    # Two models share the closing date; the stronger one is the
                    # endpoint regardless of how either is named.
                    result(model="Zeta", reported_at="2025-02-01", value=90.0),
                    result(model=late_model_name, reported_at="2025-02-01", value=50.0),
                ]
            ),
        )
        record = score_progression(load_scores(path))["benchmarks"]["alpha"]
        return record["saturation"]["best_gain"]["improvement"]

    # "Alpha" sorts before "Zeta" and "Zzz" sorts after, so a name-ordered
    # endpoint would return two different gains here.
    assert gain_for("Alpha") == gain_for("Zzz") == 50.0


def test_saturation_best_holder_matches_the_frontier_on_a_tie(tmp_path):
    # Two models tie at the record value. The saturation record-holder must name
    # the same observation the frontier's final record does, and must not flip
    # when the source rows are reordered. A bare (value, reported_at) sort left
    # the tie to YAML row order, so saturation.best could credit a different
    # model than the frontier for the identical maximum.
    def holders(rows: list[dict]) -> tuple[str, str]:
        record = score_progression(
            load_scores(write_scores(tmp_path, minimal_scores(results=rows)))
        )["benchmarks"]["alpha"]
        return (
            record["saturation"]["best_model"],
            record["historical_best_frontier"]["points"][-1]["model"],
        )

    zeta_first = [result(model="Zeta", value=90.0), result(model="Alpha", value=90.0)]
    sat_zeta, frontier_zeta = holders(zeta_first)
    sat_alpha, frontier_alpha = holders(list(reversed(zeta_first)))
    assert sat_zeta == frontier_zeta
    assert sat_alpha == frontier_alpha
    assert sat_zeta == sat_alpha


def test_load_scores_rejects_a_date_the_browser_cannot_format(tmp_path):
    # These strings reach Intl.DateTimeFormat, which throws on an unparseable
    # value and takes every view on the page down with it.
    path = write_scores(tmp_path, minimal_scores(results=[result(reported_at="20250101")]))
    with pytest.raises(BenchmarkScoreError, match="must be an ISO date"):
        load_scores(path)


def test_load_scores_rejects_one_model_measured_twice_in_one_document(tmp_path):
    # Two points at one x with no way to say which is the reading.
    path = write_scores(tmp_path, minimal_scores(results=[result(), result(value=51.0)]))
    with pytest.raises(BenchmarkScoreError, match="repeats 'Model One'"):
        load_scores(path)


def test_the_same_model_may_be_measured_under_two_protocols(tmp_path):
    # The counterpart to the check above: a document printing both a Pass@1 and
    # a Pass@1-COT figure for one model is normal, and the two are not one series.
    path = write_scores(
        tmp_path,
        minimal_scores(results=[result(), result(protocol="0-shot, chain of thought", value=61.0)]),
    )
    scores = load_scores(path)
    assert len(scores["results"]) == 2


def test_series_only_join_rows_sharing_an_instrument_and_protocol(tmp_path):
    # The join rule this dataset is built on. A differing protocol must break
    # the line rather than be absorbed into it.
    path = write_scores(
        tmp_path,
        minimal_scores(
            results=[
                result(model="A", reported_at="2025-01-01", value=50.0),
                result(model="B", reported_at="2025-02-01", value=60.0),
                result(
                    model="C",
                    reported_at="2025-03-01",
                    value=70.0,
                    protocol="8-shot",
                ),
            ]
        ),
    )
    record = score_progression(load_scores(path))["benchmarks"]["alpha"]
    joined = {(item["protocol"], item["point_count"]) for item in record["series"]}
    assert joined == {("0-shot", 2), ("8-shot", 1)}
    assert record["comparable_series_count"] == 1


def test_a_series_confined_to_one_date_is_not_connectable(tmp_path):
    # Five rows sharing one date are a comparison table from one document.
    # Drawing them as a progression would invent a trend from one publication.
    path = write_scores(
        tmp_path,
        minimal_scores(
            results=[
                result(model="A", organization="Org A", value=50.0),
                result(model="B", organization="Org B", value=60.0),
            ]
        ),
    )
    record = score_progression(load_scores(path))["benchmarks"]["alpha"]
    series = record["series"][0]
    assert series["point_count"] == 2
    assert series["dated_points"] == 1
    assert series["connectable"] is False
    assert record["comparable_series_count"] == 0


def test_best_value_respects_a_lower_is_better_direction(tmp_path):
    document = minimal_scores(
        results=[
            result(model="A", value=30.0),
            result(model="B", reported_at="2025-02-01", value=10.0),
        ]
    )
    document["benchmarks"][0]["direction"] = "lower_is_better"
    record = score_progression(load_scores(write_scores(tmp_path, document)))
    saturation = record["benchmarks"]["alpha"]["saturation"]
    assert saturation["best_value"] == 10.0
    # Headroom on an inverted metric is distance to zero, not to the bound.
    assert saturation["headroom"] == 10.0


def test_historical_best_frontier_uses_every_rendered_protocol(tmp_path):
    """Issue #312: the chart-wide frontier cannot pick one protocol subgroup."""
    path = write_scores(
        tmp_path,
        minimal_scores(
            results=[
                result(model="A", reported_at="2025-01-01", value=50.0),
                result(
                    model="B",
                    reported_at="2025-02-01",
                    value=90.0,
                    protocol="8-shot",
                ),
                result(model="C", reported_at="2025-03-01", value=60.0),
            ]
        ),
    )

    record = score_progression(load_scores(path))["benchmarks"]["alpha"]
    frontier = record["historical_best_frontier"]

    assert frontier["definition"] == "running_best_of_all_rendered_observations"
    assert frontier["tie_policy"] == "strict_improvement"
    assert [(point["reported_at"], point["value"]) for point in frontier["points"]] == [
        ("2025-01-01", 50.0),
        ("2025-02-01", 90.0),
    ]
    assert frontier["points"][-1]["value"] == record["saturation"]["best_value"]


def test_historical_best_frontier_collapses_dates_and_ignores_later_ties(tmp_path):
    path = write_scores(
        tmp_path,
        minimal_scores(
            results=[
                result(model="Weak", reported_at="2025-01-01", value=40.0),
                result(model="Strong", reported_at="2025-01-01", value=60.0),
                result(model="Tie", reported_at="2025-02-01", value=60.0),
                result(model="Lower", reported_at="2025-03-01", value=20.0),
            ]
        ),
    )

    points = score_progression(load_scores(path))["benchmarks"]["alpha"][
        "historical_best_frontier"
    ]["points"]

    assert [(point["reported_at"], point["value"], point["model"]) for point in points] == [
        ("2025-01-01", 60.0, "Strong")
    ]


def test_historical_best_frontier_respects_lower_is_better(tmp_path):
    document = minimal_scores(
        results=[
            result(model="A", reported_at="2025-01-01", value=30.0),
            result(model="B", reported_at="2025-02-01", value=40.0),
            result(model="C", reported_at="2025-03-01", value=10.0),
        ]
    )
    document["benchmarks"][0]["direction"] = "lower_is_better"

    points = score_progression(load_scores(write_scores(tmp_path, document)))["benchmarks"][
        "alpha"
    ]["historical_best_frontier"]["points"]

    assert [point["value"] for point in points] == [30.0, 10.0]


def test_gpqa_diamond_frontier_reaches_the_visible_94_3_record():
    progression = build_score_progression(DEFAULT_SCORES_PATH, load_registry(DEFAULT_REGISTRY_PATH))
    record = progression["benchmarks"]["gpqa_diamond"]

    assert [point["value"] for point in record["historical_best_frontier"]["points"]] == [
        59.1,
        71.5,
        79.6,
        86.4,
        88.9,
        94.3,
    ]
    assert (
        record["historical_best_frontier"]["points"][-1]["value"]
        == record["saturation"]["best_value"]
    )


def test_every_shipped_point_is_on_or_below_its_historical_best():
    progression = build_score_progression(DEFAULT_SCORES_PATH, load_registry(DEFAULT_REGISTRY_PATH))
    for record in progression["benchmarks"].values():
        frontier = record["historical_best_frontier"]
        points = frontier["points"]
        assert points
        assert points[-1]["value"] == record["saturation"]["best_value"]

        for observation in record["observations"]:
            available = [
                point for point in points if point["reported_at"] <= observation["reported_at"]
            ]
            assert available
            historical_best = available[-1]["value"]
            if record["direction"] == "higher_is_better":
                assert observation["value"] <= historical_best
            else:
                assert observation["value"] >= historical_best


def test_headroom_is_omitted_when_the_metric_has_no_defensible_bound(tmp_path):
    # An Elo or a raw F1 has no ceiling this module is entitled to invent.
    document = minimal_scores()
    document["benchmarks"][0]["unit"] = "elo"
    record = score_progression(load_scores(write_scores(tmp_path, document)))
    saturation = record["benchmarks"]["alpha"]["saturation"]
    assert saturation["bound"] is None
    assert saturation["headroom"] is None


def test_evidence_grade_separates_a_single_vendor_run_from_a_field_wide_one(tmp_path):
    # Three dates from one publisher shows that publisher's models moving, and
    # says nothing about the field. The grade has to carry that distinction.
    (tmp_path / "single").mkdir()
    (tmp_path / "multi").mkdir()
    single = write_scores(
        tmp_path / "single",
        minimal_scores(
            results=[
                result(model="A", reported_at="2025-01-01", value=50.0),
                result(model="B", reported_at="2025-02-01", value=60.0),
                result(model="C", reported_at="2025-03-01", value=70.0),
            ]
        ),
    )
    record = score_progression(load_scores(single))["benchmarks"]["alpha"]
    assert record["evidence"]["id"] == "single_organization_trend"
    assert "Nothing about the field" in record["evidence"]["does_not_support"]

    multi = write_scores(
        tmp_path / "multi",
        minimal_scores(
            results=[
                result(model="A", organization="Org A", reported_at="2025-01-01", value=50.0),
                result(model="B", organization="Org B", reported_at="2025-02-01", value=60.0),
                result(model="C", organization="Org C", reported_at="2025-03-01", value=70.0),
            ]
        ),
    )
    record = score_progression(load_scores(multi))["benchmarks"]["alpha"]
    assert record["evidence"]["id"] == "multi_organization_trend"


def test_evidence_grade_refuses_the_word_trend_for_a_two_point_pair(tmp_path):
    path = write_scores(
        tmp_path,
        minimal_scores(
            results=[
                result(model="A", reported_at="2025-01-01", value=50.0),
                result(model="B", reported_at="2025-02-01", value=60.0),
            ]
        ),
    )
    record = score_progression(load_scores(path))["benchmarks"]["alpha"]
    assert record["evidence"]["id"] == "paired_comparison"


def test_evidence_grade_labels_same_day_multi_value_leaderboards(tmp_path):
    path = write_scores(
        tmp_path,
        minimal_scores(
            results=[
                result(source_id="card_one", model="Model One", reported_at="2026-08-25"),
                result(source_id="card_two", model="Model Two", reported_at="2026-08-25"),
            ]
        ),
    )
    registry = {
        "benchmarks": [{"id": "alpha"}],
        "model_cards": [
            {"id": "card_one", "benchmarks": ["alpha"]},
            {"id": "card_two", "benchmarks": ["alpha"]},
        ],
    }
    record = score_progression(load_scores(path), registry)["benchmarks"]["alpha"]
    assert record["evidence"]["id"] == "same_day_comparison"
    assert "leaderboard snapshot" in record["evidence"]["does_not_support"]


def test_a_gain_is_only_attributed_to_a_vendor_when_the_run_has_one(tmp_path):
    # Naming a publisher on a run that crossed vendors would misattribute the
    # gain, so the field is present only when it is true.
    crossing = write_scores(
        tmp_path,
        minimal_scores(
            results=[
                result(model="A", organization="Org A", reported_at="2025-01-01", value=50.0),
                result(model="B", organization="Org B", reported_at="2025-02-01", value=70.0),
            ]
        ),
    )
    gain = score_progression(load_scores(crossing))["benchmarks"]["alpha"]["saturation"][
        "best_gain"
    ]
    assert gain["single_organization"] is False
    assert gain["organization"] is None


def test_cross_check_rejects_a_score_cited_to_a_card_that_never_reported_it(tmp_path):
    # Codex P2. Existence of the cited card is not enough: a source_id mistyped to
    # a different real card passes an existence check while attributing the score
    # to a document that never reported that benchmark. That publishes a number
    # with false provenance, which is worse than a missing one because it looks
    # checkable.
    path = write_scores(tmp_path, minimal_scores(results=[result(source_id="card_two")]))
    registry = {
        "benchmarks": [{"id": "alpha"}],
        "model_cards": [
            {"id": "card_one", "benchmarks": ["alpha"]},
            {"id": "card_two", "benchmarks": ["beta"]},
        ],
    }
    with pytest.raises(BenchmarkScoreError, match="does not report"):
        score_progression(load_scores(path), registry)


def test_cross_check_accepts_a_score_cited_to_a_card_that_reports_it(tmp_path):
    path = write_scores(tmp_path, minimal_scores(results=[result(source_id="card_one")]))
    registry = {
        "benchmarks": [{"id": "alpha"}],
        "model_cards": [{"id": "card_one", "benchmarks": ["alpha"]}],
    }
    assert score_progression(load_scores(path), registry)["observation_count"] == 1


def test_cross_check_accepts_a_score_cited_to_an_external_benchmark_source(tmp_path):
    path = write_scores(
        tmp_path,
        minimal_scores(
            results=[result(source_id="alpha_leaderboard", read_from="html_text")],
        ),
    )
    registry = {
        "benchmarks": [{"id": "alpha"}],
        "model_cards": [],
        "source_documents": [external_source()],
    }

    observation = score_progression(load_scores(path), registry)["benchmarks"]["alpha"][
        "observations"
    ][0]

    assert observation["source_title"] == "Alpha benchmark leaderboard"
    assert observation["source_url"] == "https://example.com/alpha/leaderboard"
    assert observation["source_document_type"] == "benchmark_leaderboard"


def test_score_files_cannot_register_a_second_source_authority(tmp_path):
    path = write_scores(tmp_path, minimal_scores(sources=[external_source()]))
    with pytest.raises(BenchmarkScoreError, match="register source_documents"):
        load_scores(path)


def test_cross_check_rejects_an_external_source_that_does_not_cover_the_score(tmp_path):
    path = write_scores(
        tmp_path,
        minimal_scores(
            results=[result(source_id="alpha_leaderboard")],
        ),
    )
    registry = {
        "benchmarks": [{"id": "alpha"}],
        "model_cards": [],
        "source_documents": [external_source(benchmarks=["beta"])],
    }

    with pytest.raises(BenchmarkScoreError, match="does not report alpha"):
        score_progression(load_scores(path), registry)


def test_cross_check_rejects_a_score_citing_an_unknown_document(tmp_path):
    # Provenance is this layer's whole claim to be readable-out-of-a-document.
    # A source_id with no card is a citation to nothing.
    path = write_scores(tmp_path, minimal_scores(results=[result(source_id="nowhere")]))
    registry = {
        "benchmarks": [{"id": "alpha"}],
        "model_cards": [{"id": "card_one", "benchmarks": ["alpha"]}],
    }
    with pytest.raises(BenchmarkScoreError, match="absent from the model card registry"):
        score_progression(load_scores(path), registry)


def test_the_shipped_score_file_is_valid_and_cites_only_known_documents():
    # The guarantee that matters in production: the published dataset loads, and
    # every value in it points at a document the registry can link to.
    registry = load_registry(DEFAULT_REGISTRY_PATH)
    progression = build_score_progression(DEFAULT_SCORES_PATH, registry)

    assert progression["observation_count"] > 0
    card_ids = {str(card["id"]) for card in registry["model_cards"]}
    source_ids = {str(source["id"]) for source in registry.get("source_documents", [])}
    for record in progression["benchmarks"].values():
        for observation in record["observations"]:
            assert observation["source_id"] in card_ids | source_ids

    frontier = progression["benchmarks"]["frontier_challenge"]
    assert all(
        row["measurement_kind"] == "benchmark_publisher_run" for row in frontier["observations"]
    )
    assert all(row["reported_by"] is None for row in frontier["observations"])


def test_the_shipped_file_never_claims_a_trend_it_cannot_support():
    # Under the strict join rule this corpus yields no multi-date run of three
    # or more dates, so nothing in it may be graded as a trend. If a future
    # curation pass adds one, this test should be updated deliberately rather
    # than the grade appearing unnoticed.
    progression = build_score_progression(DEFAULT_SCORES_PATH, load_registry(DEFAULT_REGISTRY_PATH))
    for record in progression["benchmarks"].values():
        for series in record["series"]:
            if series["dated_points"] >= 3:
                assert record["evidence"]["id"].endswith("_trend")


def test_publisher_scores_preserve_evaluator_and_documents_through_normalization():
    from benchmark_radar.catalog_reports import normalize_reports
    from benchmark_radar.model_cards import adoption_rank

    registry = load_registry()
    normalized = normalize_reports(registry, load_scores())
    key = "model-reports:frontier_challenge"
    rows = [row for row in normalized["score_observations"] if row["key"] == key]
    assert len(rows) == 13
    assert {row["reported_by"] for row in rows} == {"third_party"}
    assert {row["measured_by"] for row in rows} == {"ApodexAI"}
    assert {row["measurement_kind"] for row in rows} == {"benchmark_publisher_run"}
    assert len({row["model_id"] for row in rows}) == 12
    record = next(row for row in normalized["source_records"] if row["key"] == key)
    assert len(record["documents"]) == 1
    document = record["documents"][0]
    assert document["title"] == "FrontierChallenge leaderboard"
    assert document["organization"] == "ApodexAI"
    assert {row["document_id"] for row in rows} == {document["id"]}
    assert {row["source_url"] for row in rows} == {document["source_url"]}
    entry = next(
        row
        for row in adoption_rank(registry)["entries"]
        if row["benchmark_id"] == "frontier_challenge"
    )
    assert entry["card_count"] == 0
    # Existing vendor reports retain their evaluator and reporting semantics.
    vendor = next(
        row for row in normalized["score_observations"] if row["reported_by"] == "self_reported"
    )
    assert vendor["measured_by"] == vendor["organization"]


def test_a_named_evaluator_is_credited_instead_of_the_document_publisher():
    # A publisher's paper can report runs another team carried out. Where a row
    # names that team, the page credits it as the measurer, while the document
    # stays the publisher's.
    from benchmark_radar.catalog_reports import normalize_reports

    registry = load_registry()
    scores = load_scores()
    named = [
        row
        for row in scores["results"]
        if row["measurement_kind"] == "benchmark_publisher_run" and row.get("measured_by")
    ]
    assert named, "no shipped publisher-run row names its evaluator"
    publishers = {
        str(document["id"]): document["publisher"]
        for document in registry.get("source_documents", [])
        if document.get("publisher")
    }
    normalized = normalize_reports(registry, scores)
    for row in named:
        observation = next(
            obs
            for obs in normalized["score_observations"]
            if obs["source_id"] == row["source_id"] and obs["model_name"] == row["model"]
        )
        assert observation["measured_by"] == row["measured_by"]
        assert observation["measured_by"] != publishers[row["source_id"]]
        assert observation["reported_by"] == "third_party"


def test_measured_by_is_rejected_on_a_self_reported_score(tmp_path):
    # A vendor's own score was measured by the vendor; naming someone else
    # would contradict the row's kind.
    path = write_scores(tmp_path, minimal_scores(results=[result(measured_by="Someone Else")]))
    with pytest.raises(BenchmarkScoreError, match="measured_by"):
        load_scores(path)


@pytest.mark.parametrize("overrides", [{"publisher": None}, {"document_type": "model_card"}])
def test_publisher_runs_require_a_named_benchmark_publisher(tmp_path, overrides):
    path = write_scores(
        tmp_path,
        minimal_scores(
            results=[
                result(source_id="alpha_leaderboard", measurement_kind="benchmark_publisher_run")
            ]
        ),
    )
    registry = {
        "benchmarks": [{"id": "alpha"}],
        "model_cards": [],
        "source_documents": [external_source(**overrides)],
    }
    with pytest.raises(BenchmarkScoreError, match="named publisher"):
        score_progression(load_scores(path), registry)


def test_phi_4_mini_reasoning_comparison_preserves_exact_source_matrix():
    # Read from the pinned Microsoft README's eight-row, three-column table.
    # A generic loader cannot catch an omitted cell or a plausible wrong score.
    expected = {
        "o1-mini": (63.6, 90.0, 60.0),
        "DeepSeek-R1-Distill-Qwen-7B": (53.3, 91.4, 49.5),
        "DeepSeek-R1-Distill-Llama-8B": (43.3, 86.9, 47.3),
        "Bespoke-Stratos-7B": (20.0, 82.0, 37.8),
        "OpenThinker-7B": (31.3, 83.0, 42.4),
        "Llama-3.2-3B-Instruct": (6.7, 44.4, 25.3),
        "Phi-4-Mini (base model, 3.8B)": (10.0, 71.8, 36.9),
        "Phi-4-mini-reasoning (3.8B)": (57.5, 94.6, 52.0),
    }
    organizations = {
        "o1-mini": "OpenAI",
        "DeepSeek-R1-Distill-Qwen-7B": "DeepSeek",
        "DeepSeek-R1-Distill-Llama-8B": "DeepSeek",
        "Bespoke-Stratos-7B": "Bespoke Labs",
        "OpenThinker-7B": "OpenThoughts",
        "Llama-3.2-3B-Instruct": "Meta",
        "Phi-4-Mini (base model, 3.8B)": "Microsoft",
        "Phi-4-mini-reasoning (3.8B)": "Microsoft",
    }
    benchmark_ids = ("aime", "math_500", "gpqa_diamond")
    rows = [
        row
        for row in load_scores()["results"]
        if row["source_id"] == "microsoft_phi_4_mini_reasoning_model_card"
    ]
    assert len(rows) == 24
    assert {(row["model"], row["benchmark_id"]): row["value"] for row in rows} == {
        (model, benchmark_id): value
        for model, values in expected.items()
        for benchmark_id, value in zip(benchmark_ids, values, strict=True)
    }
    for row in rows:
        organization = organizations[row["model"]]
        assert row["organization"] == organization
        assert row["reported_by"] == (None if organization == "Microsoft" else "Microsoft")
        assert row["model"] in row["protocol"]
        assert (
            row["instrument"]
            == {
                "aime": "aime_2024",
                "math_500": "math_500",
                "gpqa_diamond": "gpqa_diamond",
            }[row["benchmark_id"]]
        )
        # Upload history does not establish public visibility on April 29.
        # The cited Microsoft announcement confirms all three releases April 30.
        assert row["reported_at"] == "2025-04-30"
    card = next(
        card
        for card in load_registry()["model_cards"]
        if card["id"] == "microsoft_phi_4_mini_reasoning_model_card"
    )
    assert card["published"] == "2025-04-30"


def test_phi_4_unknown_comparison_setups_do_not_form_a_shared_series():
    # Appendix A does not map common sampling/prompt details to every table row;
    # the unexplained asterisks cannot justify combining separate model setups.
    progression = build_score_progression(DEFAULT_SCORES_PATH, load_registry())
    for benchmark_id in ("aime", "math_500", "gpqa_diamond"):
        series = [
            group
            for group in progression["benchmarks"][benchmark_id]["series"]
            if any(
                point["source_id"] == "microsoft_phi_4_mini_reasoning_model_card"
                for point in group["points"]
            )
        ]
        assert len(series) == 8
        assert all(group["point_count"] == 1 for group in series)
        assert all(group["organization_count"] == 1 for group in series)
        assert not any(group["connectable"] for group in series)


def test_uncapped_ceiling_baseline_and_coding_agent_fields_propagate(tmp_path):
    # Optional metadata for uncapped benchmarks and coding-agent runs travels
    # through score_progression and normalize_reports while keeping
    # (instrument, protocol) as the strict comparability key.
    from benchmark_radar.catalog_reports import normalize_reports

    document = minimal_scores(
        results=[
            result(
                model="Agent A",
                reported_at="2026-10-01",
                value=1853.5,
                protocol="codex-cli, xhigh, 100 turns",
                harness=" codex-cli ",
                effort=" xhigh ",
                turn_budget=100,
                cost_usd_per_task=12.7,
            ),
            result(
                model="Agent B",
                reported_at="2026-10-15",
                value=1956.6,
                protocol="claude-code, max, 100 turns",
                harness="claude-code",
                effort="max",
                turn_budget=100,
                # Explicit $0 local/open-weight run (not an omitted cost).
                cost_usd_per_task=0,
            ),
        ]
    )
    document["benchmarks"][0].update(
        metric="uncapped_speedup_score",
        unit="score",
        ceiling="uncapped",
        baseline_value=1000,
        baseline_label=" repaired human PR ",
    )
    scores = load_scores(write_scores(tmp_path, document))
    track = score_progression(scores)["benchmarks"]["alpha"]
    assert track["ceiling"] == "uncapped"
    assert track["baseline_value"] == 1000.0
    assert track["baseline_label"] == "repaired human PR"
    # Distinct protocols remain separate series rather than falsely connecting
    # different harnesses/effort tiers.
    assert len(track["series"]) == 2
    assert all(not group["connectable"] for group in track["series"])
    first_obs = track["observations"][0]
    assert first_obs["harness"] == "codex-cli"
    assert first_obs["effort"] == "xhigh"
    assert first_obs["turn_budget"] == 100
    assert first_obs["cost_usd_per_task"] == 12.7
    assert track["observations"][1]["cost_usd_per_task"] == 0.0

    registry = {
        "benchmarks": [{"id": "alpha", "name": "Alpha", "domain": "coding", "caveat": "Fixture"}],
        "model_cards": [],
        "source_documents": [external_source(id="card_one")],
    }
    normalized = normalize_reports(registry, scores)
    series = normalized["score_series"][0]
    assert series["ceiling"] == "uncapped"
    assert series["baseline_value"] == 1000.0
    assert series["baseline_label"] == "repaired human PR"
    obs_by_model = {row["model_name"]: row for row in normalized["score_observations"]}
    assert obs_by_model["Agent A"]["harness"] == "codex-cli"
    assert obs_by_model["Agent A"]["effort"] == "xhigh"
    assert obs_by_model["Agent A"]["turn_budget"] == 100
    assert obs_by_model["Agent A"]["cost_usd_per_task"] == 12.7
    assert obs_by_model["Agent B"]["cost_usd_per_task"] == 0.0


def test_omitted_optional_metadata_leaves_output_shape_unchanged(tmp_path):
    # Existing metadata-free benchmarks and rows must not gain null-valued keys.
    document = minimal_scores(results=[result(value=75.0)])
    scores = load_scores(write_scores(tmp_path, document))
    track = score_progression(scores)["benchmarks"]["alpha"]
    for key in ("ceiling", "baseline_value", "baseline_label"):
        assert key not in track
    obs = track["observations"][0]
    for key in ("harness", "effort", "turn_budget", "cost_usd_per_task"):
        assert key not in obs


def test_capped_ceiling_accepts_explicit_bound_and_protocol_governs_dedup(tmp_path):
    # `ceiling: capped` is valid when unit is percent or max_score is declared.
    # Identical (benchmark_id, instrument, protocol, model, source_id) remains
    # a duplicate error even if `harness` differs.
    document = minimal_scores(
        results=[
            result(model="Agent A", protocol="shared-protocol", harness="codex-cli", value=50.0),
            result(model="Agent A", protocol="shared-protocol", harness="claude-code", value=55.0),
        ]
    )
    document["benchmarks"][0]["ceiling"] = "capped"
    with pytest.raises(BenchmarkScoreError, match="repeats 'Agent A'"):
        load_scores(write_scores(tmp_path, document))

    valid_doc = minimal_scores(
        results=[result(model="Agent A", protocol="p1", harness="codex-cli", value=0.8)]
    )
    valid_doc["benchmarks"][0].update(
        unit="score",
        min_score=0,
        max_score=1,
        ceiling="capped",
        baseline_value=0,
        baseline_label="empty baseline",
    )
    track = score_progression(load_scores(write_scores(tmp_path, valid_doc)))["benchmarks"]["alpha"]
    assert track["ceiling"] == "capped"
    assert track["baseline_value"] == 0.0
    assert track["baseline_label"] == "empty baseline"


@pytest.mark.parametrize(
    "benchmark_patch,pattern",
    [
        ({"unit": "score", "ceiling": "open"}, "ceiling must be one of"),
        ({"unit": "score", "ceiling": None}, "ceiling must be one of"),
        (
            {"unit": "score", "ceiling": "capped"},
            "requires unit 'percent' or an explicit max_score",
        ),
        ({"unit": "score", "max_score": 100, "ceiling": "uncapped"}, "alongside max_score"),
        ({"unit": "percent", "ceiling": "uncapped"}, "percent unit"),
        (
            {"unit": "score", "baseline_value": True, "baseline_label": "b"},
            "must be a finite number",
        ),
        (
            {"unit": "score", "baseline_value": None, "baseline_label": "b"},
            "must be a finite number",
        ),
        (
            {"unit": "score", "baseline_value": float("nan"), "baseline_label": "b"},
            "must be a finite number",
        ),
        (
            {"unit": "score", "baseline_value": 10**400, "baseline_label": "b"},
            "must be a finite number",
        ),
        ({"unit": "percent", "baseline_value": 105, "baseline_label": "b"}, "outside 0-100"),
        (
            {
                "unit": "score",
                "min_score": 0,
                "max_score": 10,
                "baseline_value": 11,
                "baseline_label": "b",
            },
            "exceeds",
        ),
        (
            {
                "unit": "score",
                "min_score": 0,
                "max_score": 10,
                "baseline_value": -1,
                "baseline_label": "b",
            },
            "below",
        ),
        ({"unit": "score", "baseline_value": 1000}, "requires a non-empty baseline_label"),
        (
            {"unit": "score", "baseline_value": 1000, "baseline_label": "   "},
            "requires a non-empty baseline_label",
        ),
        ({"unit": "score", "baseline_label": "orphan"}, "baseline_label requires baseline_value"),
    ],
)
def test_invalid_ceiling_or_baseline_value_is_rejected(tmp_path, benchmark_patch, pattern):
    document = minimal_scores(results=[result(value=5.0)])
    document["benchmarks"][0].update(benchmark_patch)
    with pytest.raises(BenchmarkScoreError, match=pattern):
        load_scores(write_scores(tmp_path, document))


@pytest.mark.parametrize(
    "row_patch,pattern",
    [
        ({"harness": "   "}, "harness must be a non-empty string"),
        ({"harness": None}, "harness must be a non-empty string"),
        ({"harness": 123}, "harness must be a non-empty string"),
        ({"effort": ""}, "effort must be a non-empty string"),
        ({"effort": None}, "effort must be a non-empty string"),
        ({"turn_budget": 0}, "turn_budget must be a positive integer"),
        ({"turn_budget": -5}, "turn_budget must be a positive integer"),
        ({"turn_budget": None}, "turn_budget must be a positive integer"),
        ({"turn_budget": True}, "turn_budget must be a positive integer"),
        ({"turn_budget": 10.5}, "turn_budget must be a positive integer"),
        ({"cost_usd_per_task": -0.1}, "cost_usd_per_task must be a non-negative finite number"),
        ({"cost_usd_per_task": None}, "cost_usd_per_task must be a non-negative finite number"),
        ({"cost_usd_per_task": True}, "cost_usd_per_task must be a non-negative finite number"),
        (
            {"cost_usd_per_task": float("inf")},
            "cost_usd_per_task must be a non-negative finite number",
        ),
        ({"cost_usd_per_task": 10**400}, "cost_usd_per_task must be a non-negative finite number"),
    ],
)
def test_invalid_coding_agent_row_fields_are_rejected(tmp_path, row_patch, pattern):
    document = minimal_scores(results=[result(**row_patch)])
    with pytest.raises(BenchmarkScoreError, match=pattern):
        load_scores(write_scores(tmp_path, document))
