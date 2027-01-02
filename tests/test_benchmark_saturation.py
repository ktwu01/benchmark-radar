"""The Benchmark Saturation study as a catalog source (#636)."""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import reshape_benchmark_saturation as reshape  # noqa: E402

UPSTREAM = Path("data/leaderboard_snapshots/benchmark_saturation/manual_annotation_data.csv")


def test_entries_read_each_model_and_score_as_written():
    text = (
        "GPT 4: 87.5; \nCommand R: 85.4;\nKImi K2 - Base 85.32;\nGPT-5.2 (Pro) 29.2%;\n"
        "no score; Gpt 5 thinking ~: 89.0; Gpt-5-main ~ 84.8%"
    )
    assert reshape.entries(text) == [
        ("GPT 4", "87.5"),
        ("Command R", "85.4"),
        ("KImi K2 - Base", "85.32"),
        ("GPT-5.2 (Pro)", "29.2"),
        None,
        # Approximate values are not recorded as exact scores.
        None,
        None,
    ]


@pytest.mark.parametrize(
    ("annotation", "name", "value"),
    [
        # The annotation names the same model: the score is attributable.
        ("o3: 99.2\nGrok-4: 99", "o3", "99.2"),
        # Spacing, hyphens and case are not part of a name.
        ("Grok-4: 99.0", "grok 4", "99.0"),
        # Who made it, or the year a result was cited, does not change the model.
        ("Claude 3.5 Sonnet (Anthropic): 0.931", "Claude 3.5 Sonnet", "93.1"),
        ("J. Berman (2025) 79.6", "J. Berman", "79.6"),
        # SQuAD lines give EM / F1; the earlier score is not part of the name.
        ("IE-Net (ensemble): 90.939 / 93.214", "IE-Net (ensemble)", "93.214"),
        # An interval or a link after the score is not a setting.
        ("o3-2025-04-16        85.9  (-0.8 / +0.9)", "o3-2025-04-16", "85.9"),
        ("GLM 4.6: 82.9% (https://docs.z.ai/guides/llm/glm-4.6)", "GLM 4.6", "82.9"),
    ],
)
def test_a_name_the_annotation_writes_in_full_is_kept(annotation, name, value):
    assert reshape.annotation_check(annotation, name, value) is None


@pytest.mark.parametrize(
    ("annotation", "name", "value"),
    [
        # #1084's examples: the extracted name lost what told two models apart.
        ("Command R+ 85.4", "Command R", "85.4"),
        ("GPT-5 (high): 85.4", "GPT-5", "85.4"),
        ("Qwen 3 235B- A22B 0.8887", "Qwen 3", "88.87"),
        ("PaLM-540B (Few-Shot): 89.7\nPaLM-540B (One-Shot): 81.8", "PaLM-540B", "81.8"),
        # A note right after the score qualifies it.
        ("Claude 3 opus - 90.2 (1 shot)/ 89.5 (0 shot)", "Claude 3 opus", "90.2"),
        ("Gemma 3 27B (Google): 0.876 (Incorrect)", "Gemma 3 27B", "87.6"),
        # A score the annotation never puts after that name cannot be attributed.
        ("RAPTOR (collapsed tree) + GPT-4 82.6", "RAPTOR + GPT-4", "82.6"),
        ("Apex2        claude-4-5-sonnet        2025-10-15\n64.5%", "Apex2", "64.5"),
    ],
)
def test_a_name_that_lost_a_qualifier_is_not_attributed(annotation, name, value):
    assert reshape.annotation_check(annotation, name, value) is not None


def test_committed_scores_name_models_as_the_annotation_does():
    """Every committed score passes the name check against the upstream file,
    and no two positions of one benchmark share a name and a score."""
    with UPSTREAM.open(encoding="utf-8", newline="") as handle:
        rows = {row["ID"].strip(): row for row in csv.DictReader(handle) if row["ID"].strip()}
    column = next(key for key in next(iter(rows.values())) if key.startswith("Saturation Time"))
    with reshape.SCORES.open(encoding="utf-8", newline="") as handle:
        scores = list(csv.DictReader(handle))
    assert scores
    for score in scores:
        annotation = rows[score["benchmark_id"]][column]
        assert (
            reshape.annotation_check(annotation, score["model_name"], score["benchmark_score"])
            is None
        )
    pairs = [(s["benchmark_id"], s["model_name"], s["benchmark_score"]) for s in scores]
    assert len(pairs) == len(set(pairs))


def test_a_score_is_kept_only_when_the_text_and_the_column_agree():
    assert reshape.agrees("93.214", "93.2")
    assert reshape.agrees("93.011", "93")
    assert reshape.agrees("28.50", "28.5")
    assert not reshape.agrees("84.5", "0.845")
    assert not reshape.agrees("37.72", "")


def test_blank_rows_may_hold_only_spreadsheet_residue(tmp_path):
    source = tmp_path / "table.csv"
    header = ["ID", "Name", "Released Date", "top5_models_extracted", reshape.RESIDUE_COLUMN]
    with source.open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerow(["1", "GSM8K", "10/27/2021", "o3: 99.2", "49"])
        writer.writerow(["", "", "", "", "1512"])
    benchmarks, scores, dropped = reshape.reshape(source)
    assert [row["benchmark_id"] for row in benchmarks] == ["1"]
    # No numeric column to check "o3: 99.2" against, so it is not recorded.
    assert scores == [] and len(dropped) == 1
    with source.open("a", newline="") as handle:
        csv.writer(handle).writerow(["", "Stray name", "", "", ""])
    with pytest.raises(SystemExit):
        reshape.reshape(source)


def test_committed_snapshot_is_the_reshape_of_the_committed_upstream_file(tmp_path):
    benchmarks, scores, dropped = reshape.reshape(UPSTREAM)
    named = [line for line in dropped if "annotation" in line]
    assert len(benchmarks) == 60 and len(scores) + len(named) == 297
    # MMMLU (ID 22) states two scores as approximate ("~ 89%"); every other
    # drop is a name the annotation writes differently (#1084).
    assert [line.split(" ", 1)[0] for line in dropped if line not in named] == ["22", "22"]
    for rows, path in ((benchmarks, reshape.BENCHMARKS), (scores, reshape.SCORES)):
        with path.open(encoding="utf-8", newline="") as handle:
            assert list(csv.DictReader(handle)) == rows


def test_every_record_is_one_upstream_row_keyed_by_its_own_id():
    index = json.loads(Path("site/data/benchmark-index.json").read_text(encoding="utf-8"))
    by_key = {
        record["key"]: record
        for record in index["benchmarks"]
        if record["source"] == "benchmark_saturation"
    }
    assert sorted(by_key) == sorted(f"benchmark-saturation:{n}" for n in range(1, 61))
    slug = by_key["benchmark-saturation:53"]["slug"]
    shard = json.loads(Path(f"site/data/benchmarks/{slug}.json").read_text(encoding="utf-8"))
    rows = shard["scores_by_source"]["benchmark_saturation"]["rows"]
    # Names only: no model id, no organization, and no model count invented.
    assert [row["model_name"] for row in rows][:2] == [
        "Gemini 3 pro preview",
        "gpt-5-pro-2025-10-06",
    ]
    assert all(row["model_id"] is None and row["organization"] is None for row in rows)
    assert shard["record"]["evidence_summary"]["model_count"] is None
    assert shard["scores_by_source"]["benchmark_saturation"]["series"]["metric"] == "LLM-as-a-Judge"
    metadata = shard["record"]["source_metadata"]["benchmark_saturation"]
    assert metadata["saturation_index_interpreted"]


def test_reviewed_saturation_identities_link_confirmed_peers_and_leave_variants_unlinked():
    index = json.loads(Path("site/data/benchmark-index.json").read_text(encoding="utf-8"))
    by_key = {record["key"]: record for record in index["benchmarks"]}

    def sibling_keys(key: str) -> set[str]:
        slug = by_key[key]["slug"]
        shard = json.loads(Path(f"site/data/benchmarks/{slug}.json").read_text(encoding="utf-8"))
        return {row["key"] for row in shard["siblings"] if row["relation"] == "equivalent"}

    # Humanity's Last Exam links across all four confirmed sources, bidirectionally,
    # without merging score series.
    hle_group = {
        "artificial-analysis:humanitys-last-exam",
        "benchmark-saturation:53",
        "llm-stats:humanity's-last-exam",
        "model-reports:hle",
    }
    for member in hle_group:
        assert sibling_keys(member) == hle_group - {member}
    hle_shard = json.loads(
        Path(f"site/data/benchmarks/{by_key['benchmark-saturation:53']['slug']}.json").read_text(
            encoding="utf-8"
        )
    )
    assert list(hle_shard["scores_by_source"]) == ["benchmark_saturation"]

    # Variants, tier mismatches, and multi-version series records stay unlinked.
    assert "llm-stats:humaneval+" not in sibling_keys("benchmark-saturation:35")
    assert "llm-stats:mbpp+" not in sibling_keys("benchmark-saturation:36")
    assert "benchmark-saturation:56" not in sibling_keys("benchmark-saturation:55")
    assert "model-reports:terminal_bench" not in sibling_keys("benchmark-saturation:55")
    assert sibling_keys("benchmark-saturation:58") == set()
