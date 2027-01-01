"""The /fusion/ section page: Fusion Benchmark method, audited evidence, and honest limits.

A Fusion Benchmark combines several benchmarks into one composite ranking so no single
saturated or gamed test decides the leaderboard. This page is generated in the same static
section-page pattern as /talks/ and /bfe/: shared masthead and footer extracted from
``site/index.html``, in-place EN + ZH switching via ``blog.js`` (one visible ``<h1>`` per
language, identical audited numbers across languages), and inline SVG charts requiring no
client-side fetch.

Every number on this page comes from the post-audit experiments over committed public
Benchmark Radar datasets (Artificial Analysis 2026-08-25, LLM Stats 2026-08-17, Benchmark
Saturation study arXiv:2602.16763, curated model cards in ``data/benchmark_scores.yml``, and
daily discovery/attention snapshots in ``data/snapshots/``).
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from .blog_shell import chrome_i18n_table, extract_site_chrome, render_page
from .citation import GUIDE_CITE_LEAD, cite_box
from .feed import SITE_URL
from .site_shell import breadcrumb_schema, esc, organization_reference, website_reference

FUSION_PATH = "/fusion/"
FUSION_TITLE = "Fusion Benchmark · Benchmark Radar"
FUSION_DESCRIPTION = (
    "Combine several AI benchmarks into one composite so no single saturated or gamed test "
    "decides the ranking: audited evidence for equal-weight and trimmed-mean fusion, plus "
    "honest limits and retractions."
)

_REPO_BLOB = "https://github.com/ktwu01/benchmark-radar/blob/main/"
_AUDIT_SCRIPT_URL = _REPO_BLOB + "scripts/audit_fusion_evidence.py"
_AA_URL = (
    _REPO_BLOB + "data/leaderboard_snapshots/artificial_analysis_benchmark_scores_2026-08-25.csv"
)
_LS_URL = _REPO_BLOB + "data/leaderboard_snapshots/llm_stats_benchmark_scores_2026-08-17.csv"
_SAT_URL = "https://arxiv.org/abs/2602.16763"
_SCORES_URL = _REPO_BLOB + "data/benchmark_scores.yml"
_SNAPS_URL = "https://github.com/ktwu01/benchmark-radar/tree/main/data/snapshots"

_SOURCE_LABELS: dict[str, tuple[str, str, str, str]] = {
    "claire_radar": (
        "CLAIRE Radar",
        "CLAIRE Radar",
        "Registry & discovery metadata only (no numeric model scores)",
        "仅含索引与发现元数据（无数值模型得分）",
    ),
    "model_reports": (
        "Model reports",
        "模型报告（Model reports）",
        "Ultra-sparse curated model-card matrix (1.99% density; Rasch 0/8)",
        "超稀疏模型卡矩阵（密度 1.99%；Rasch 0/8）",
    ),
    "llm_stats": (
        "LLM Stats",
        "LLM Stats",
        "Broad score catalog; 6-month headroom & countdown audit",
        "广覆盖分数目录；用于 6 个月余量与倒计时审计",
    ),
    "opencompass_hub": (
        "OpenCompass Hub",
        "OpenCompass Hub",
        "Registry & openness metadata only (no numeric model scores)",
        "仅含索引与开放性元数据（无数值模型得分）",
    ),
    "mteb": (
        "MTEB",
        "MTEB",
        "Embedding benchmark registry metadata (no per-model matrix)",
        "向量评测索引元数据（无逐模型得分矩阵）",
    ),
    "benchmark_saturation": (
        "Benchmark Saturation",
        "Benchmark Saturation",
        "SOTA timeline study (arXiv:2602.16763; design-time audit n=60)",
        "SOTA 时间线研究（arXiv:2602.16763；设计期审计 n=60）",
    ),
    "artificial_analysis": (
        "Artificial Analysis",
        "Artificial Analysis",
        "Dense shared-protocol matrix (LOBO 22-rep & k=7 anti-gaming core)",
        "稠密同协议矩阵（22 benchmark 留一法与 k=7 反作弊核心）",
    ),
    "aider": (
        "Aider",
        "Aider",
        "Coding leaderboard (3 benchmarks; below k=7 composite size)",
        "编程榜单（3 个 benchmark，低于 k=7 复合规模）",
    ),
}

_DENSE7_IDS = (
    "GPQA Diamond",
    "Humanity’s Last Exam",
    "SciCode",
    "AA-LCR",
    "CritPt",
    "AA-Omniscience Accuracy",
    "IFBench",
)


def _catalog_coverage(site_dir: Path) -> dict[str, Any] | None:
    """Summarize full-catalog per-source coverage from site/data/benchmark-index.json."""
    index_path = site_dir / "data" / "benchmark-index.json"
    if not index_path.is_file():
        return None
    payload = json.loads(index_path.read_text(encoding="utf-8"))
    rows = payload.get("benchmarks") or []
    if not rows:
        return None
    counts = Counter(str(row.get("source") or "unknown") for row in rows)
    sources = []
    for source in sorted(counts, key=lambda s: (-counts[s], s)):
        sub = [row for row in rows if str(row.get("source") or "unknown") == source]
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
        "with_scores": sum(s["with_scores"] for s in sources),
        "score_observations": sum(s["score_observations"] for s in sources),
        "ge10_models": sum(s["ge10_models"] for s in sources),
        "ge100_models": sum(s["ge100_models"] for s in sources),
        "sources": sources,
    }


def _render_catalog_coverage(lang: str, coverage: dict[str, Any] | None) -> str:
    """Render full-catalog per-source coverage table before scoped dense-core results."""
    if coverage is None:
        if lang == "zh":
            return (
                '<p class="fusion-note">完整目录覆盖统计在构建 '
                "<code>site/data/benchmark-index.json</code> 后自动写入；所有目录记录均可在 "
                '<a href="/saturation/">饱和度浏览器</a> 与 '
                '<a href="/data/benchmark-index.json">完整目录 JSON</a> 中查阅。</p>'
            )
        return (
            '<p class="fusion-note">Full-catalog coverage counts are computed automatically from '
            "<code>site/data/benchmark-index.json</code> during site builds; every record stays "
            'inspectable in the <a href="/saturation/">Saturation browser</a> and '
            '<a href="/data/benchmark-index.json">unified catalog JSON</a>.</p>'
        )

    total = coverage["total_records"]
    n_src = coverage["source_count"]
    with_sc = coverage["with_scores"]
    obs = coverage["score_observations"]
    ge10 = coverage["ge10_models"]
    ge100 = coverage["ge100_models"]
    body_rows = []
    for item in coverage["sources"]:
        src = item["source"]
        en_lbl, zh_lbl, en_note, zh_note = _SOURCE_LABELS.get(
            src,
            (src, src, "Catalog source", "目录来源"),
        )
        label = zh_lbl if lang == "zh" else en_lbl
        note = zh_note if lang == "zh" else en_note
        cls = ' class="fusion-row-highlight"' if src == "artificial_analysis" else ""
        body_rows.append(
            f"<tr{cls}>"
            f"<td>{esc(label)}</td>"
            f'<td class="num">{item["records"]:,}</td>'
            f'<td class="num">{item["with_scores"]:,}</td>'
            f'<td class="num">{item["score_observations"]:,}</td>'
            f'<td class="num">{item["ge10_models"]:,}</td>'
            f'<td class="num">{item["ge100_models"]:,}</td>'
            f"<td>{esc(note)}</td>"
            "</tr>"
        )
    if lang == "zh":
        total_row = (
            f"<tr><td><strong>统一目录合计（{n_src} 个来源）</strong></td>"
            f'<td class="num"><strong>{total:,}</strong></td>'
            f'<td class="num"><strong>{with_sc:,}</strong></td>'
            f'<td class="num"><strong>{obs:,}</strong></td>'
            f'<td class="num"><strong>{ge10:,}</strong></td>'
            f'<td class="num"><strong>{ge100:,}</strong></td>'
            "<td>无静默删除；全部记录保留在目录与饱和页中</td></tr>"
        )
        return f"""  <h3>3.0 起点：完整统一目录覆盖与入选边界</h3>
  <p>
    按照 Benchmark Radar 的全量语料原则，我们不直接从 22 个或 7 个子集讲起，而是先从当前构建的
    <strong>{total:,} 条统一目录 benchmark 记录（{n_src} 个来源）</strong>完整盘点。其中
    <strong>{with_sc:,} 条</strong>带有数值模型得分（共 <strong>{obs:,} 条</strong>得分观测），
    <strong>{ge10:,} 条</strong>覆盖 ≥10 个模型，仅 <strong>{ge100:,} 条</strong>覆盖 ≥100 个模型
    ——且主要集中在 Artificial Analysis。其余记录全部完整保留在
    <a href="/saturation/">饱和度目录浏览器</a>与
    <a href="/data/benchmark-index.json">benchmark-index.json</a> 中可供核查；下文 3.1 与 3.2
    的稠密矩阵实验是在这一全量盘点下明确限定范围的补充实证。
  </p>
  <div class="fusion-table-wrap">
    <table class="fusion-table">
      <thead>
        <tr>
          <th>目录来源</th>
          <th class="num">目录记录</th>
          <th class="num">有分记录</th>
          <th class="num">得分观测</th>
          <th class="num">≥10 模型</th>
          <th class="num">≥100 模型</th>
          <th>融合入选状态与作用</th>
        </tr>
      </thead>
      <tbody>
        {"".join(body_rows)}
        {total_row}
      </tbody>
    </table>
  </div>"""

    total_row = (
        f"<tr><td><strong>Unified catalog total ({n_src} sources)</strong></td>"
        f'<td class="num"><strong>{total:,}</strong></td>'
        f'<td class="num"><strong>{with_sc:,}</strong></td>'
        f'<td class="num"><strong>{obs:,}</strong></td>'
        f'<td class="num"><strong>{ge10:,}</strong></td>'
        f'<td class="num"><strong>{ge100:,}</strong></td>'
        "<td>Zero silent drops; all records stay inspectable in catalog &amp; "
        "/saturation/</td></tr>"
    )
    return f"""  <h3>3.0 Full Catalog Coverage &amp; Experiment Eligibility</h3>
  <p>
    Following Benchmark Radar's full-corpus principle, we start from the entire unified catalog of
    <strong>{total:,} benchmark records across {n_src} sources</strong> before scoping any
    dense-matrix experiment. Across all sources, <strong>{with_sc:,} records</strong> carry numeric
    score observations (<strong>{obs:,}</strong> observations total), <strong>{ge10:,}</strong>
    cover at least 10 scored models, and only <strong>{ge100:,}</strong> cover 100 or more models—
    concentrated in Artificial Analysis. Every record outside the dense experiments remains
    inspectable in the <a href="/saturation/">Saturation catalog browser</a> and
    <a href="/data/benchmark-index.json">benchmark-index.json</a>; sections 3.1 and 3.2 below are
    explicitly scoped supplements on the dense Artificial Analysis subset.
  </p>
  <div class="fusion-table-wrap">
    <table class="fusion-table">
      <thead>
        <tr>
          <th>Catalog Source</th>
          <th class="num">Records</th>
          <th class="num">With Scores</th>
          <th class="num">Score Obs.</th>
          <th class="num">≥10 Models</th>
          <th class="num">≥100 Models</th>
          <th>Fusion Eligibility &amp; Role</th>
        </tr>
      </thead>
      <tbody>
        {"".join(body_rows)}
        {total_row}
      </tbody>
    </table>
  </div>"""


def _svg_antigaming_chart(lang: str) -> str:
    """Horizontal bar comparison: Strategic TM-B Top-5 hijack vs Clean 14-benchmark LOBO."""
    if lang == "zh":
        aria = "反作弊劫持率与干净 benchmark 留一法准确率对比图"
        lbl_hijack = "定向攻击前5劫持率 (越低越好)"
        lbl_clean = "14 个留出 benchmark 干净相关性 ρ (越高越好)"
        rows = (
            ("单一 benchmark (均值)", 40.6, 0.7014, "#94a3b8"),
            ("Mean_z_k7 (等权均值)", 28.6, 0.8415, "#64748b"),
            ("TrimMean_z_k7 (去极值均值)", 0.0, 0.8566, "#0f766e"),
            ("Median_z_k7 (中位数)", 0.0, 0.8226, "#b45309"),
        )
    else:
        aria = "Strategic Top-5 hijack rate versus clean 14-benchmark LOBO Spearman correlation"
        lbl_hijack = "Strategic Top-5 hijack (lower is better)"
        lbl_clean = "Clean 14-bench LOBO ρ (higher is better)"
        rows = (
            ("Single benchmark (avg)", 40.6, 0.7014, "#94a3b8"),
            ("Mean_z_k7", 28.6, 0.8415, "#64748b"),
            ("TrimMean_z_k7", 0.0, 0.8566, "#0f766e"),
            ("Median_z_k7", 0.0, 0.8226, "#b45309"),
        )

    parts = [
        f'<svg class="fusion-svg" viewBox="0 0 460 220" role="img" aria-label="{esc(aria)}">',
        '<text x="155" y="16" font-size="10.5" font-weight="600" class="svg-muted">'
        f"{esc(lbl_hijack)}</text>",
        '<text x="315" y="16" font-size="10.5" font-weight="600" class="svg-muted">'
        f"{esc(lbl_clean)}</text>",
    ]
    for idx, (name, hijack, clean, color) in enumerate(rows):
        y = 40 + idx * 44
        w_h = max(2.0, (hijack / 45.0) * 115.0) if hijack > 0 else 2.0
        w_c = (clean / 1.0) * 105.0
        parts.append(
            f'<text x="4" y="{y + 13}" font-size="11.5" font-weight="600">{esc(name)}</text>'
        )
        parts.append(f'<rect x="155" y="{y}" width="115" height="18" rx="3" fill="#e2e8f0"/>')
        parts.append(f'<rect x="155" y="{y}" width="{w_h:.1f}" height="18" rx="3" fill="{color}"/>')
        parts.append(
            f'<text x="{155 + w_h + 5:.1f}" y="{y + 13}" font-size="11" font-weight="600">'
            f"{hijack:.1f}%</text>"
        )
        parts.append(f'<rect x="315" y="{y}" width="105" height="18" rx="3" fill="#e2e8f0"/>')
        parts.append(f'<rect x="315" y="{y}" width="{w_c:.1f}" height="18" rx="3" fill="{color}"/>')
        parts.append(
            f'<text x="{315 + w_c + 4:.1f}" y="{y + 13}" font-size="11" font-weight="600">'
            f"{clean:.4f}</text>"
        )
    parts.append("</svg>")
    return "".join(parts)


def _svg_dilution_chart(lang: str) -> str:
    """Bar comparison: Exact 1/k dilution null vs Mean_z fusion across k = 1, 2, 3, 5, 7."""
    if lang == "zh":
        aria = "不同 benchmark 数量 k 下，真实融合与纯 1/k 稀释零假设的前5劫持率对比"
        leg_null = "纯 1/k 稀释零假设"
        leg_mean = "Mean_z 真实融合"
        x_lbl = "融合 benchmark 数量 k"
    else:
        aria = "Top-5 hijack rate across k = 1 to 7: exact 1/k dilution null versus Mean_z fusion"
        leg_null = "Exact 1/k dilution null"
        leg_mean = "Mean_z fusion"
        x_lbl = "Component benchmarks (k)"

    points = (
        (1, 70.8, 70.8),
        (2, 58.8, 51.2),
        (3, 38.0, 34.8),
        (5, 29.2, 15.6),
        (7, 21.2, 10.8),
    )
    parts = [
        f'<svg class="fusion-svg" viewBox="0 0 460 220" role="img" aria-label="{esc(aria)}">',
        '<rect x="14" y="8" width="12" height="10" rx="2" fill="#cbd5e1"/>',
        f'<text x="31" y="17" font-size="11" class="svg-muted">{esc(leg_null)}</text>',
        '<rect x="190" y="8" width="12" height="10" rx="2" fill="#0f766e"/>',
        f'<text x="207" y="17" font-size="11" font-weight="600">{esc(leg_mean)}</text>',
        '<line x1="36" y1="175" x2="442" y2="175" stroke="#cbd5e1" stroke-width="1"/>',
    ]
    for idx, (k_val, null_pct, mean_pct) in enumerate(points):
        gx = 56 + idx * 78
        h_null = (null_pct / 80.0) * 135.0
        h_mean = (mean_pct / 80.0) * 135.0
        parts.append(
            f'<rect x="{gx}" y="{175 - h_null:.1f}" width="24" height="{h_null:.1f}" '
            'rx="3" fill="#cbd5e1"/>'
        )
        parts.append(
            f'<text x="{gx + 12}" y="{170 - h_null:.1f}" text-anchor="middle" '
            f'font-size="10" class="svg-muted">{null_pct:.1f}%</text>'
        )
        parts.append(
            f'<rect x="{gx + 27}" y="{175 - h_mean:.1f}" width="24" height="{h_mean:.1f}" '
            'rx="3" fill="#0f766e"/>'
        )
        parts.append(
            f'<text x="{gx + 39}" y="{170 - h_mean:.1f}" text-anchor="middle" '
            f'font-size="10" font-weight="600">{mean_pct:.1f}%</text>'
        )
        parts.append(
            f'<text x="{gx + 25}" y="192" text-anchor="middle" font-size="11" font-weight="600">'
            f"k={k_val}</text>"
        )
    parts.append(
        f'<text x="240" y="212" text-anchor="middle" font-size="10.5" class="svg-muted">'
        f"{esc(x_lbl)}</text>"
    )
    parts.append("</svg>")
    return "".join(parts)


def _en_body(coverage: dict[str, Any] | None = None) -> str:
    return f"""<div data-lang-content="en">
<header class="blog-hero fusion-hero">
  <p class="fusion-kicker">Benchmark Radar · Methodology &amp; Audited Evidence</p>
  <h1 class="blog-title">
    Fusion Benchmark: Combine Multiple Tests So No Single Benchmark Decides the Ranking
  </h1>
  <p class="blog-lede">
    Single AI benchmarks saturate and can be gamed. A <strong>Fusion Benchmark</strong> combines
    several benchmarks into one standardized composite so frontier models must hold up across
    multiple tests—without relying on fragile hand-tuned weights.
  </p>
</header>
{cite_box(GUIDE_CITE_LEAD, "audited public snapshot bundle (Dec 2026)")}

<section class="fusion-stats" aria-label="Headline audited numbers">
  <div class="fusion-stat">
    <strong>20 / 22</strong>
    <span class="fusion-stat-label">Equal-weight fusion wins</span>
    <span class="fusion-stat-sub">
      AA LOBO (595 models); median Δρ = +0.0423 (+0.1769 narrow k≥2)
    </span>
  </div>
  <div class="fusion-stat">
    <strong>0.0%</strong>
    <span class="fusion-stat-label">Strategic Top-5 hijack</span>
    <span class="fusion-stat-sub">
      TrimMean_z_k7 vs. 28.6% Mean_z_k7 (TM-B, Rank 6–20 attackers)
    </span>
  </div>
  <div class="fusion-stat">
    <strong>0.8566</strong>
    <span class="fusion-stat-label">Clean held-out LOBO ρ</span>
    <span class="fusion-stat-sub">
      TrimMean_z_k7 beats Mean_z_k7 (0.8415) on 14 held-out AA tests
    </span>
  </div>
  <div class="fusion-stat">
    <strong>90%</strong>
    <span class="fusion-stat-label">Day-7 → Day-45 retention</span>
    <span class="fusion-stat-sub">
      Top-20 new repos (n=456, ρ=0.876); 0/20 slow starters broke in
    </span>
  </div>
</section>

<section class="fusion-section">
  <h2>1. Why Fusion Exists</h2>
  <p>
    Relying on a single benchmark fails in two concrete ways. First, once frontier models climb
    near the ceiling, a saturated benchmark stops separating top models: across Artificial
    Analysis's 21 deduplicated percentage-scale benchmarks, the <strong>6 saturated tests
    (SOTA ≥ 0.85)</strong> have roughly <strong>half the top-20 frontier spread</strong> of the
    <strong>15 unsaturated tests</strong> (median interquartile range <strong>0.0315</strong> vs.
    <strong>0.0612</strong>). Second, a single test is an easy target for test-set leakage or
    benchmark-specific overfitting: injecting +15 percentage points on one benchmark lets
    <strong>70.8%</strong> of Top-5 slots get hijacked under uniform contamination, and pushes
    <strong>67.7%</strong> of strategic Rank 6–20 attackers into the Top-5.
  </p>
  <p>
    Just as teams combine models rather than betting on one checkpoint, a Fusion Benchmark
    combines independent tests so any single saturated or compromised component cannot dictate
    the leaderboard.
  </p>
</section>

<section class="fusion-section">
  <h2>2. How Our Trimmed-Mean Fusion Works</h2>
  <p>
    Our experiments tested centrality rank weights, softmax weights, and headroom weights
    (<code>1 − SOTA</code>). None beat equal weighting. The winning recipe is simple, transparent,
    and requires zero hand-tuned component weights: <strong><code>TrimMean_z_k7</code></strong>.
  </p>
  <ol class="fusion-steps">
    <li class="fusion-step">
      <span class="fusion-step-num">1</span>
      <h3>Select k diverse benchmarks</h3>
      <p>
        Start from k = 7 coherent, deduplicated component benchmarks (e.g., AA's dense
        7-benchmark core).
      </p>
    </li>
    <li class="fusion-step">
      <span class="fusion-step-num">2</span>
      <h3>Z-standardize each test</h3>
      <p>
        Convert every benchmark's scores to z-scores (mean 0, std 1) so easy and hard scales
        never distort the mix.
      </p>
    </li>
    <li class="fusion-step">
      <span class="fusion-step-num">3</span>
      <h3>Trim 1 high + 1 low</h3>
      <p>
        For each model, sort its k z-scores and drop the single highest and single lowest value
        (keeping the middle k − 2).
      </p>
    </li>
    <li class="fusion-step">
      <span class="fusion-step-num">4</span>
      <h3>Average equally</h3>
      <p>
        Take the unweighted arithmetic mean of the remaining k − 2 z-scores. Diversity—not
        clever weights—does the work.
      </p>
    </li>
  </ol>
  <div class="fusion-formula">
    <strong>Exact definition (<code>TrimMean_z_k</code>):</strong> For model <em>m</em> across
    <em>k ≥ 4</em> benchmarks, let
    <code>z<sub>b</sub>(m) = (s<sub>b</sub>(m) − μ<sub>b</sub>) / σ<sub>b</sub></code> be model
    <em>m</em>'s standardized score on benchmark <em>b</em>. Sort
    <code>z<sub>(1)</sub>(m) ≤ … ≤ z<sub>(k)</sub>(m)</code>, discard
    <code>z<sub>(1)</sub>(m)</code> and <code>z<sub>(k)</sub>(m)</code>, and compute
    <code>TrimMean_z_k(m) = (1 / (k − 2)) · Σ<sub>j=2..k−1</sub> z<sub>(j)</sub>(m)</code>.
  </div>
</section>

<section class="fusion-section">
  <h2>3. Audited Evidence</h2>
  <p>
    Every number below comes from post-audit runs on public Benchmark Radar snapshots, starting
    from the full unified catalog and clearly scoping each dense-matrix supplement with paired
    cohorts and explicit baselines.
  </p>
{_render_catalog_coverage("en", coverage)}

  <h3>3.1 Diversity Beats Clever Weights (Scoped Supplement: Artificial Analysis LOBO)</h3>
  <p>
    Across 22 deduplicated Artificial Analysis benchmarks (595 models) evaluated via
    leave-one-benchmark-out (LOBO) ranking correlation, equal-weight fusion consistently beats the
    top-1 benchmark, while both rank weighting and headroom weighting fail to beat equal weights.
  </p>
  <div class="fusion-table-wrap">
    <table class="fusion-table">
      <thead>
        <tr>
          <th>Comparison (AA LOBO, 595 models)</th>
          <th class="num">Folds</th>
          <th class="num">Median Δρ</th>
          <th class="num">Win Rate</th>
          <th>Takeaway</th>
        </tr>
      </thead>
      <tbody>
        <tr class="fusion-row-highlight">
          <td>Equal-weight top-3 vs. top-1 (all 22 reps)</td>
          <td class="num">22</td>
          <td class="num">+0.0423</td>
          <td class="num">20 / 22</td>
          <td>Fusion beats single-benchmark selection</td>
        </tr>
        <tr class="fusion-row-highlight">
          <td>Equal-weight narrow-category k ≥ 2 vs. raw top-1</td>
          <td class="num">10</td>
          <td class="num">+0.1769</td>
          <td class="num">9 / 14 (all covered)</td>
          <td>Largest lift inside coherent capability slices</td>
        </tr>
        <tr>
          <td>Linear rank weights vs. equal weight (k ≥ 2)</td>
          <td class="num">10</td>
          <td class="num">−0.0181</td>
          <td class="num">1 / 10</td>
          <td>Rank weighting hurts; closed as negative</td>
        </tr>
        <tr>
          <td>Headroom weights (1 − SOTA) vs. equal-weight top-5</td>
          <td class="num">21</td>
          <td class="num">−0.0041</td>
          <td class="num">7 / 21</td>
          <td>Headroom weighting does not beat equal weight</td>
        </tr>
      </tbody>
    </table>
  </div>

  <h3>3.2 Anti-Gaming Robustness &amp; Clean-Accuracy Pareto</h3>
  <p>
    On AA's dense 7-benchmark complete-case core (<code>N = 424</code> models, 100 Monte Carlo
    trials), we separate trivial <code>1/k</code> arithmetic dilution from genuine cross-benchmark
    robustness, test strategic attackers sitting just below the Top-5, and measure clean held-out
    accuracy across the other <strong>14 AA benchmarks</strong> outside the core.
  </p>
  <div class="fusion-charts">
    <figure class="fusion-figure">
      <h3>Strategic Anti-Gaming vs. Clean Accuracy</h3>
      <p class="fusion-figure-sub">
        TM-B (3 Rank 6–20 attackers, +15 pts on max-headroom benchmark) vs. clean 14-benchmark
        LOBO ρ.
      </p>
      {_svg_antigaming_chart("en")}
    </figure>
    <figure class="fusion-figure">
      <h3>True Fusion vs. Exact 1/k Dilution Null</h3>
      <p class="fusion-figure-sub">
        TM-A (20% random models, +15 pts on 1 benchmark): fusion cuts Top-5 hijack to half the
        pure 1/k null at k = 7.
      </p>
      {_svg_dilution_chart("en")}
    </figure>
  </div>
  <div class="fusion-table-wrap">
    <table class="fusion-table">
      <thead>
        <tr>
          <th>Scheme (k = 7, N = 424)</th>
          <th class="num">Clean LOBO ρ (14 bms)</th>
          <th class="num">TM-A Uniform Hijack</th>
          <th class="num">TM-B Strategic Hijack</th>
          <th class="num">TM-C 3-of-7 Correlated</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <td>Single benchmark (attacked)</td>
          <td class="num">0.7014</td>
          <td class="num">70.8%</td>
          <td class="num">40.6%</td>
          <td class="num">—</td>
        </tr>
        <tr>
          <td>Exact 1/k dilution null (+15/7 pts on 1 bench)</td>
          <td class="num">0.7014</td>
          <td class="num">21.2%</td>
          <td class="num">—</td>
          <td class="num">—</td>
        </tr>
        <tr>
          <td><code>Mean_z_k7</code> (equal-weight mean)</td>
          <td class="num">0.8415</td>
          <td class="num">10.8%</td>
          <td class="num">28.6%</td>
          <td class="num">21.0%</td>
        </tr>
        <tr class="fusion-row-highlight">
          <td><code>TrimMean_z_k7</code> (drop 1 high + 1 low)</td>
          <td class="num">0.8566</td>
          <td class="num">11.6%</td>
          <td class="num">0.0%</td>
          <td class="num">35.6%</td>
        </tr>
        <tr>
          <td><code>Median_z_k7</code> (median of 7)</td>
          <td class="num">0.8226</td>
          <td class="num">17.4%</td>
          <td class="num">0.0%</td>
          <td class="num">58.8% (breaks)</td>
        </tr>
      </tbody>
    </table>
  </div>
  <p>
    <strong>Why <code>TrimMean_z_k7</code> is our default:</strong> Under uniform contamination
    (TM-A), <code>Mean_z_k7</code> cuts Top-5 hijack from <strong>70.8% → 10.8%</strong>—twice as
    far as pure <code>1/k</code> dilution (<strong>21.2%</strong>). Yet under a realistic
    strategic attacker just below the Top-5 (TM-B, 3 models ranked 6–20), <code>Mean_z_k7</code>
    still suffers <strong>28.6%</strong> hijack. <code>TrimMean_z_k7</code> drops strategic
    hijack to <strong>0.0%</strong> while <em>improving</em> clean held-out accuracy
    (<strong>0.8566</strong> vs. <strong>0.8415</strong>): robustness without an accuracy tax.
    Note the honest breakdown boundary: <code>Median_z_k7</code> already collapses at 3-of-7
    correlated contamination (a 42.9% minority, <strong>58.8%</strong> hijack), and no fusion
    survives coordinated gaming across a large share of its components.
  </p>

  <h3>3.3 Saturation Compression &amp; Early Staying Power</h3>
  <div class="fusion-two-col">
    <div class="fusion-card">
      <h3>Saturated components lose half their spread</h3>
      <p>
        Across AA's 21 deduplicated percentage-scale benchmarks, the <strong>6 saturated
        benchmarks (SOTA ≥ 0.85)</strong> have a median top-20 frontier IQR of
        <strong>0.0315</strong> (range <strong>0.0623</strong>), versus <strong>0.0612</strong>
        (range <strong>0.1259</strong>) for the <strong>15 unsaturated benchmarks</strong>.
      </p>
      <p>
        When one benchmark flattens at the top, fusion keeps frontier rankings anchored to the
        remaining unsaturated components instead of letting noise near 95% reorder the board.
      </p>
    </div>
    <div class="fusion-card">
      <h3>Day-7 staying power on new benchmark repos</h3>
      <p>
        Why combine early tracking with multi-benchmark fusion over time? Across newly created
        benchmark repositories in daily snapshots (<code>created_at ≥ 2026-10-01</code>):
      </p>
      <p>
        <strong>Day-7 → Day-30 (n = 629):</strong> Spearman <strong>ρ = 0.900</strong>, Top-20
        retention <strong>80% (16/20)</strong>.<br>
        <strong>Day-7 → Day-45 (n = 456):</strong> Spearman <strong>ρ = 0.876</strong>, Top-20
        retention <strong>90% (18/20)</strong>.<br>
        <strong>Slow starters (≤ 2★ at Day 7):</strong> <strong>0 / 20</strong> broke into the
        Top-20.
      </p>
    </div>
  </div>
</section>

<section class="fusion-limits" aria-labelledby="fusion-limits-en">
  <h2 id="fusion-limits-en">4. Honest Limits &amp; What We Retracted</h2>
  <p class="fusion-limits-lede">
    Empirical credibility requires publishing what failed alongside what worked. After strict
    leakage, headroom, and permutation audits, we explicitly reject or bound the following claims:
  </p>
  <ul class="fusion-limits-list">
    <li>
      <strong>We do NOT claim to predict when a benchmark saturates.</strong> Design-time
      <code>Saturation Index</code> prediction on the Benchmark Saturation study
      (<code>n_eff = 60</code> named benchmarks; 46 remaining CSV rows were empty trailing rows)
      failed in 5-fold cross-validation (<strong>CV R² = −0.062</strong>). At
      <code>n = 60</code>, 80% statistical power only detects effects <code>|r| ≥ 0.355</code>;
      a decisive multi-feature test requires roughly <strong>150–200 complete benchmarks</strong>.
    </li>
    <li>
      <strong>Saturation-speed predictability was fully retracted as mathematical coupling.</strong>
      An initial correlation predicting <code>(top1 − SOTA_at_release) / months</code> from
      release SOTA and age turned out to be pure shared-variable arithmetic: shuffling
      <code>top1</code> independently across 200 permutations yielded a null CV
      <strong>R² = +0.572</strong>, <em>higher</em> than the real data's
      <strong>+0.489</strong> (and predicting uncoupled <code>top1</code> directly gave
      <code>R² = −0.054</code>).
    </li>
    <li>
      <strong>6-month SOTA-gain "prediction" was mechanical headroom, and countdown clocks
      fail.</strong> On LLM Stats (<code>n_test = 60</code> across 44 benchmarks), a 1-feature
      headroom baseline <code>1 − S₀</code> achieved <strong>MAE = 0.0467</strong> versus
      <strong>0.0469</strong> for full Pooled Ridge (zero lift from velocity). Exact months-to-85%
      curve extrapolation (<strong>MAE = 8.05 months</strong> sigmoid,
      <strong>9.11 months</strong> linear, <code>n = 37</code>) loses badly to a dumb constant
      8.2-month median (<strong>MAE = 5.02 months</strong>) because step-function capability
      breakthroughs break slope inversion.
    </li>
    <li>
      <strong>Retrospective evaluation dates &amp; sparse heterogeneous matrices limit
      scope.</strong> In Artificial Analysis, <strong>25.6% (1,689 / 6,601)</strong> of dated
      score rows carry a model <code>announcement_date</code> earlier than the benchmark's own
      release date (retrospective evaluation). Meanwhile, ultra-sparse heterogeneous
      partial-overlap fusion (additive Rasch on <code>data/benchmark_scores.yml</code>, density
      <code>1.99%</code>) fails against a single hub (<strong>0 / 8</strong> wins). Fusion
      evidence is strongest on <strong>dense, coherent multi-benchmark matrices</strong> like
      Artificial Analysis—not arbitrary sparse unions.
    </li>
    <li>
      <strong>Correlated multi-benchmark contamination breaks fusion even below a majority.</strong>
      If an adversary games 3 of 7 correlated benchmarks simultaneously (42.9% of the composite,
      +10 pts), <code>Median_z_k7</code> breaks down (<strong>58.8%</strong> Top-5 hijack) and
      <code>TrimMean_z_k7</code> rises to <strong>35.6%</strong>. Fusion raises the cost of gaming;
      it does not replace private holdouts or contamination audits.
    </li>
  </ul>
</section>

<section class="fusion-section">
  <h2>5. Reproducibility, Data Provenance &amp; Explore Next</h2>
  <div class="fusion-provenance">
    All dense-matrix and saturation-spread numbers on this page are directly reproducible by
    running
    <a href="{_AUDIT_SCRIPT_URL}" rel="noopener">
      <code>python3 scripts/audit_fusion_evidence.py</code>
    </a>
    against committed public Benchmark Radar files:
    <ul>
      <li>
        <strong>Dense 7-benchmark core &amp; exclusions:</strong> from
        <a href="{_AA_URL}" rel="noopener">Artificial Analysis (2026-08-25)</a>, we exclude 4
        non-unit or duplicate-variant rows (<code>GDPval-AA v2 (Elo)</code>,
        <code>AA-Briefcase</code>, <code>AA-Omniscience Non-Hallucination Rate</code>,
        <code>Terminal-Bench v2.1</code>), leaving 21 percentage-scale benchmarks. The 7 densest
        form the complete-case core (<code>N = 424</code> models):
        <code>{", ".join(_DENSE7_IDS)}</code>; the remaining 14 unit-scale benchmarks form the
        clean held-out LOBO test set. Monte Carlo trials use fixed
        <code>seed = 20261221</code> (<code>100</code> trials per configuration).
      </li>
      <li>
        <a href="/data/benchmark-index.json">
          Unified catalog index (<code>benchmark-index.json</code>)
        </a>
        — full multi-source benchmark population reported in Section 3.0.
      </li>
      <li>
        <a href="{_LS_URL}" rel="noopener">LLM Stats score snapshot (2026-08-17)</a> — 679 scored
        benchmarks, 5,544 score rows.
      </li>
      <li>
        <a href="{_SAT_URL}" rel="noopener">Benchmark Saturation study (arXiv:2602.16763)</a> — 60
        annotated benchmarks with Saturation Index and release metadata.
      </li>
      <li>
        <a href="{_SCORES_URL}" rel="noopener">
          Curated model-card score archive (<code>data/benchmark_scores.yml</code>)
        </a> — protocol-aware scores with true <code>reported_at</code> publication dates.
      </li>
      <li>
        <a href="{_SNAPS_URL}" rel="noopener">
          Daily discovery &amp; attention snapshots (<code>data/snapshots/</code>)
        </a> — 145 daily snapshots (2026-07-23 through 2026-12-21) for the Day-7 → Day-30 / Day-45
        staying-power cohorts.
      </li>
    </ul>
  </div>
  <div class="fusion-next-links">
    <a href="/saturation/">Explore Saturation curves →</a>
    <a href="/leaderboard/">Explore Landscape &amp; Frontier →</a>
    <a href="/bfe/">Read BFE 13 capability levels →</a>
    <a href="/publications/">Cite Benchmark Radar →</a>
  </div>
</section>
</div>"""


def _zh_body(coverage: dict[str, Any] | None = None) -> str:
    return f"""<div data-lang-content="zh" lang="zh-Hans" hidden>
<header class="blog-hero fusion-hero">
  <p class="fusion-kicker">Benchmark Radar · 方法与审计证据</p>
  <h2 class="blog-title" lang="zh-Hans">
    融合 benchmark（Fusion Benchmark）：组合多个评测，不让单一榜单决定排名
  </h2>
  <p class="blog-lede">
    单一 AI benchmark 会饱和，也容易被刷榜。<strong>融合 benchmark</strong> 把多个评测标准化后
    合成为一个综合指标，让前沿模型必须同时在多项任务上站得住脚——而且无需脆弱的人工调权。
  </p>
</header>
{cite_box(GUIDE_CITE_LEAD, "经审计的公开快照数据（2026 年 12 月）")}

<section class="fusion-stats" aria-label="核心审计数据">
  <div class="fusion-stat">
    <strong>20 / 22</strong>
    <span class="fusion-stat-label">等权融合胜出折数</span>
    <span class="fusion-stat-sub">
      AA 留一法（595 个模型）；中位 Δρ = +0.0423（窄类别 k≥2 为 +0.1769）
    </span>
  </div>
  <div class="fusion-stat">
    <strong>0.0%</strong>
    <span class="fusion-stat-label">定向攻击前 5 劫持率</span>
    <span class="fusion-stat-sub">
      TrimMean_z_k7 对比 Mean_z_k7 的 28.6%（TM-B，第 6–20 名定向刷榜）
    </span>
  </div>
  <div class="fusion-stat">
    <strong>0.8566</strong>
    <span class="fusion-stat-label">干净留出相关性 ρ</span>
    <span class="fusion-stat-sub">
      在 14 个留出 AA benchmark 上，TrimMean_z_k7 超过 Mean_z_k7（0.8415）
    </span>
  </div>
  <div class="fusion-stat">
    <strong>90%</strong>
    <span class="fusion-stat-label">第 7 天 → 第 45 天留存</span>
    <span class="fusion-stat-sub">
      新仓库 Top-20（n=456，ρ=0.876）；第 7 天 ≤2★ 的慢热项目 0/20 进前 20
    </span>
  </div>
</section>

<section class="fusion-section">
  <h2>1. 为什么要做融合 benchmark</h2>
  <p>
    依赖单一 benchmark 有两个现实漏洞。第一，当模型逼近满分天花板时，饱和的 benchmark 会失
    去区分度：在 Artificial Analysis 的 21 个去重百分比尺度 benchmark 中，<strong>6 个已饱和
    benchmark（SOTA ≥ 0.85）</strong>的前 20 名模型分数离散度只有 <strong>15 个未饱和
    benchmark</strong> 的一半左右（中位四分位距 IQR <strong>0.0315</strong> 对比
    <strong>0.0612</strong>）。第二，单一 benchmark 极易被数据污染或针对性过拟合攻破：在单个
    benchmark 上注入 +15 个百分点，随机污染就能劫持 <strong>70.8%</strong> 的前 5 席位，第
    6–20 名定向刷榜者中有 <strong>67.7%</strong> 会冲进前 5。
  </p>
  <p>
    就像模型研发不会只押注单一权重一样，融合 benchmark 把多个独立评测组合起来，让任何一个饱
    和或被污染的子项都无法单独左右榜单。
  </p>
</section>

<section class="fusion-section">
  <h2>2. 我们的去极值均值融合（TrimMean_z_k7）如何工作</h2>
  <p>
    我们实测了中心度排序加权、softmax 加权和余量加权（<code>1 − SOTA</code>），结果无一
    超过等权融合。真正有效的方法简单、透明且零人工调权：<strong><code>TrimMean_z_k7</code>
    </strong>。
  </p>
  <ol class="fusion-steps">
    <li class="fusion-step">
      <span class="fusion-step-num">1</span>
      <h3>选取 k 个互补 benchmark</h3>
      <p>从 k = 7 个去重且一致的组件出发（例如 AA 稠密 7 项核心集）。</p>
    </li>
    <li class="fusion-step">
      <span class="fusion-step-num">2</span>
      <h3>逐项 Z 标准化</h3>
      <p>将每个 benchmark 分数转为 z-score（均值 0、标准差 1），消除难易尺度差异。</p>
    </li>
    <li class="fusion-step">
      <span class="fusion-step-num">3</span>
      <h3>去掉 1 高 + 1 低</h3>
      <p>对每个模型的 k 个 z-score 排序，去掉最高的 1 个和最低的 1 个，保留中间 k − 2 项。</p>
    </li>
    <li class="fusion-step">
      <span class="fusion-step-num">4</span>
      <h3>等权求平均</h3>
      <p>对剩余 k − 2 个 z-score 取无权算术平均。真正起作用的是多样性，而非精巧权重。</p>
    </li>
  </ol>
  <div class="fusion-formula">
    <strong>精确定义（<code>TrimMean_z_k</code>）：</strong>对模型 <em>m</em> 在
    <em>k ≥ 4</em> 个 benchmark 上的分数，先计算标准化分数
    <code>z<sub>b</sub>(m) = (s<sub>b</sub>(m) − μ<sub>b</sub>) / σ<sub>b</sub></code>；
    将其排序为 <code>z<sub>(1)</sub>(m) ≤ … ≤ z<sub>(k)</sub>(m)</code> 后，丢弃
    <code>z<sub>(1)</sub>(m)</code> 与 <code>z<sub>(k)</sub>(m)</code>，计算
    <code>TrimMean_z_k(m) = (1 / (k − 2)) · Σ<sub>j=2..k−1</sub> z<sub>(j)</sub>(m)</code>。
  </div>
</section>

<section class="fusion-section">
  <h2>3. 经审计的实证结果</h2>
  <p>
    以下全部数字均来自公开 Benchmark Radar 快照的后审计实验：先从完整统一目录出发，再明确
    限定稠密矩阵补充实验的样本范围与对照基线。
  </p>
{_render_catalog_coverage("zh", coverage)}

  <h3>3.1 多样性胜过精巧加权（限定补充：Artificial Analysis 留一法）</h3>
  <p>
    在 Artificial Analysis 的 22 个去重 benchmark（595 个模型）留一法（LOBO）排序评估中，
    等权融合稳定优于单一第一名，而排序加权和余量加权都未能超越等权。
  </p>
  <div class="fusion-table-wrap">
    <table class="fusion-table">
      <thead>
        <tr>
          <th>对比方案（AA 留一法，595 个模型）</th>
          <th class="num">折数</th>
          <th class="num">中位 Δρ</th>
          <th class="num">胜率</th>
          <th>结论</th>
        </tr>
      </thead>
      <tbody>
        <tr class="fusion-row-highlight">
          <td>等权 Top-3 对比 Top-1（全部 22 个去重项）</td>
          <td class="num">22</td>
          <td class="num">+0.0423</td>
          <td class="num">20 / 22</td>
          <td>融合稳定优于单一 benchmark</td>
        </tr>
        <tr class="fusion-row-highlight">
          <td>窄类别等权 k ≥ 2 对比全局 Top-1</td>
          <td class="num">10</td>
          <td class="num">+0.1769</td>
          <td class="num">9 / 14（覆盖折）</td>
          <td>在同能力窄类内提升最大</td>
        </tr>
        <tr>
          <td>线性排序加权对比等权（k ≥ 2）</td>
          <td class="num">10</td>
          <td class="num">−0.0181</td>
          <td class="num">1 / 10</td>
          <td>排序加权反而变差（负结果）</td>
        </tr>
        <tr>
          <td>余量加权（1 − SOTA）对比等权 Top-5</td>
          <td class="num">21</td>
          <td class="num">−0.0041</td>
          <td class="num">7 / 21</td>
          <td>余量加权未能超过等权</td>
        </tr>
      </tbody>
    </table>
  </div>

  <h3>3.2 反作弊鲁棒性与干净准确率帕累托</h3>
  <p>
    在 AA 稠密 7 项 benchmark 完全重叠集（<code>N = 424</code> 个模型，100 次蒙特卡洛试验）
    上，我们将纯 <code>1/k</code> 算术稀释与真实跨 benchmark 鲁棒性拆开检验，测试第 6–20 名
    模型的定向刷榜，并在核心集之外的 <strong>14 个 AA 留出 benchmark</strong> 上检验干净排序
    准确率。
  </p>
  <div class="fusion-charts">
    <figure class="fusion-figure">
      <h3>定向反作弊 vs. 干净留出准确率</h3>
      <p class="fusion-figure-sub">
        TM-B（3 个第 6–20 名模型在最大余量项 +15 分）对比 14 个留出项干净相关性 ρ。
      </p>
      {_svg_antigaming_chart("zh")}
    </figure>
    <figure class="fusion-figure">
      <h3>真实融合 vs. 纯 1/k 稀释零假设</h3>
      <p class="fusion-figure-sub">
        TM-A（20% 随机模型在 1 项 +15 分）：k = 7 时真实融合将前 5 劫持率压到纯 1/k 零假设
        的一半。
      </p>
      {_svg_dilution_chart("zh")}
    </figure>
  </div>
  <div class="fusion-table-wrap">
    <table class="fusion-table">
      <thead>
        <tr>
          <th>融合方案（k = 7，N = 424）</th>
          <th class="num">干净留出 ρ（14 项）</th>
          <th class="num">TM-A 随机劫持</th>
          <th class="num">TM-B 定向劫持</th>
          <th class="num">TM-C 3/7 联动污染</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <td>单一 benchmark（被污染）</td>
          <td class="num">0.7014</td>
          <td class="num">70.8%</td>
          <td class="num">40.6%</td>
          <td class="num">—</td>
        </tr>
        <tr>
          <td>纯 1/k 稀释零假设（单项 +15/7 分）</td>
          <td class="num">0.7014</td>
          <td class="num">21.2%</td>
          <td class="num">—</td>
          <td class="num">—</td>
        </tr>
        <tr>
          <td><code>Mean_z_k7</code>（等权均值）</td>
          <td class="num">0.8415</td>
          <td class="num">10.8%</td>
          <td class="num">28.6%</td>
          <td class="num">21.0%</td>
        </tr>
        <tr class="fusion-row-highlight">
          <td><code>TrimMean_z_k7</code>（去 1 高 + 1 低）</td>
          <td class="num">0.8566</td>
          <td class="num">11.6%</td>
          <td class="num">0.0%</td>
          <td class="num">35.6%</td>
        </tr>
        <tr>
          <td><code>Median_z_k7</code>（7 项中位数）</td>
          <td class="num">0.8226</td>
          <td class="num">17.4%</td>
          <td class="num">0.0%</td>
          <td class="num">58.8%（崩溃）</td>
        </tr>
      </tbody>
    </table>
  </div>
  <p>
    <strong>为什么默认选用 <code>TrimMean_z_k7</code>：</strong>在随机污染（TM-A）下，
    <code>Mean_z_k7</code> 把前 5 劫持率从 <strong>70.8% 降到 10.8%</strong>，比纯
    <code>1/k</code> 稀释（<strong>21.2%</strong>）再降一半。但在更现实的定向攻击（TM-B，
    3 个第 6–20 名模型）下，<code>Mean_z_k7</code> 仍有 <strong>28.6%</strong> 劫持率；
    <code>TrimMean_z_k7</code> 则将定向劫持压到 <strong>0.0%</strong>，同时干净留出相关性
    反而高于均值（<strong>0.8566</strong> 对比 <strong>0.8415</strong>），做到鲁棒性零准确率
    损耗。同时必须说明崩溃边界：即使只污染 7 个 benchmark 中的 3 个相关项（占比 42.9%，
    尚未过半），<code>Median_z_k7</code> 就已崩溃（<strong>58.8%</strong> 劫持率）——没有任何
    融合方案能抵御大比例相关子项同时被刷榜。
  </p>

  <h3>3.3 饱和压缩背景与第 7 天留存规律</h3>
  <div class="fusion-two-col">
    <div class="fusion-card">
      <h3>饱和 benchmark 的前沿区分度减半</h3>
      <p>
        在 AA 的 21 个去重百分比 benchmark 中，<strong>6 个饱和 benchmark（SOTA ≥ 0.85）
        </strong>的前 20 名模型中位 IQR 为 <strong>0.0315</strong>（极差
        <strong>0.0623</strong>），而 <strong>15 个未饱和 benchmark</strong> 为
        <strong>0.0612</strong>（极差 <strong>0.1259</strong>）。
      </p>
      <p>
        当单个 benchmark 在顶端趋平时，融合能让排名继续由未饱和子项锚定，而不是被 95% 附近
        的噪声打乱。
      </p>
    </div>
    <div class="fusion-card">
      <h3>新 benchmark 仓库的第 7 天留存规律</h3>
      <p>
        为什么需要将早期追踪与跨 benchmark 融合结合？在每日快照的新建 benchmark 仓库
        （<code>created_at ≥ 2026-10-01</code>）中：
      </p>
      <p>
        <strong>第 7 天 → 第 30 天（n = 629）：</strong>Spearman <strong>ρ = 0.900</strong>，
        Top-20 留存率 <strong>80%（16/20）</strong>。<br>
        <strong>第 7 天 → 第 45 天（n = 456）：</strong>Spearman <strong>ρ = 0.876</strong>，
        Top-20 留存率 <strong>90%（18/20）</strong>。<br>
        <strong>慢热逆袭（第 7 天 ≤ 2★）：</strong><strong>0 / 20</strong> 挤进 Top-20。
      </p>
    </div>
  </div>
</section>

<section class="fusion-limits" aria-labelledby="fusion-limits-zh">
  <h2 id="fusion-limits-zh">4. 诚实的边界与我们撤回的结论</h2>
  <p class="fusion-limits-lede">
    实证可信度不仅来自有效结果，也来自公开写明哪些结论没站住。经过严格的防泄漏、余量消融
    与置换零检验审计，我们明确界定并撤回以下声称：
  </p>
  <ul class="fusion-limits-list">
    <li>
      <strong>我们不声称能够预测 benchmark 何时饱和。</strong>在 Benchmark Saturation 研究数据
      （<code>n_eff = 60</code> 个有名称 benchmark，另 46 行为 CSV 尾部空行）上，用设计期特征
      预测 <code>Saturation Index</code> 在 5 折交叉验证中失败（<strong>CV R² = −0.062</strong>）。
      在 <code>n = 60</code> 下，80% 检验效能只能检出 <code>|r| ≥ 0.355</code> 的强信号；
      要得出决定性结论需要约 <strong>150–200 个完整 benchmark</strong>。
    </li>
    <li>
      <strong>饱和速度预测结论已作为数学耦合伪影完全撤回。</strong>最初用发布期 SOTA 和月龄
      预测 <code>(top1 − SOTA_at_release) / months</code> 的高相关性本质上是共享变量的算术
      耦合：在 200 次打乱 <code>top1</code> 的置换零检验中，随机零模型得到
      <strong>CV R² = +0.572</strong>，反而高于真实数据的 <strong>+0.489</strong>（直接
      预测未耦合的 <code>top1</code> 则为 <code>R² = −0.054</code>）。
    </li>
    <li>
      <strong>6 个月 SOTA 涨幅“预测”实为机械余量，精确倒计时失效。</strong>在 LLM Stats
      （44 个 benchmark，<code>n_test = 60</code>）上，单特征余量 <code>1 − S₀</code> 的
      <strong>MAE = 0.0467</strong>，与完整 Pooled Ridge（<strong>0.0469</strong>）几乎完全
      一致。按曲线外推“距 85% 饱和还有几个月”（<code>n = 37</code>：Sigmoid
      <strong>MAE = 8.05 个月</strong>，线性 <strong>9.11 个月</strong>）显著输给常数 8.2 个
      月中位数基线（<strong>MAE = 5.02 个月</strong>），因为阶跃式能力突破会击穿斜率倒数
      外推。
    </li>
    <li>
      <strong>回溯评测日期与超稀疏异质矩阵限制外推范围。</strong>Artificial Analysis 中
      <strong>25.6%（1,689 / 6,601）</strong>的带日期得分行，其模型
      <code>announcement_date</code> 早于该 benchmark 自身的发布日期（回溯评测）。同时，在超稀
      疏异质矩阵（<code>data/benchmark_scores.yml</code>，密度 <code>1.99%</code>）上做全局
      一维 Rasch 融合对单核心 benchmark <strong>0 / 8</strong> 全败。融合证据目前最强于
      Artificial Analysis 这类<strong>稠密、同构的多 benchmark 矩阵</strong>。
    </li>
    <li>
      <strong>多 benchmark 联动污染甚至在未过半时就会击穿融合。</strong>当攻击者同时在 7 个
      benchmark 中的 3 个相关项（占比 42.9%）上刷高 +10 分时，<code>Median_z_k7</code> 崩溃
      （<strong>58.8%</strong> 劫持率），<code>TrimMean_z_k7</code> 也会升至
      <strong>35.6%</strong>。融合显著提高刷榜成本，但不能替代私有留出集和污染审计。
    </li>
  </ul>
</section>

<section class="fusion-section">
  <h2>5. 可复现脚本、公开数据来源与延伸阅读</h2>
  <div class="fusion-provenance">
    本页的稠密核心与饱和度离散统计均可在仓库根目录运行
    <a href="{_AUDIT_SCRIPT_URL}" rel="noopener">
      <code>python3 scripts/audit_fusion_evidence.py</code>
    </a>
    从公开提交的数据文件直接复现：
    <ul>
      <li>
        <strong>7 项稠密核心与排除项：</strong>在
        <a href="{_AA_URL}" rel="noopener">Artificial Analysis（2026-08-25）</a> 中排除 4 个
        非 [0, 1] 尺度或重复变体行（<code>GDPval-AA v2 (Elo)</code>、<code>AA-Briefcase</code>、
        <code>AA-Omniscience Non-Hallucination Rate</code>、<code>Terminal-Bench v2.1</code>），
        保留 21 个百分比尺度 benchmark。覆盖最密的 7 个构成完全重叠核心（<code>N = 424</code>
        个模型）：<code>{"、".join(_DENSE7_IDS)}</code>；其余 14 个百分比 benchmark 构成干净留出
        留一法测试集。蒙特卡洛试验使用固定随机种子 <code>seed = 20261221</code>（每配置
        <code>100</code> 次）。
      </li>
      <li>
        <a href="/data/benchmark-index.json">
          统一目录索引（<code>benchmark-index.json</code>）
        </a>
        ——第 3.0 节报告的全量多来源 benchmark 目录。
      </li>
      <li>
        <a href="{_LS_URL}" rel="noopener">LLM Stats 分数快照（2026-08-17）</a>
        ——679 个带分 benchmark、5,544 条分数记录。
      </li>
      <li>
        <a href="{_SAT_URL}" rel="noopener">Benchmark Saturation 研究（arXiv:2602.16763）</a>
        ——60 个带 Saturation Index 与发布期元数据的 benchmark。
      </li>
      <li>
        <a href="{_SCORES_URL}" rel="noopener">
          模型卡分数档案（<code>data/benchmark_scores.yml</code>）
        </a>
        ——带真实 <code>reported_at</code> 发表日期的协议感知分数。
      </li>
      <li>
        <a href="{_SNAPS_URL}" rel="noopener">
          每日发现与关注度快照（<code>data/snapshots/</code>）
        </a>
        ——145 天每日快照（2026-07-23 至 2026-12-21），用于第 7 天 → 第 30/45 天留存分析。
      </li>
    </ul>
  </div>
  <div class="fusion-next-links">
    <a href="/saturation/">查看饱和曲线 →</a>
    <a href="/leaderboard/">查看全景与前沿 →</a>
    <a href="/bfe/">查看 BFE 13 级能力分级 →</a>
    <a href="/publications/">引用 Benchmark Radar →</a>
  </div>
</section>
</div>"""


def fusion_body(coverage: dict[str, Any] | None = None) -> str:
    return f'<article class="fusion-article">{_en_body(coverage)}{_zh_body(coverage)}</article>'


def fusion_page(
    dashboard_html: str,
    app_js: str,
    *,
    catalog_coverage: dict[str, Any] | None = None,
) -> str:
    chrome = extract_site_chrome(dashboard_html, active_path=FUSION_PATH)
    canonical = SITE_URL + FUSION_PATH
    page = {
        "@context": "https://schema.org",
        "@type": "WebPage",
        "@id": canonical,
        "name": FUSION_TITLE,
        "url": canonical,
        "description": FUSION_DESCRIPTION,
        "inLanguage": ["en", "zh-Hans"],
        "isPartOf": website_reference(),
        "about": organization_reference(),
    }
    return render_page(
        title=FUSION_TITLE,
        description=FUSION_DESCRIPTION,
        canonical=canonical,
        body=fusion_body(catalog_coverage),
        chrome=chrome,
        chrome_i18n=chrome_i18n_table(chrome, app_js),
        schemas=(
            page,
            breadcrumb_schema(
                ("Benchmark Radar", f"{SITE_URL}/"),
                ("Fusion Benchmark", canonical),
                canonical=canonical,
            ),
        ),
        extra_head='<link rel="stylesheet" href="/assets/fusion.css">',
        view_class="fusion-view",
    )


def write_fusion(
    site_dir: Path,
    *,
    dashboard_html: str | None = None,
    app_js: str | None = None,
) -> dict[str, Any]:
    """Write site/fusion/index.html; return the indexable path list."""
    if dashboard_html is None:
        dashboard_html = (site_dir / "index.html").read_text(encoding="utf-8")
    if app_js is None:
        app_js = (site_dir / "assets" / "app.js").read_text(encoding="utf-8")
    coverage = _catalog_coverage(site_dir)
    output = site_dir / FUSION_PATH.strip("/") / "index.html"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        fusion_page(dashboard_html, app_js, catalog_coverage=coverage), encoding="utf-8"
    )
    return {"paths": [FUSION_PATH], "file": output}


__all__ = ["FUSION_PATH", "fusion_body", "fusion_page", "write_fusion"]
