"""The five axes of every catalog record (#1815)."""

from __future__ import annotations

import pytest
import yaml

from benchmark_radar.benchmark_axes import (
    AXES,
    assign_benchmark_axes,
    load_axis_lexicon,
    load_axis_reviews,
)
from benchmark_radar.catalog import CatalogError

NO_REVIEWS = {"axes": {}, "subject": {}, "same_name": {}, "agentic": {}, "not_agentic": {}}


def record(key="arxiv:1", source="claire_radar", categories=(), text="", **extra):
    return {
        "key": key,
        "name": key,
        "source": source,
        "categories": list(categories),
        "description": {"en": text},
        "modality": None,
        **extra,
    }


def axes_of(row, reviews=NO_REVIEWS):
    assigned, _ = assign_benchmark_axes([row], load_axis_lexicon(), reviews)
    return assigned[row["key"]]["axes"]


def test_driving_scene_alone_is_perception_not_an_agent():
    # The labels of DRIVESPATIAL: a driving scene, questions about images.
    row = record(categories=["Autonomous Driving", "Vision & 3D", "cs.CV"])
    axes = axes_of(row)
    assert axes["subject"] == "robotics_embodied"
    assert axes["skill"] == "perception"
    assert axes["interaction"] == "single_turn"


def test_driving_with_robot_control_is_agentic():
    row = record(categories=["Autonomous Driving", "Robotics & Embodied AI", "cs.RO"])
    assert axes_of(row)["interaction"] == "agentic"


def test_static_retrieval_is_not_an_agent_but_deep_research_is():
    static = axes_of(record(categories=["Information Retrieval", "cs.IR"]))
    assert (static["skill"], static["interaction"]) == ("retrieval", "single_turn")
    agent = axes_of(record(source="llm_stats", categories=["deep research"]))
    assert (agent["skill"], agent["interaction"]) == ("tool_use", "agentic")


def test_subject_and_interaction_are_independent():
    axes = axes_of(record(source="llm_stats", categories=["agents", "code"]))
    assert axes["subject"] == "coding"
    assert axes["interaction"] == "agentic"


def test_description_naming_an_agent_waits_for_a_review():
    row = record(categories=["Language & Knowledge"], text="Evaluates agents on office work.")
    lexicon = load_axis_lexicon()
    assigned, report = assign_benchmark_axes([row], lexicon, NO_REVIEWS)
    assert assigned["arxiv:1"]["axes"]["interaction"] == "single_turn"
    assert report["agent_candidates"] == ["arxiv:1"]
    reviewed = {**NO_REVIEWS, "agentic": {"arxiv:1": "x"}}
    assigned, report = assign_benchmark_axes([row], lexicon, reviewed)
    assert assigned["arxiv:1"]["axes"]["interaction"] == "agentic"
    assert report["agent_candidates"] == []


def test_record_without_labels_stays_unknown_and_unmapped_labels_are_reported():
    row = record(categories=["Brand New Label"])
    assigned, report = assign_benchmark_axes([row], load_axis_lexicon(), NO_REVIEWS)
    assert assigned["arxiv:1"]["axes_basis"] == "unknown"
    assert report["unmapped_labels"] == {"claire_radar: Brand New Label": 1}
    assert report["unlabelled"] == ["arxiv:1"]


def test_same_name_record_takes_the_axes_of_its_matches():
    rows = [
        record("llm-stats:a", "llm_stats", ["math"]),
        record("model-reports:a", "model_reports", ["uncategorized"]),
    ]
    reviews = {**NO_REVIEWS, "same_name": {"model-reports:a": ["llm-stats:a"]}}
    assigned, _ = assign_benchmark_axes(rows, load_axis_lexicon(), reviews)
    assert assigned["model-reports:a"]["axes"] == assigned["llm-stats:a"]["axes"]
    assert assigned["model-reports:a"]["axes_basis"] == "same_name"


def test_opencompass_reads_its_label_columns_not_the_flat_list():
    fields = {"dimensions": ["Code"], "basic_tags": ["LLM"], "card_tags": []}
    row = record(
        source="opencompass_hub",
        categories=["Agent"],
        source_metadata={"opencompass_hub": fields},
    )
    axes = axes_of(row)
    assert (axes["subject"], axes["interaction"]) == ("coding", "single_turn")


@pytest.mark.parametrize(
    "payload",
    [
        {"axes": {"arxiv:gone": {"goal": "safety", "basis": "x"}}},
        {"axes": {"arxiv:1": {"goal": "danger", "basis": "x"}}},
        {"axes": {"arxiv:1": {"goal": "safety"}}},
        {"subject": {"cooking": ["arxiv:1"]}},
        {"agentic": {"arxiv:1": "x"}, "not_agentic": {"arxiv:1": "reason"}},
        {"not_agentic": {"arxiv:1": ""}},
        {"same_name": {"arxiv:1": ["arxiv:gone"]}},
    ],
)
def test_bad_review_entries_stop_the_build(tmp_path, payload):
    path = tmp_path / "axis_reviews.yml"
    path.write_text(yaml.safe_dump({"schema_version": 1, **payload}))
    with pytest.raises(CatalogError):
        load_axis_reviews([record()], path)


# Labels and descriptions as the sources published them, for the records #1815
# lists. A rule change that moves one of them back fails here.
@pytest.fixture(scope="module")
def catalog_axes():
    from benchmark_radar.catalog import normalize_snapshot, snapshot_source
    from benchmark_radar.leaderboard_snapshots import load_snapshots

    [snapshot] = [
        item
        for item in load_snapshots()["snapshots"]
        if (snapshot_source(item["id"]) or ("",))[0] == "claire_radar"
    ]
    rows = normalize_snapshot(snapshot)["source_records"]
    reviews = yaml.safe_load(open("data/catalog/axis_reviews.yml", encoding="utf-8"))
    keys = {row["key"] for row in rows}
    kept = {
        name: {key: value for key, value in reviews[name].items() if key in keys}
        for name in ("agentic", "not_agentic")
    }
    assigned, _ = assign_benchmark_axes(rows, load_axis_lexicon(), {**NO_REVIEWS, **kept})
    return {row["name"]: assigned[row["key"]]["axes"] for row in rows}


@pytest.mark.parametrize(
    "name",
    [
        "DRIVESPATIAL",
        "X-Stream",
        "OVO-S-Bench",
        "SENSE-VAD",
        "LoRFT",
        "ObsDriveBench",
        "CrossView",
        "AD-Diff Bench",
    ],
)
def test_driving_perception_records(catalog_axes, name):
    assert catalog_axes[name]["skill"] == "perception"
    assert catalog_axes[name]["interaction"] == "single_turn"


@pytest.mark.parametrize("name", ["SGR-Bench", "τ-Rec", "LayerRAG-Bench", "VAKRA"])
def test_reviewed_agent_records(catalog_axes, name):
    assert catalog_axes[name]["interaction"] == "agentic"


def test_every_record_takes_one_value_on_each_axis(catalog_axes):
    for axes in catalog_axes.values():
        assert set(axes) == set(AXES)
        assert all(value in AXES[axis] for axis, value in axes.items())
