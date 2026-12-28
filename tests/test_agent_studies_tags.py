"""Coverage and schema checks for the Agent Studies cybersecurity tag map."""

from __future__ import annotations

import json
from pathlib import Path

import yaml

from benchmark_radar.catalog import artifact_identifier
from benchmark_radar.catalog_reports import apply_radar_identity

ROOT = Path(__file__).resolve().parents[1]
TAG_PATH = ROOT / "data/external/agent_studies_cybersecurity_tags.json"
STUDY_PATH = ROOT / "data/external/agent_studies_cybersecurity_benchmarks.json"
REGISTRY_PATH = ROOT / "data/model_cards.yml"


def test_every_agent_studies_cybersecurity_benchmark_has_structured_tags():
    tags = json.loads(TAG_PATH.read_text(encoding="utf-8"))
    study = json.loads(STUDY_PATH.read_text(encoding="utf-8"))
    registry = yaml.safe_load(REGISTRY_PATH.read_text(encoding="utf-8"))["benchmarks"]
    registry_ids = {entry["id"] for entry in registry}
    source_ids = {entry["id"] for entry in study["records"]}
    tagged_ids = {entry["id"] for entry in tags["records"]}

    assert tags["schema_version"] == 1
    assert tags["source"]["tag_format"] == "dimension:value"
    assert len(source_ids) == 116
    assert tagged_ids == source_ids
    assert len(tags["records"]) == 116
    assert len({entry["registry_id"] for entry in tags["records"]}) == 116
    assert {entry["registry_id"] for entry in tags["records"]} <= registry_ids

    dimensions = set(tags["dimensions"])
    assert dimensions == {
        "study_family",
        "activity",
        "orientation",
        "target",
        "environment",
        "language",
    }
    for entry in tags["records"]:
        assert entry["tags"]
        assert entry["dimensions"]["study_family"] == ["cybersecurity"]
        assert set(entry["tags"]) == {
            f"{dimension}:{value}"
            for dimension, values in entry["dimensions"].items()
            for value in values
        }
        assert all(tag.count(":") == 1 for tag in entry["tags"])
        assert all(tag.split(":", 1)[0] in dimensions for tag in entry["tags"])
        assert all(value for values in entry["dimensions"].values() for value in values)


def test_every_reviewed_benchmark_names_its_agent_studies_record():
    # The key a Radar sighting of the entry has: source, study and entry id.
    tags = json.loads(TAG_PATH.read_text(encoding="utf-8"))["records"]
    records = [{"key": f"model-reports:{entry['registry_id']}"} for entry in tags]
    keyed = apply_radar_identity([*records, {"key": "model-reports:unrelated"}], TAG_PATH)
    assert [record.get("radar_keys") for record in keyed] == [
        *([f"radar:agent studies:cybersecurity-agent-benchmarks:{entry['id']}"] for entry in tags),
        None,
    ]


def test_a_reviewed_benchmark_is_known_by_its_own_links_only():
    names = ("cyberbingym", "last_secure_code_benchmark_lscbench", "livecvebench", "exploitgym")
    keyed = apply_radar_identity([{"key": f"model-reports:{name}"} for name in names], TAG_PATH)
    cyberbingym, last_secure, livecvebench, exploitgym = (set(row["radar_links"]) for row in keyed)
    # The registry has only the papers of these three.
    assert "https://github.com/sunblaze-ucb/cyberbingym" in cyberbingym
    assert "https://github.com/alibaba/last-secure-code-benchmark" in last_secure
    assert "https://github.com/livecvebench/LiveCVEBench-Preview" in livecvebench
    # Not the author's page, and not the system card that reports a score.
    assert exploitgym == {
        "https://arxiv.org/pdf/2605.11086",
        "https://www.cybergym.io/exploitgym/",
    }


def test_every_artifact_in_the_study_is_used_or_known_to_be_another_work():
    # After a refresh of the study, look at each new link that this names.
    study = json.loads(STUDY_PATH.read_text(encoding="utf-8"))["records"]
    tags = json.loads(TAG_PATH.read_text(encoding="utf-8"))["records"]
    keyed = apply_radar_identity(
        [{"key": f"model-reports:{entry['registry_id']}"} for entry in tags], TAG_PATH
    )
    used = {entry["id"]: set(row["radar_links"]) for entry, row in zip(tags, keyed, strict=True)}
    assert {
        source["url"]
        for entry in study
        for source in entry["sources"]
        if artifact_identifier(source["url"]) and source["url"] not in used[entry["id"]]
    } == {
        "https://arxiv.org/pdf/2505.04843",  # Experiments in CAGE Challenge 4.
        "https://github.com/livecvebench/CVE-Factory",  # What built LiveCVEBench's tasks.
    }
