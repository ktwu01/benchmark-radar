from pathlib import Path

import pytest
import yaml

from benchmark_radar.priority_organizations import (
    PriorityOrganizationRegistryError,
    load_priority_github_organizations,
)


def _write_registry(path: Path, organizations: list[dict]) -> Path:
    path.write_text(
        yaml.safe_dump({"schema_version": 1, "organizations": organizations}, sort_keys=False),
        encoding="utf-8",
    )
    return path


def _organizations(count: int = 300) -> list[dict]:
    return [
        {"login": f"ai-lab-{index}", "tier": "priority", "display_name": f"AI Lab {index}"}
        for index in range(count)
    ]


def test_priority_organization_registry_loads_300_public_logins(tmp_path):
    registry = _write_registry(tmp_path / "organizations.yml", _organizations())

    loaded = load_priority_github_organizations(registry)

    assert len(loaded) == 300
    assert loaded[0] == {
        "login": "ai-lab-0",
        "tier": "priority",
        "display_name": "AI Lab 0",
    }


def test_priority_organization_registry_rejects_insufficient_entries(tmp_path):
    registry = _write_registry(tmp_path / "organizations.yml", _organizations(299))

    with pytest.raises(PriorityOrganizationRegistryError, match="at least 300"):
        load_priority_github_organizations(registry)


def test_priority_organization_registry_rejects_duplicate_or_invalid_tier(tmp_path):
    entries = _organizations()
    entries[1]["login"] = entries[0]["login"].upper()
    registry = _write_registry(tmp_path / "duplicate.yml", entries)

    with pytest.raises(PriorityOrganizationRegistryError, match="Duplicate organization"):
        load_priority_github_organizations(registry)

    entries = _organizations()
    entries[0]["tier"] = "unknown"
    registry = _write_registry(tmp_path / "tier.yml", entries)

    with pytest.raises(PriorityOrganizationRegistryError, match="invalid tier"):
        load_priority_github_organizations(registry)


def test_the_configured_caps_reach_every_registered_organization():
    # The collector keeps only the first max_organizations entries and stops at
    # max_requests, so a cap below the registry size silently drops the newest
    # additions (#406).
    config = yaml.safe_load(Path("config.yml").read_text(encoding="utf-8"))
    settings = config["sources"]["github_organizations"]
    tiers = set(settings["tiers"])
    registry = load_priority_github_organizations(settings["registry_path"])
    watched = [entry for entry in registry if entry["tier"] in tiers]
    assert len(watched) == len(registry)
    assert settings["max_organizations"] >= len(watched)
    # Every organization needs at least its first page.
    assert settings["max_requests"] >= len(watched)


def test_every_later_addition_records_its_review():
    # review_policy: add new organizations only through an evidence-backed
    # review. Entries after the generated set name their issue and basis.
    payload = yaml.safe_load(
        Path("data/priority_github_organizations.yml").read_text(encoding="utf-8")
    )
    later = [row for row in payload["organizations"] if row["added_at"] != payload["generated_at"]]
    assert later
    for row in later:
        evidence = row["selection_evidence"]
        assert evidence["issue"].startswith("https://github.com/ktwu01/benchmark-radar/issues/")
        assert evidence["review_basis"].strip()
        assert evidence["sample_repositories"]
        for repo in evidence["sample_repositories"]:
            assert repo["full_name"].split("/")[0].casefold() == row["login"].casefold()
            assert repo["url"] == f"https://github.com/{repo['full_name']}"
