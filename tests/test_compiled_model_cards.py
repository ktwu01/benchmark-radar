"""Cards and benchmarks imported from Jason Wei's 2026 release-eval matrix (issue #1478).

The caveat on each imported benchmark states how many companies the matrix records reporting
it, and every published copy of an imported mention keeps the matrix's provenance (PR #1479
review).
"""

import json
import re
from collections import defaultdict
from pathlib import Path

from benchmark_radar.benchmark_scores import DEFAULT_SCORES_PATH, load_scores
from benchmark_radar.catalog_reports import normalize_reports
from benchmark_radar.model_cards import DEFAULT_REGISTRY_PATH, adoption_rank, load_registry

MATRIX = Path("data/external/jason_wei_2026_release_matrix.json")
CAVEAT = re.compile(r"where (\d+) of 12 companies")


def _imported_benchmarks(registry):
    return {
        b["id"]: b
        for b in registry["benchmarks"]
        if "Added from Jason Wei's 2026 release-eval matrix" in b.get("caveat", "")
    }


def test_caveat_counts_every_matrix_company_including_skipped_releases():
    registry = load_registry(DEFAULT_REGISTRY_PATH)
    matrix = json.loads(MATRIX.read_text(encoding="utf-8"))
    reporters = defaultdict(set)
    for release in matrix["releases"]:
        for e in release["evals"]:
            if not e["x"]:
                reporters[e["n"]].add(release["co"])
    imported = _imported_benchmarks(registry)
    assert imported
    for bid, benchmark in imported.items():
        expected = set().union(*(reporters[a] for a in benchmark["aliases"]))
        stated = int(CAVEAT.search(" ".join(benchmark["caveat"].split())).group(1))
        assert stated == len(expected), bid
    # abc_bench appears only in a release the import skipped as already registered;
    # aa_coding_agent_index is shared by skipped and imported releases.
    assert int(CAVEAT.search(" ".join(imported["abc_bench"]["caveat"].split())).group(1)) == 1
    assert (
        int(CAVEAT.search(" ".join(imported["aa_coding_agent_index"]["caveat"].split())).group(1))
        == 3
    )


def test_compiled_provenance_reaches_adoption_rank_and_catalog_documents():
    registry = load_registry(DEFAULT_REGISTRY_PATH)
    adopters = {
        e["benchmark_id"]: e["adopters"]
        for e in adoption_rank(registry)["entries"]
        if e["benchmark_id"] in {"cvtg_2k", "gpqa_diamond"}
    }
    glm = next(a for a in adopters["cvtg_2k"] if a["model_card_id"] == "jw_z_ai_glm_image")
    assert glm["compiled_from"].startswith("https://claude.ai/artifact/")
    assert glm["compiled_as_of"] == "2026-11-10"
    assert glm["basis"] == "tracker"
    assert glm["tracker_only"] is True
    # A hand-read card gains no provenance keys.
    hand_read = [a for a in adopters["gpqa_diamond"] if not a["model_card_id"].startswith("jw_")]
    assert hand_read and all("compiled_from" not in a for a in hand_read)

    normalized = normalize_reports(registry, load_scores(DEFAULT_SCORES_PATH))
    record = next(r for r in normalized["source_records"] if r["key"] == "model-reports:cvtg_2k")
    doc = next(d for d in record["documents"] if d["source_id"] == "jw_z_ai_glm_image")
    assert doc["basis"] == "tracker" and doc["tracker_only"] is True
    assert doc["compiled_from"] == glm["compiled_from"]


def test_parenthetical_family_keeps_its_own_benchmark():
    """IFEval (VoiceBench) is a separate matrix family from IFEval, so it keeps its own id."""
    registry = load_registry(DEFAULT_REGISTRY_PATH)
    card = next(c for c in registry["model_cards"] if "ifeval_voicebench" in c["benchmarks"])
    assert "ifeval" in card["benchmarks"]
