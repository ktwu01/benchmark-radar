"""Aider's three leaderboards as a catalog source (#1317)."""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import reshape_aider as reshape  # noqa: E402

from benchmark_radar.catalog import _observation  # noqa: E402


def test_committed_snapshot_is_the_reshape_of_the_committed_upstream_files():
    benchmarks, scores, dropped = reshape.reshape()
    assert [row["benchmark_id"] for row in benchmarks] == ["polyglot", "edit", "refactor"]
    assert len(scores) == 177
    counts = {b: sum(1 for row in scores if row["benchmark_id"] == b) for b in reshape.LEADERBOARDS}
    assert counts == {"polyglot": 69, "edit": 95, "refactor": 13}
    # Every drop is a run over a different exercise set than its leaderboard's.
    assert len(dropped) == 4
    assert all("exercises, not" in line for line in dropped)
    for rows, path in ((benchmarks, reshape.BENCHMARKS), (scores, reshape.SCORES)):
        with path.open(encoding="utf-8", newline="") as handle:
            assert list(csv.DictReader(handle)) == rows


def test_each_leaderboard_keeps_its_own_score_field_and_scale():
    benchmarks, scores, _ = reshape.reshape()
    fields = {row["benchmark_id"]: json.loads(row["extra_json"]) for row in benchmarks}
    assert fields["polyglot"]["score_field"] == "pass_rate_2"
    assert fields["edit"]["score_field"] == "pass_rate_2"
    assert fields["refactor"]["score_field"] == "pass_rate_1"
    assert all(row["max_score"] == "100" and row["unit"] == "percent" for row in benchmarks)
    assert all(0 <= float(row["benchmark_score"]) <= 100 for row in scores)
    # An organization comes only from the reviewed identity file (#1366).
    identity = reshape.yaml.safe_load(reshape.IDENTITY.read_text(encoding="utf-8"))
    for row in scores:
        label = row["protocol"].split(" · ")[0].removeprefix("as Aider labels it: ")
        expected = identity["mapped"].get(label, {}).get("organization", "")
        assert row["organization_name"] == expected
    assert all(row["measured_by"] == "Aider" and row["self_reported"] == "false" for row in scores)


def test_only_a_run_over_a_different_exercise_set_is_dropped(tmp_path, monkeypatch):
    """Review on #1366: a run at most two exercises short is the same
    instrument and is kept, saying how many it covered; a run far short of
    the set is a different denominator and is dropped."""
    runs = [
        {
            "dirname": "full",
            "model": "m",
            "test_cases": 89,
            "pass_rate_1": 50.0,
            "date": "2024-05-04",
        },
        {
            "dirname": "part",
            "model": "m",
            "test_cases": 88,
            "pass_rate_1": 60.0,
            "date": "2024-05-05",
        },
        {
            "dirname": "far",
            "model": "m",
            "test_cases": 83,
            "pass_rate_1": 70.0,
            "date": "2024-05-05",
        },
        {
            "dirname": "blank",
            "model": "m",
            "test_cases": 89,
            "pass_rate_1": None,
            "date": "2024-05-06",
        },
    ]
    (tmp_path / "refactor.yml").write_text(json.dumps(runs), encoding="utf-8")
    monkeypatch.setattr(reshape, "IN_DIR", tmp_path)
    monkeypatch.setattr(
        reshape, "LEADERBOARDS", {"refactor": ("refactor.yml", "R", "metric", "pass_rate_1", 89)}
    )
    identity = tmp_path / "identity.yml"
    identity.write_text("mapped: {}\nunmapped: {m: no other catalog source records this model}\n")
    monkeypatch.setattr(reshape, "IDENTITY", identity)
    _, scores, dropped = reshape.reshape()
    assert [row["run_id"] for row in scores] == ["full", "part"]
    assert [row["model_id"] for row in scores] == ["m", "m"]
    assert not scores[0]["protocol"].endswith("exercises")
    assert scores[1]["protocol"].endswith(" · 88 of 89 exercises")
    assert dropped == [
        "refactor: far: 83 exercises, not 89",
        "refactor: blank: no numeric pass_rate_1",
    ]


def _row(**extra: str) -> dict[str, str]:
    row = {
        "benchmark_id": "b",
        "model_id": "m1",
        "model_name": "Model 1",
        "benchmark_score": "50",
        "announcement_date": "2024-01-01",
    }
    row.update(extra)
    return row


def test_a_run_date_dates_the_observation_by_the_day_it_was_measured():
    obs = _observation(
        _row(score_date="2024-06-01", measured_by="Aider", self_reported="false"),
        key="aider:b",
        series_id="aider:b:default",
        crawled_at="2026-11-27T15:40:00Z",
        source="aider",
    )
    assert obs["reported_date"] == "2024-06-01"
    assert obs["date_precision"] == "measurement"
    assert obs["measured_by"] == "Aider"
    assert obs["reported_by"] == "third_party"


def test_a_row_without_a_run_date_keeps_the_model_announcement_date():
    obs = _observation(
        _row(),
        key="llm_stats:b",
        series_id="llm_stats:b:default",
        crawled_at="2026-08-17T00:00:00Z",
        source="llm_stats",
    )
    assert obs["reported_date"] == "2024-01-01"
    assert obs["date_precision"] == "model_announcement"
    assert obs["measured_by"] is None


def test_the_site_shards_carry_the_three_leaderboards():
    index = json.loads(Path("site/data/benchmark-index.json").read_text(encoding="utf-8"))
    by_key = {
        record["key"]: record for record in index["benchmarks"] if record["source"] == "aider"
    }
    assert sorted(by_key) == ["aider:edit", "aider:polyglot", "aider:refactor"]
    slug = by_key["aider:refactor"]["slug"]
    shard = json.loads(Path(f"site/data/benchmarks/{slug}.json").read_text(encoding="utf-8"))
    rows = shard["scores_by_source"]["aider"]["rows"]
    assert len(rows) == 13
    assert all(
        row["measured_by"] == "Aider" and row["date_precision"] == "measurement" for row in rows
    )


def test_an_upstream_file_with_changed_bytes_is_refused(tmp_path, monkeypatch):
    # edit_leaderboard.yml mixes CRLF and LF lines; a copy that normalized
    # them parses identically but is no longer upstream's file.
    original = (reshape.IN_DIR / "edit_leaderboard.yml").read_bytes()
    assert b"\r\n" in original
    for name in reshape.UPSTREAM_SHA256:
        (tmp_path / name).write_bytes((reshape.IN_DIR / name).read_bytes())
    (tmp_path / "edit_leaderboard.yml").write_bytes(original.replace(b"\r\n", b"\n"))
    monkeypatch.setattr(reshape, "IN_DIR", tmp_path)
    with pytest.raises(SystemExit, match="edit_leaderboard.yml is not upstream"):
        reshape.reshape()


def test_runs_are_observations_not_models():
    series = {
        json.loads(line)["series_id"]: json.loads(line)
        for line in Path("data/catalog/aider_score_series.jsonl").read_text().splitlines()
    }
    polyglot = series["aider:polyglot:default"]
    assert polyglot["unit"] == "percent"
    # 69 runs of 68 models (#1366): the run is the observation, and model_id
    # Aider's own label for the checkpoint and configuration it ran, so the
    # one label run in two edit formats counts once.
    assert polyglot["observation_count"] == 69
    assert polyglot["score_summary"]["model_count"] == 68
    assert polyglot["score_summary"]["model_count_basis"] == "source_model_id"


def test_two_runs_of_one_model_say_which_setting_made_each_score():
    _, scores, _ = reshape.reshape()
    qwen = sorted(
        (row["benchmark_score"], row["protocol"])
        for row in scores
        if row["benchmark_id"] == "polyglot" and row["model_name"] == "Qwen2.5-Coder-32B-Instruct"
    )
    assert qwen == [
        (
            "16.4",
            "as Aider labels it: Qwen2.5-Coder-32B-Instruct · edit format whole · aider 0.69.2.dev",
        ),
        (
            "8.0",
            "as Aider labels it: Qwen2.5-Coder-32B-Instruct · edit format diff · aider 0.69.2.dev",
        ),
    ]
    assert all(" · edit format " in row["protocol"] for row in scores)


def test_aider_licence_ships_with_the_third_party_notices():
    notices = Path("LICENSE-CONTENT.md").read_text(encoding="utf-8")
    licence = (reshape.IN_DIR / "LICENSE.txt").read_text(encoding="utf-8").strip("\n")
    assert reshape.COMMIT in notices
    assert licence in notices


def _catalog_with(tmp_path, *rows):
    catalog = tmp_path / "catalog"
    catalog.mkdir()
    (catalog / "llm_stats_score_observations.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
    )
    return catalog


def test_a_model_is_mapped_only_through_a_record_another_source_holds(tmp_path, monkeypatch):
    """Review on #1366: an Aider model joins the matrix only when another
    cited source records it, by id or name, as exactly one model."""
    catalog = _catalog_with(
        tmp_path,
        {
            "model_id": "claude-3-5-sonnet-20241022",
            "model_name": "Claude 3.5 Sonnet",
            "organization": "Anthropic",
        },
        {"model_id": "o3", "model_name": "o3", "organization": "OpenAI"},
        {
            "model_id": "llama-3.1-8b-instruct",
            "model_name": "Llama 3.1 8B Instruct",
            "organization": "Meta",
        },
        {"model_id": "x", "model_name": "llama-3.1-8b-instruct", "organization": "Meta"},
    )
    runs = {
        "polyglot": [
            {"model": "claude-3-5-sonnet-20241022"},
            {"model": "o3 (high)"},
            {"model": "llama-3.1-8b-instruct"},
            {"model": "DeepSeek R1 + claude-3-5-sonnet-20241022"},
            {"model": "o1", "editor_model": "gpt-4o"},
            {"model": "chatgpt-4o-latest (2025-03-29)"},
            {"model": "Quasar Alpha"},
        ]
    }
    monkeypatch.setattr(reshape, "_runs", lambda: runs)

    identity = reshape.build_identity(catalog)

    assert identity["mapped"] == {
        "claude-3-5-sonnet-20241022": {
            "organization": "Anthropic",
            "model_name": "Claude 3.5 Sonnet",
            "matched_on": "name",
            "evidence": {
                "source": "llm_stats",
                "model_id": "claude-3-5-sonnet-20241022",
                "model_name": "Claude 3.5 Sonnet",
            },
        },
        "o3 (high)": {
            "organization": "OpenAI",
            "model_name": "o3",
            "matched_on": "name without setting",
            "evidence": {"source": "llm_stats", "model_id": "o3", "model_name": "o3"},
        },
    }
    reasons = identity["unmapped"]
    assert reasons["llama-3.1-8b-instruct"].startswith("the catalog records it as more than one")
    assert reasons["DeepSeek R1 + claude-3-5-sonnet-20241022"].startswith("architect pair")
    assert reasons["o1"].startswith("architect pair")
    assert reasons["chatgpt-4o-latest (2025-03-29)"].startswith("moving alias")
    assert reasons["Quasar Alpha"] == "no other catalog source records this model"


def test_a_dated_checkpoint_maps_only_to_a_record_of_the_same_checkpoint(tmp_path, monkeypatch):
    """#1409: the "+" in "Command R+" is part of one name, not an architect
    pair. Its "(08-24)" names a checkpoint, and LLM Stats records only the
    04-24 one, so it stays unmapped; "Mistral Large 2 (2407)" maps because
    the record's model ID names 2407."""
    catalog = _catalog_with(
        tmp_path,
        {
            "model_id": "command-r-plus-04-2024",
            "model_name": "Command R+",
            "organization": "Cohere",
        },
        {
            "model_id": "mistral-large-2-2407",
            "model_name": "Mistral Large 2",
            "organization": "Mistral",
        },
        {
            "model_id": "00000000-0000-0000-0000-000000000528",
            "model_name": "DeepSeek R1",
            "organization": "DeepSeek",
        },
    )
    runs = {
        "edit": [
            {"model": "Command R+ (08-24)"},
            {"model": "Mistral Large 2 (2407)"},
            {"model": "DeepSeek R1 (0528)"},
        ]
    }
    monkeypatch.setattr(reshape, "_runs", lambda: runs)

    identity = reshape.build_identity(catalog)

    assert identity["unmapped"]["Command R+ (08-24)"].startswith("dated checkpoint")
    assert identity["mapped"]["Mistral Large 2 (2407)"]["organization"] == "Mistral"
    # Codex on #1430: "(0528)" has no readable month and year, so even an ID
    # whose digits contain 0528 does not match it.
    assert identity["unmapped"]["DeepSeek R1 (0528)"].startswith("dated checkpoint")


def test_a_checkpoint_matches_however_the_month_and_year_are_spelled():
    """Codex on #1430: "08-24" is the same month as an ID's "08-2024"."""
    assert reshape.year_months("(08-24)") == {(2024, 8)}
    assert reshape.year_months("command-r-plus-08-2024") == {(2024, 8)}
    assert (2024, 8) in reshape.year_months("model-2024-08")
    assert reshape.year_months("(2407)") == {(2024, 7)}
    assert (2024, 7) in reshape.year_months("mistral-large-2-2407")
    assert (2024, 8) not in reshape.year_months("command-r-plus-04-2024")
    # Codex on #1430: a full date's day is not read as a year.
    assert reshape.year_months("command-r-plus-2025-08-24") == {(2025, 8)}
    assert reshape.year_months("model-20250824") == {(2025, 8)}
    # Codex on #1430: digits inside an opaque ID are not a date.
    assert reshape.year_months("025ec6b6-df4a-449f-9a03-24e4388d6863") == set()
    assert reshape.year_months("025ec6b6-df4a-2403-9a03-24e4388d6863") == set()


def test_a_run_missing_from_the_reviewed_identity_file_stops_the_reshape(tmp_path, monkeypatch):
    # A new upstream model must be reviewed into the identity file first.
    (tmp_path / "refactor.yml").write_text(
        json.dumps(
            [
                {
                    "dirname": "r",
                    "model": "new",
                    "test_cases": 89,
                    "pass_rate_1": 1.0,
                    "date": "2024-05-04",
                }
            ]
        ),
        encoding="utf-8",
    )
    identity = tmp_path / "identity.yml"
    identity.write_text("mapped: {}\nunmapped: {}\n", encoding="utf-8")
    monkeypatch.setattr(reshape, "IN_DIR", tmp_path)
    monkeypatch.setattr(reshape, "IDENTITY", identity)
    monkeypatch.setattr(
        reshape, "LEADERBOARDS", {"refactor": ("refactor.yml", "R", "metric", "pass_rate_1", 89)}
    )
    with pytest.raises(SystemExit, match="'new' is not in"):
        reshape.reshape()


def test_mapped_runs_join_the_models_matrix():
    """Review on #1366: before, none of the Aider rows reached models.json."""
    models = json.loads(Path("site/data/models.json").read_text(encoding="utf-8"))
    records = models["models"] if isinstance(models, dict) else models
    values = records.values() if isinstance(records, dict) else records
    with_aider = [m for m in values if "aider" in json.dumps(m.get("provenance_sources") or [])]
    assert len(with_aider) >= 40


def test_checkpoints_the_catalog_names_alike_stay_distinct_models():
    """Review on #1366: two GPT-4o checkpoints share the catalog's display
    name, but each keeps Aider's own label as its model_id."""
    _, scores, _ = reshape.reshape()
    gpt4o = {
        (row["model_id"], row["model_name"])
        for row in scores
        if row["model_id"] in {"gpt-4o-2024-05-13", "gpt-4o-2024-08-06"}
    }
    assert gpt4o == {("gpt-4o-2024-05-13", "GPT-4o"), ("gpt-4o-2024-08-06", "GPT-4o")}
    assert all(
        row["model_id"] == row["protocol"].split(" · ")[0].removeprefix("as Aider labels it: ")
        for row in scores
    )
