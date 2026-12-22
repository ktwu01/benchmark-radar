#!/usr/bin/env python3
"""Reproduce the public empirical evidence displayed on /fusion/.

Uses only committed public Benchmark Radar files:
  - ``site/data/benchmark-index.json`` (full unified catalog, built by
    ``benchmark-radar normalize-catalog``)
  - ``data/leaderboard_snapshots/artificial_analysis_benchmark_scores_2026-08-25.csv``

Run from the repository root::

    python3 scripts/audit_fusion_evidence.py
"""

from __future__ import annotations

import csv
import json
import math
import random
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
AA_CSV = (
    REPO_ROOT
    / "data"
    / "leaderboard_snapshots"
    / "artificial_analysis_benchmark_scores_2026-08-25.csv"
)
CATALOG_INDEX = REPO_ROOT / "site" / "data" / "benchmark-index.json"

# Excluded from the [0, 1] scale-normalized AA pool:
# - GDPval-AA v2 (Elo) and AA-Briefcase: Elo / non-[0, 1] scale
# - AA-Omniscience Non-Hallucination Rate: paired metric on the same AA-Omniscience suite
# - Terminal-Bench v2.1: version duplicate of Terminal-Bench Hard
EXCLUDED_AA_BENCHMARKS = (
    "GDPval-AA v2 (Elo)",
    "AA-Briefcase",
    "AA-Omniscience Non-Hallucination Rate",
    "Terminal-Bench v2.1",
)
MONTE_CARLO_SEED = 20261221
MONTE_CARLO_TRIALS = 100


def rankdata(vals: list[float]) -> list[float]:
    n = len(vals)
    order = sorted(range(n), key=lambda i: vals[i])
    ranks = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and vals[order[j + 1]] == vals[order[i]]:
            j += 1
        avg = 0.5 * (i + j) + 1.0
        for idx in range(i, j + 1):
            ranks[order[idx]] = avg
        i = j + 1
    return ranks


def pearson(x: list[float], y: list[float]) -> float:
    mx = sum(x) / len(x)
    my = sum(y) / len(y)
    num = sum((a - mx) * (b - my) for a, b in zip(x, y, strict=True))
    dx = math.sqrt(sum((a - mx) ** 2 for a in x))
    dy = math.sqrt(sum((b - my) ** 2 for b in y))
    return 0.0 if dx == 0.0 or dy == 0.0 else num / (dx * dy)


def spearman(x: list[float], y: list[float]) -> float:
    return pearson(rankdata(x), rankdata(y))


def median(xs: list[float]) -> float:
    s = sorted(xs)
    n = len(s)
    return s[n // 2] if n % 2 == 1 else 0.5 * (s[n // 2 - 1] + s[n // 2])


def iqr(xs: list[float]) -> float:
    s = sorted(xs)
    n = len(s)
    return s[int(0.75 * (n - 1))] - s[int(0.25 * (n - 1))]


def zscore_dict(
    scores: dict[str, float], ref_stats: tuple[float, float] | None = None
) -> dict[str, float]:
    if ref_stats is None:
        vs = list(scores.values())
        mean = sum(vs) / len(vs)
        sd = math.sqrt(sum((v - mean) ** 2 for v in vs) / len(vs)) or 1.0
    else:
        mean, sd = ref_stats
    return {m: (v - mean) / sd for m, v in scores.items()}


def load_catalog_summary(index_path: Path = CATALOG_INDEX) -> dict[str, Any] | None:
    if not index_path.is_file():
        return None
    payload = json.loads(index_path.read_text(encoding="utf-8"))
    rows = payload.get("benchmarks") or []
    counts = Counter(str(r.get("source") or "unknown") for r in rows)
    sources = []
    for source in sorted(counts, key=lambda s: (-counts[s], s)):
        sub = [r for r in rows if str(r.get("source") or "unknown") == source]
        sources.append(
            {
                "source": source,
                "records": len(sub),
                "with_scores": sum(1 for r in sub if (r.get("score_count") or 0) > 0),
                "score_observations": sum(int(r.get("score_count") or 0) for r in sub),
                "ge10_models": sum(1 for r in sub if len(r.get("scored_models") or []) >= 10),
                "ge100_models": sum(1 for r in sub if len(r.get("scored_models") or []) >= 100),
            }
        )
    return {
        "total_records": len(rows),
        "source_count": len(sources),
        "sources": sources,
    }


def load_aa_unit_scores(csv_path: Path = AA_CSV) -> dict[str, dict[str, float]]:
    aa_scores: dict[str, dict[str, float]] = defaultdict(dict)
    with csv_path.open(encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            bm = row["benchmark_name"]
            if bm in EXCLUDED_AA_BENCHMARKS:
                continue
            try:
                sc = float(row["benchmark_score"])
            except ValueError:
                continue
            if 0.0 <= sc <= 1.0:
                model_key = row["model_id"] or row["model_name"]
                aa_scores[bm][model_key] = sc
    return dict(aa_scores)


def aggregate(
    mat: dict[str, dict[str, float]],
    core_models: list[str],
    bms_used: list[str],
    mode: str,
    clean_stats: dict[str, tuple[float, float]] | None = None,
) -> dict[str, float]:
    zmat = {
        b: zscore_dict(mat[b], clean_stats[b] if clean_stats is not None else None)
        for b in bms_used
    }
    if mode == "single":
        return zmat[bms_used[0]]
    if mode == "mean":
        return {m: sum(zmat[b][m] for b in bms_used) / len(bms_used) for m in core_models}
    if mode == "median":
        return {m: median([zmat[b][m] for b in bms_used]) for m in core_models}
    if mode == "trim":
        out: dict[str, float] = {}
        for m in core_models:
            vals = sorted(zmat[b][m] for b in bms_used)
            trimmed = vals[1:-1] if len(vals) >= 4 else vals
            out[m] = sum(trimmed) / len(trimmed)
        return out
    raise ValueError(f"unknown mode: {mode}")


def eval_attack(
    clean_scores: dict[str, float],
    attacked_scores: dict[str, float],
    core_models: list[str],
    gamed: set[str],
) -> tuple[float, float, float]:
    order_c = sorted(core_models, key=lambda m: -clean_scores[m])
    order_p = sorted(core_models, key=lambda m: -attacked_scores[m])
    rank_c = {m: idx + 1 for idx, m in enumerate(order_c)}
    rank_p = {m: idx + 1 for idx, m in enumerate(order_p)}
    top5_c, top5_p = set(order_c[:5]), set(order_p[:5])
    hijack = len((top5_p & gamed) - top5_c) / 5.0
    keep10 = len(set(order_c[:10]) & set(order_p[:10])) / 10.0
    avg_jump = sum(rank_c[m] - rank_p[m] for m in gamed) / max(1, len(gamed))
    return hijack, keep10, avg_jump


def run_audit() -> dict[str, Any]:
    aa_scores = load_aa_unit_scores()
    aa_reps = sorted(aa_scores)

    # 1. Saturation compression on the 21 [0, 1] AA benchmarks
    bm_max = {b: max(aa_scores[b].values()) for b in aa_reps}
    sat_bms = {b for b in aa_reps if bm_max[b] >= 0.85}
    sat_iqrs, unsat_iqrs = [], []
    sat_ranges, unsat_ranges = [], []
    for b in aa_reps:
        top20 = sorted(aa_scores[b].values(), reverse=True)[:20]
        if len(top20) < 20:
            continue
        if b in sat_bms:
            sat_iqrs.append(iqr(top20))
            sat_ranges.append(top20[0] - top20[19])
        else:
            unsat_iqrs.append(iqr(top20))
            unsat_ranges.append(top20[0] - top20[19])

    # 2. Dense 7-benchmark AA core (N = 424 complete-case models)
    dense7 = sorted(aa_scores, key=lambda b: -len(aa_scores[b]))[:7]
    core_models = sorted(set.intersection(*(set(aa_scores[b]) for b in dense7)))
    clean_mat = {b: {m: aa_scores[b][m] for m in core_models} for b in dense7}
    clean_stats = {}
    for b in dense7:
        vs = list(clean_mat[b].values())
        mean = sum(vs) / len(vs)
        sd = math.sqrt(sum((v - mean) ** 2 for v in vs) / len(vs)) or 1.0
        clean_stats[b] = (mean, sd)

    clean_mean_z = {
        m: sum((clean_mat[b][m] - clean_stats[b][0]) / clean_stats[b][1] for b in dense7) / 7.0
        for m in core_models
    }
    clean_order = sorted(core_models, key=lambda m: -clean_mean_z[m])
    rank6_20 = clean_order[5:20]

    rng = random.Random(MONTE_CARLO_SEED)

    # 2a. TM-A k-sweep vs exact 1/k dilution null
    tm_a_ksweep: dict[str, dict[str, float]] = {}
    for k in (1, 2, 3, 5, 7):
        m_h, m_h_pre, d_h, med_h, tr_h = [], [], [], [], []
        for _ in range(MONTE_CARLO_TRIALS):
            bt = rng.choice(dense7)
            others = [b for b in dense7 if b != bt]
            rng.shuffle(others)
            bms_used = [bt] + others[: k - 1]
            gamed = set(rng.sample(core_models, int(round(0.20 * len(core_models)))))
            pm = {b: dict(clean_mat[b]) for b in dense7}
            pm_null = {b: dict(clean_mat[b]) for b in dense7}
            for m in gamed:
                pm[bt][m] = min(1.0, pm[bt][m] + 0.15)
                pm_null[bt][m] = min(1.0, pm_null[bt][m] + 0.15 / k)

            h_m, _, _ = eval_attack(
                aggregate(clean_mat, core_models, bms_used, "mean"),
                aggregate(pm, core_models, bms_used, "mean"),
                core_models,
                gamed,
            )
            h_pre, _, _ = eval_attack(
                aggregate(clean_mat, core_models, bms_used, "mean", clean_stats),
                aggregate(pm, core_models, bms_used, "mean", clean_stats),
                core_models,
                gamed,
            )
            h_d, _, _ = eval_attack(
                aggregate(clean_mat, core_models, [bt], "single"),
                aggregate(pm_null, core_models, [bt], "single"),
                core_models,
                gamed,
            )
            h_med, _, _ = eval_attack(
                aggregate(clean_mat, core_models, bms_used, "median"),
                aggregate(pm, core_models, bms_used, "median"),
                core_models,
                gamed,
            )
            h_tr, _, _ = eval_attack(
                aggregate(clean_mat, core_models, bms_used, "trim"),
                aggregate(pm, core_models, bms_used, "trim"),
                core_models,
                gamed,
            )
            m_h.append(h_m)
            m_h_pre.append(h_pre)
            d_h.append(h_d)
            med_h.append(h_med)
            tr_h.append(h_tr)
        tm_a_ksweep[str(k)] = {
            "mean_hijack_pct": round(100.0 * sum(m_h) / MONTE_CARLO_TRIALS, 1),
            "pre_norm_mean_hijack_pct": round(100.0 * sum(m_h_pre) / MONTE_CARLO_TRIALS, 1),
            "dilution_null_hijack_pct": round(100.0 * sum(d_h) / MONTE_CARLO_TRIALS, 1),
            "trim_hijack_pct": round(100.0 * sum(tr_h) / MONTE_CARLO_TRIALS, 1),
            "median_hijack_pct": round(100.0 * sum(med_h) / MONTE_CARLO_TRIALS, 1),
        }

    # 2b. TM-B Strategic Rank 6..20 attackers (+10pt and +15pt, max-headroom benchmark)
    tm_b: dict[str, dict[str, float]] = {}
    for boost in (0.10, 0.15):
        res_b: dict[str, list[float]] = defaultdict(list)
        for _ in range(MONTE_CARLO_TRIALS):
            attackers = set(rng.sample(rank6_20, 3))
            bt = max(dense7, key=lambda b: sum(1.0 - clean_mat[b][m] for m in attackers))
            pm = {b: dict(clean_mat[b]) for b in dense7}
            for m in attackers:
                pm[bt][m] = min(1.0, pm[bt][m] + boost)
            for mode in ("single", "mean", "trim", "median"):
                bms_used = [bt] if mode == "single" else dense7
                h, _, _ = eval_attack(
                    aggregate(clean_mat, core_models, bms_used, mode),
                    aggregate(pm, core_models, bms_used, mode),
                    core_models,
                    attackers,
                )
                res_b[mode].append(h)
        tm_b[f"+{int(boost * 100)}pt"] = {
            mode: round(100.0 * sum(vals) / len(vals), 1) for mode, vals in res_b.items()
        }

    # 2c. TM-C Correlated 2-of-7 and 3-of-7 contamination (+10pt)
    tm_c: dict[str, dict[str, float]] = {}
    cor_pool = ["GPQA Diamond", "Humanity’s Last Exam", "SciCode"]
    for m_cor in (2, 3):
        res_c: dict[str, list[float]] = defaultdict(list)
        cor_bms = cor_pool[:m_cor]
        for _ in range(MONTE_CARLO_TRIALS):
            gamed = set(rng.sample(core_models, int(round(0.20 * len(core_models)))))
            pm = {b: dict(clean_mat[b]) for b in dense7}
            for b in cor_bms:
                for m in gamed:
                    pm[b][m] = min(1.0, pm[b][m] + 0.10)
            for mode in ("mean", "trim", "median"):
                h, _, _ = eval_attack(
                    aggregate(clean_mat, core_models, dense7, mode),
                    aggregate(pm, core_models, dense7, mode),
                    core_models,
                    gamed,
                )
                res_c[mode].append(h)
        tm_c[f"{m_cor}_of_7"] = {
            mode: round(100.0 * sum(vals) / len(vals), 1) for mode, vals in res_c.items()
        }

    # 3. Clean held-out LOBO accuracy on the remaining 14 [0, 1] AA benchmarks
    other14 = sorted(b for b in aa_scores if b not in dense7)
    clean_agg = {
        mode: aggregate(clean_mat, core_models, dense7, mode) for mode in ("mean", "trim", "median")
    }
    clean_lobo: dict[str, dict[str, float | int]] = {}
    for mode in ("single_avg7", "mean", "trim", "median"):
        rhos = []
        for held in other14:
            shared = [m for m in core_models if m in aa_scores[held]]
            if len(shared) < 15:
                continue
            y = [aa_scores[held][m] for m in shared]
            if mode == "single_avg7":
                sub = [spearman(y, [clean_mat[b][m] for m in shared]) for b in dense7]
                rhos.append(sum(sub) / len(sub))
            else:
                rhos.append(spearman(y, [clean_agg[mode][m] for m in shared]))
        clean_lobo[mode] = {
            "n_held": len(rhos),
            "median_rho": round(median(rhos), 4),
            "mean_rho": round(sum(rhos) / len(rhos), 4),
        }

    return {
        "catalog": load_catalog_summary(),
        "aa_unit_benchmarks": len(aa_reps),
        "excluded_aa_benchmarks": list(EXCLUDED_AA_BENCHMARKS),
        "saturation_spread": {
            "saturated_n": len(sat_iqrs),
            "saturated_median_top20_iqr": round(median(sat_iqrs), 4),
            "saturated_median_top20_range": round(median(sat_ranges), 4),
            "unsaturated_n": len(unsat_iqrs),
            "unsaturated_median_top20_iqr": round(median(unsat_iqrs), 4),
            "unsaturated_median_top20_range": round(median(unsat_ranges), 4),
        },
        "dense7_benchmarks": dense7,
        "core_models_n": len(core_models),
        "held_out_aa_benchmarks": other14,
        "seed": MONTE_CARLO_SEED,
        "trials": MONTE_CARLO_TRIALS,
        "tm_a_ksweep": tm_a_ksweep,
        "tm_b_strategic": tm_b,
        "tm_c_correlated": tm_c,
        "clean_lobo_other14": clean_lobo,
    }


if __name__ == "__main__":
    print(json.dumps(run_audit(), indent=2, ensure_ascii=False))
