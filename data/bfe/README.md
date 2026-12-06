# Benchmarks' First Exam levels for model-card benchmarks

These files place the benchmarks that AI model cards report on the BFE 1.0 scale
(L0 to L12). The [/bfe/](https://benchmark-radar.org/bfe/) page and each
benchmark page read them. Both files are source inputs. The build reads them and
writes `site/data/bfe.json`, `site/bfe/` and the level block on benchmark pages.

## Files

| File | What it holds | Written by |
| --- | --- | --- |
| `model_card_levels.jsonl` | One BFE label per benchmark (210 rows): level, rationale, the source the labeller read, and the scored outcome. | Copied verbatim from the BFE paper repository, `labels/agy-quadrant-v1/labels.jsonl` |
| `model_card_census_v0.18.0.json` | Per benchmark: how many model cards report it and which organizations. Totals and the source commit. | `python3 scripts/build_bfe_census.py` |

## Population

The population is every benchmark that 2 or more documents in
`data/model_cards.yml` report. A document counts once per benchmark, however
many results it lists.

## Frozen at v0.18.0

The census reads the registry at release v0.18.0, commit
`c177ce9148ee7d92a2734508b602e933ed429402` (the #1479 merge). It does not read
the working tree. Cards added after that release do not change the page. kw
made this decision so the published counts stay fixed.

Totals at the freeze: 121 model cards, 18 organizations, 210 benchmarks in 2 or
more cards, 1,759 mentions. Of the 210 labels, 169 have a level, 33 are
`unclassified` and 8 are `meta-evaluation`.

## Labeller

Gemini 4 Neon, run in Antigravity (`labeller: "Antigravity (Gemini 4 Neon)"`),
wrote each label on 2026-12-06. It read the benchmark's own source (paper,
repository or page), recorded in `evidence_url`. **The labels are not
human-audited.**

- `unclassified`: the source did not describe the task, its scoring or a single
  level clearly enough. Many are internal evaluations.
- `meta-evaluation`: a composite index, leaderboard, arena or harness rather
  than one task.

## Rules

- Join a label to a catalog record only by `record_id`
  (`model-reports:<benchmark_id>`). Never join by name.
- Do not edit a label here. Change it in the paper repository and copy the
  file again.
- To move the freeze to another release, get kw's approval first. Then rerun
  `scripts/build_bfe_census.py --commit <sha>` and update `FREEZE_RELEASE` and
  `FREEZE_COMMIT` in `src/benchmark_radar/bfe.py`.
- `benchmark_radar.bfe.load_bfe` fails the build when the labels, the census
  and the registry disagree.

## Cite

- Koutian Wu, Ergan Shang. Benchmarks' First Exam: 13 Levels of AI Benchmarks.
  <https://arxiv.org/abs/2612.02337>
- Benchmark Radar technical report: <https://arxiv.org/abs/2609.11115>
