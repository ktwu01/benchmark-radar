"""The five axes of every catalog record (#1815)."""

from __future__ import annotations

import pytest
import yaml

from benchmark_radar.benchmark_axes import (
    AXES,
    assign_benchmark_axes,
    attach_benchmark_axes,
    load_axis_lexicon,
    load_axis_reviews,
    load_evaluation_profiles,
)
from benchmark_radar.catalog import CatalogError

SECTIONS = (
    "axes",
    "subject",
    "skill",
    "modality",
    "interaction",
    "same_name",
    "agentic",
    "not_agentic",
)
NO_REVIEWS = {name: {} for name in SECTIONS}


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
    assert axes["interaction"] != "agentic"


@pytest.mark.parametrize(
    "label",
    [
        "worldmodel",
        "Autonomous Driving",
        "Robotics",
        "Robotics & Embodied AI",
        "Embodied AI",
        "cs.RO",
        "Robot manipulation",
        "Planning",
        "Self-Evolution",
        "Mobile & Personal Computing",
        "Imitation learning",
        "simulation",
        "learning from feedback",
    ],
)
def test_topic_label_alone_waits_for_a_review(label):
    # Sources put these labels on robot policies, on questions about recorded
    # images, and on image forgery.
    row = record(categories=[label], text="Answers questions about recorded scenes.")
    lexicon = load_axis_lexicon()
    assigned, report = assign_benchmark_axes([row], lexicon, NO_REVIEWS)
    assert assigned["arxiv:1"]["axes"]["interaction"] == "unknown"
    assert assigned["arxiv:1"]["axes"]["skill"] != "tool_use"
    assert report["agent_candidates"] == ["arxiv:1"]

    static = {**NO_REVIEWS, "not_agentic": {"arxiv:1": "reason"}}
    assigned, report = assign_benchmark_axes([row], lexicon, static)
    assert assigned["arxiv:1"]["axes"]["interaction"] == "single_turn"
    assert report["agent_candidates"] == []

    agent = {**NO_REVIEWS, "agentic": {"arxiv:1": "x"}}
    axes = axes_of(row, agent)
    assert (axes["interaction"], axes["skill"]) == ("agentic", "tool_use")


@pytest.mark.parametrize(
    "label", ["AI Scientist", "productivity", "research planning", "FunctionCalling"]
)
def test_subject_label_alone_waits_for_a_review_of_its_interaction(label):
    row = record(categories=[label], text="A dataset of recorded questions.")
    lexicon = load_axis_lexicon()
    assigned, report = assign_benchmark_axes([row], lexicon, NO_REVIEWS)
    assert assigned["arxiv:1"]["axes"]["interaction"] == "unknown"
    assert report["agent_candidates"] == ["arxiv:1"]

    static = {**NO_REVIEWS, "not_agentic": {"arxiv:1": "reason"}}
    assigned, _ = assign_benchmark_axes([row], lexicon, static)
    assert assigned["arxiv:1"]["axes"]["interaction"] == "single_turn"
    assert assigned["arxiv:1"]["axes_basis"] == "reviewed"


@pytest.mark.parametrize("scene", ["Robotics", "worldmodel", "Imitation learning", "Planning"])
@pytest.mark.parametrize("other", ["search", "retrieval", "Information retrieval", "grounding"])
def test_topic_label_beside_a_static_label_is_not_an_agent(scene, other):
    row = record(categories=[scene, other], text="Answers questions about recorded scenes.")
    lexicon = load_axis_lexicon()
    assigned, report = assign_benchmark_axes([row], lexicon, NO_REVIEWS)
    assert assigned["arxiv:1"]["axes"]["interaction"] == "unknown"
    assert report["agent_candidates"] == ["arxiv:1"]


def test_only_labels_with_the_agentic_facet_make_a_record_agentic():
    lexicon = load_axis_lexicon()
    rows = []
    for label in lexicon["tokens"]:
        source, slash, plain = label.partition("/")
        scoped = slash and source in ("claire_radar", "llm_stats", "evalscope", "mteb")
        rows.append(
            record(
                key=label,
                source=source if scoped else "claire_radar",
                categories=[plain if scoped else label],
            )
        )
    assigned, _ = assign_benchmark_axes(rows, lexicon, NO_REVIEWS)
    for label, entry in lexicon["tokens"].items():
        agentic = assigned[label]["axes"]["interaction"] == "agentic"
        assert agentic == ("interaction:agentic" in entry["facets"]), label


def test_static_function_calling_keeps_its_skill():
    row = record(source="evalscope", categories=["FunctionCalling"], text="Predicts one call.")
    axes = axes_of(row, {**NO_REVIEWS, "not_agentic": {"arxiv:1": "reason"}})
    assert (axes["skill"], axes["interaction"]) == ("tool_use", "single_turn")


def test_review_outranks_an_agent_label():
    row = record(categories=["Agents"], text="Scores generated video.")
    reviews = {**NO_REVIEWS, "not_agentic": {"arxiv:1": "reason"}}
    assigned, _ = assign_benchmark_axes([row], load_axis_lexicon(), reviews)
    assert assigned["arxiv:1"]["axes"]["interaction"] == "single_turn"
    assert assigned["arxiv:1"]["axes_basis"] == "reviewed"


def test_robot_agent_reads_its_scene_beside_a_general_vision_label():
    row = record(categories=["Multimodal", "Robotics & Embodied AI"], text="Robot policies.")
    axes = axes_of(row, {**NO_REVIEWS, "agentic": {"arxiv:1": "x"}})
    assert (axes["skill"], axes["modality"]) == ("tool_use", "spatial_embodied")


@pytest.mark.parametrize(
    ("categories", "text", "modality"),
    [
        (["Autonomous Driving", "Multimodal"], "Video question answering for driving.", "video"),
        (["Vision & 3D"], "Questions about 300 long videos.", "video"),
        (["Vision & 3D"], "Tracking animals in omnidirectional video.", "video"),
        (["Vision & 3D"], "Audio-video-text retrieval over 300 videos.", "multimodal"),
        (["Vision & 3D"], "Detection in tabular, video and image features.", "multimodal"),
        (["Vision & 3D"], "Locates a target in a video with a reference image.", "multimodal"),
        (["Vision & 3D"], "Links cues across multi-image sequences and videos.", "multimodal"),
    ],
)
def test_video_under_a_general_vision_label(categories, text, modality):
    assert axes_of(record(categories=categories, text=text))["modality"] == modality


@pytest.mark.parametrize(
    "text",
    [
        "Evaluates text-to-image models on 200 prompts, scored by a trained judge.",
        "Attacks on image-to-video systems through visual prompts.",
        "Video generation from start frames and text prompts.",
        "Text-to-video retrieval over camera traps.",
    ],
)
def test_generated_media_waits_for_a_review_of_the_input(text):
    row = record(categories=["Vision & 3D"], text=text)
    assigned, report = assign_benchmark_axes([row], load_axis_lexicon(), NO_REVIEWS)
    assert assigned["arxiv:1"]["axes"]["modality"] == "image"  # what the label says
    assert report["input_candidates"] == ["arxiv:1"]
    reviewed = {**NO_REVIEWS, "modality": {"arxiv:1": "text"}}
    assigned, report = assign_benchmark_axes([row], load_axis_lexicon(), reviewed)
    assert assigned["arxiv:1"]["axes"]["modality"] == "text"
    assert assigned["arxiv:1"]["axes_basis"] == "reviewed"
    assert report["input_candidates"] == []


def test_input_label_does_not_outvote_a_visual_generation_label():
    # VBench's OpenCompass columns: `Multimodal` is a first-level dimension and
    # weighs more than its `Visual Generation` card tag.
    row = record(
        key="opencompass:1",
        source="opencompass_hub",
        source_metadata={
            "opencompass_hub": {
                "dimensions": ["多模态", "Multimodal"],
                "basic_tags": [],
                "card_tags": ["视觉生成", "Visual Generation"],
            }
        },
    )
    assert axes_of(row)["skill"] == "generation"


@pytest.mark.parametrize(
    ("categories", "text", "skill"),
    [
        (["Vision & 3D"], "Evaluates text-to-image models on counting.", "generation"),
        (["Vision & 3D"], "Evaluates video generation models on physics.", "generation"),
        (["Vision & 3D"], "A judge benchmark for text-to-image reward models.", "perception"),
        (["Vision & 3D"], "Questions about charts and diagrams.", "perception"),
        (
            ["multimodal", "psychology", "creativity"],
            "Emotion recognition in dialogue.",
            "perception",
        ),
    ],
)
def test_input_label_alone_yields_to_a_described_generation_task(categories, text, skill):
    assert axes_of(record(categories=categories, text=text))["skill"] == skill


def test_reading_text_in_images_is_perception_in_llm_stats():
    row = record(source="llm_stats", categories=["multimodal", "text-to-image", "vision"])
    assert axes_of(row)["skill"] == "perception"


def test_text_to_image_source_column_names_the_output():
    row = record(source="evalscope", categories=["TextToImage"], modality="image")
    assert axes_of(row)["modality"] == "text"


def test_new_source_modality_is_reported_and_does_not_stop_the_build():
    row = record(source="llm_stats", categories=["code"], modality="code")
    assigned, report = assign_benchmark_axes([row], load_axis_lexicon(), NO_REVIEWS)
    assert assigned["arxiv:1"]["axes"]["modality"] == "text"
    assert report["unmapped_labels"] == {"llm_stats: modality=code": 1}


def test_model_report_text_is_read_without_its_provenance():
    listed = "Listed in the Agent Studies safety study (snapshot retrieved 2026-12-16). "
    rest = " Not yet curated: protocol and task set have not been checked."

    def report_of(text):
        row = record(source="model_reports", categories=["safety"], text=listed + text + rest)
        assigned, report = assign_benchmark_axes([row], load_axis_lexicon(), NO_REVIEWS)
        return assigned["arxiv:1"]["axes"]["interaction"], report["agent_candidates"]

    assert report_of("Computer-use agents handle mail.") == ("agentic", [])
    assert report_of("Web agents handle mail.") == ("single_turn", ["arxiv:1"])
    assert report_of("A refusal benchmark with 440 prompts.") == ("single_turn", [])


def test_reviewed_interaction_is_marked_reviewed():
    row = record(categories=["Language & Knowledge"], text="Evaluates agents on office work.")
    reviewed = {**NO_REVIEWS, "agentic": {"arxiv:1": "x"}}
    assigned, _ = assign_benchmark_axes([row], load_axis_lexicon(), reviewed)
    assert assigned["arxiv:1"]["axes_basis"] == "reviewed"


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
        {"modality": {"text": ["arxiv:1"], "image": ["arxiv:1"]}},
        {"agentic": {"arxiv:1": "x"}, "not_agentic": {"arxiv:1": "reason"}},
        {"agentic": {"arxiv:1": "x"}, "interaction": {"unknown": ["arxiv:1"]}},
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
def catalog():
    """Every record of the committed snapshots, with its axes and all reviews."""
    from benchmark_radar.catalog import normalize_snapshot, snapshot_source
    from benchmark_radar.leaderboard_snapshots import load_snapshots

    rows = [
        row
        for item in load_snapshots()["snapshots"]
        if (snapshot_source(item["id"]) or ("",))[0] in ("claire_radar", "harbor_hub")
        for row in normalize_snapshot(item)["source_records"]
    ]
    payload = yaml.safe_load(open("data/catalog/axis_reviews.yml", encoding="utf-8"))
    keys = {row["key"] for row in rows}
    reviews = {
        name: {key: value for key, value in payload[name].items() if key in keys}
        for name in ("axes", "agentic", "not_agentic")
    }
    for axis in ("subject", "skill", "modality", "interaction"):
        reviews[axis] = {
            key: value for value, listed in payload[axis].items() for key in listed if key in keys
        }
    assigned, _ = assign_benchmark_axes(rows, load_axis_lexicon(), {**NO_REVIEWS, **reviews})
    return rows, attach_benchmark_axes(rows, assigned), reviews


@pytest.fixture(scope="module")
def catalog_axes(catalog):
    return {row["name"]: row["axes"] for row in catalog[1] if row["source"] == "claire_radar"}


@pytest.mark.parametrize(
    "name", ["MR-LiDAR", "Embodied3DBench", "ERQA-Plus", "PaintBench", "NetlistBench"]
)
def test_robotics_label_does_not_make_a_static_task_agentic(catalog_axes, name):
    assert catalog_axes[name]["interaction"] == "single_turn"
    assert catalog_axes[name]["skill"] != "tool_use"


@pytest.mark.parametrize("name", ["Colosseum V2", "POINav-Bench", "RoboDojo"])
def test_robot_policies_are_agentic(catalog_axes, name):
    assert catalog_axes[name]["interaction"] == "agentic"
    assert catalog_axes[name]["modality"] == "spatial_embodied"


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


@pytest.mark.parametrize("name", ["X-Stream", "SENSE-VAD", "CrossView"])
def test_driving_video_records_read_video(catalog_axes, name):
    assert catalog_axes[name]["modality"] == "video"


@pytest.mark.parametrize(
    "name",
    [
        "SGR-Bench",
        "τ-Rec",
        "LayerRAG-Bench",
        "VAKRA",
        "OmniRouting",
        "MSI-Bench",
        "VibeMemBench",
        "WorldCupArena",
    ],
)
def test_reviewed_agent_records(catalog_axes, name):
    assert catalog_axes[name]["interaction"] == "agentic"


@pytest.mark.parametrize("name", ["CUE-Mem", "DyadMem", "DSV-Mem", "AgentJudgeBench"])
def test_motivation_only_records_stay_unknown_on_interaction(catalog_axes, name):
    assert catalog_axes[name]["interaction"] == "unknown"


def test_3dcodebench_and_sevra_claire_radar_axes(catalog_axes):
    assert catalog_axes["3DCodeBench"] == {
        "subject": "coding",
        "skill": "generation",
        "modality": "multimodal",
        "interaction": "single_turn",
        "goal": "capability",
    }
    assert catalog_axes["SEVRA-BENCH"] == {
        "subject": "cybersecurity",
        "skill": "tool_use",
        "modality": "text",
        "interaction": "agentic",
        "goal": "safety",
    }


def test_protocols_on_source_records(catalog):
    from pathlib import Path

    rows, _, reviews = catalog
    path = Path("data/catalog/evaluation_profiles.yml")
    keys = {r["key"] for r in rows} | {"model-reports:libero"}
    profiles = load_evaluation_profiles(path, keys)
    assigned, _ = assign_benchmark_axes(
        rows,
        load_axis_lexicon(),
        {
            **NO_REVIEWS,
            **reviews,
            "profiles": {k: v for k, v in profiles.items() if k.startswith("arxiv:")},
        },
    )
    by_name = {r["name"]: assigned[r["key"]].get("evaluation_profiles", []) for r in rows}
    assert by_name["DRIVESPATIAL"][0]["views"] == ["multi_view"]
    assert by_name["X-Stream"][0]["temporal"] == ["streaming_video"]
    assert [p["temporal"] for p in by_name["OVO-S-Bench"]] == [["video_clip"], ["streaming_video"]]
    assert by_name["SENSE-VAD"][0]["environment"] == ["offline"]
    assert by_name["Shift & Drift"][0]["loop"] == ["closed_loop"]
    assert "system" not in by_name["Shift & Drift"][0]
    assert by_name["ZDPShift"][0]["visual"] == ["stereo"]
    assert by_name["LoRFT"][0]["sensors"] == ["camera"]
    assert by_name["ObsDriveBench"][0]["sensors"] == ["camera", "lidar", "radar"]
    assert by_name["CrossView"][0]["spatial"] == ["spatial_inference"]
    assert "temporal" not in by_name["AD-Diff Bench"][0]
    assert by_name["AD-Diff Bench"][0]["loop"] == ["open_loop"]
    cohub = assigned["arxiv:2609.34782"]
    assert cohub["axes"]["skill"] == "composite"
    assert cohub["evaluation_profiles"][0]["environment"] == ["simulator"]
    assert [p["environment"] for p in by_name["DuoBench"]] == [["simulator"], ["physical_robot"]]
    touch = by_name["TouchSafeBench"]
    assert len(touch) == 2
    for profile in touch:
        assert profile["views"] == ["multi_view"]
        assert profile["temporal"] == ["video_clip"]
        assert profile["environment"] == ["offline"]
        assert "fixed_external" not in profile["placement"]
    assert "exocentric" in touch[1]["viewpoint"]
    assert by_name["DuoBench"][1]["loop"] == ["real_world"]
    closed_sim = {
        key
        for key, settings in profiles.items()
        if any(
            "simulator" in p.get("environment", []) and "closed_loop" in p.get("loop", [])
            for p in settings
        )
    }
    assert {
        "arxiv:2609.07047",
        "arxiv:2609.34782",
        "arxiv:2606.17833",
        "model-reports:libero",
    } <= closed_sim
    assert "arxiv:2605.31196" not in closed_sim


@pytest.mark.parametrize(
    "setting",
    [
        {"environment": ["typo"]},
        {"unknown_field": ["simulator"]},
        {"loop": ["open_loop"], "system": ["agentic_driving"]},
    ],
)
def test_reject_invalid_protocol(tmp_path, setting):
    path = tmp_path / "evaluation_profiles.yml"
    path.write_text(
        yaml.safe_dump(
            {
                "schema_version": 1,
                "facets": {
                    "environment": ["simulator"],
                    "loop": ["open_loop"],
                    "system": ["agentic_driving"],
                },
                "profiles": {"a": [{"evidence": "test", **setting}]},
            }
        )
    )
    with pytest.raises(CatalogError, match="invalid|feedback"):
        load_evaluation_profiles(path, {"a"})


def test_no_record_is_lost_and_each_takes_one_value_on_each_axis(catalog):
    rows, classified, _ = catalog
    assert [row["key"] for row in classified] == [row["key"] for row in rows]
    for before, after in zip(rows, classified, strict=True):
        assert {key: after[key] for key in before} == before
        assert set(after["axes"]) == set(AXES)
        assert all(value in AXES[axis] for axis, value in after["axes"].items())


def test_every_review_reaches_its_record(catalog):
    _, classified, reviews = catalog
    axes = {row["key"]: row["axes"] for row in classified}
    for axis in ("subject", "skill", "modality", "interaction"):
        assert all(axes[key][axis] == value for key, value in reviews[axis].items())
    for key, entry in reviews["axes"].items():
        assert all(axes[key][axis] == value for axis, value in entry.items() if axis != "basis")
    for key in set(reviews["agentic"]) - set(reviews["axes"]):
        assert axes[key]["interaction"] == "agentic"


@pytest.mark.parametrize(
    "text", ["Evaluates multi-turn dialogues.", "Scores responses in multi-turn conversations."]
)
def test_plural_multi_turn_descriptions_are_multi_turn(text):
    # MT-Bench-101 and HealthBench describe themselves in the plural.
    assert axes_of(record(categories=["Language & Knowledge"], text=text))["interaction"] == (
        "multi_turn"
    )


def test_code_generation_label_is_generation_unless_an_agent_writes_the_code():
    # PLSQLBench: `Code generation` beside `Factuality`.
    static = record(categories=["Code & Software", "Code generation", "Factuality"])
    assert axes_of(static)["skill"] == "generation"
    agent = record(categories=["Code generation", "Coding Agents"])
    assert axes_of(agent)["skill"] == "tool_use"
