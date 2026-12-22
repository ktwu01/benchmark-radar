"""Coverage and schema checks for the Agent Studies cybersecurity tag map."""

from __future__ import annotations

import json
from pathlib import Path

import yaml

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


def test_a_reviewed_benchmark_is_known_by_its_own_artifacts_only():
    # The registry has only the papers of the first two. ExploitGym's website and
    # the system card that the study cites are not its artifacts.
    links = {
        record["key"].removeprefix("model-reports:"): record["radar_links"]
        for record in apply_radar_identity(
            [
                {"key": f"model-reports:{name}"}
                for name in ("cyberbingym", "last_secure_code_benchmark_lscbench", "exploitgym")
            ],
            TAG_PATH,
        )
    }
    assert "https://github.com/sunblaze-ucb/cyberbingym" in links["cyberbingym"]
    assert (
        "https://github.com/alibaba/last-secure-code-benchmark"
        in links["last_secure_code_benchmark_lscbench"]
    )
    assert links["exploitgym"] == ["https://arxiv.org/pdf/2605.11086"]
