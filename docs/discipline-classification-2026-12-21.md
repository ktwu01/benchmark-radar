# Catalog Benchmark Discipline Classification

Date: 2026-12-28 (reconciled against full catalog on `main` commit `7458be8c`; original draft 2026-12-21)  
Issue: #1709 — Classify catalog benchmarks by discipline: 22 categories, counts, matrix, and gaps

## Summary

This document classifies all **6,019 catalog benchmark records** across all **11 catalog sources** in `site/data/benchmark-index.json` (built by `benchmark-radar normalize-catalog` on `main` commit `7458be8c`, 2026-12-28) into a fixed 22-category primary discipline taxonomy, with zero uncounted or omitted records.

Every record receives **exactly one primary discipline**, reconciling 100% of the corpus:

- **Assigned from catalog axes (`benchmark_axes.py`):** 4,110 records (68.3%)
- **Assigned from deterministic metadata/text rules** (`name`, `domain`, `categories`, `description`): 1,636 records (27.2%)
- **Broad `General` benchmarks** (known catalog axes, no narrower discipline): 120 records (2.0%)
- **Unresolved `General` records** (`axes.subject == unknown` and `axes.skill == unknown`, insufficient text evidence): 153 records (2.5%)
- **Total reconciled:** **6,019 / 6,019 (100.0%)**

Once all 22 categories are counted in the same pass, **General is no longer the largest bucket** (273 records, 4.5% of the catalog; earlier partial counts that omitted 18 disciplines pushed narrower domains into General). The largest primary disciplines across the full catalog are **Safety, Alignment & Robustness** (861, 14.3%), **Coding** (786, 13.1%), **Agents** (528, 8.8%; 790 or 13.1% combined with Tool Use & Web/Computer Use), **Vision** (517, 8.6%), **Multimodal** (390, 6.5%), **Language & Linguistics** (364, 6.0%), and **Robotics & Embodied AI** (356, 5.9%).

## Frozen catalog scope and per-source coverage

Counts below cover **catalog benchmark records** (`site/data/benchmark-index.json`, one row per source record across all 11 catalog sources; never mixed with discovery artifact records in `radar.json`).

| Catalog source | Records | Share of catalog |
| --- | ---: | ---: |
| `claire_radar` | 2,447 | 40.7% |
| `model_reports` | 783 | 13.0% |
| `llm_stats` | 687 | 11.4% |
| `huggingface_bench` | 607 | 10.1% |
| `harbor_hub` | 544 | 9.0% |
| `opencompass_hub` | 461 | 7.7% |
| `evalscope` | 315 | 5.2% |
| `mteb` | 87 | 1.4% |
| `benchmark_saturation` | 60 | 1.0% |
| `artificial_analysis` | 25 | 0.4% |
| `aider` | 3 | 0.0% |
| **Total catalog records** | **6,019** | **100.0%** |

## Classification rules (deterministic precedence)

Each record is assigned exactly one primary discipline using the catalog's existing five axes (`axes.subject`, `axes.skill`, `axes.modality`, `axes.interaction`, `axes.goal` from `src/benchmark_radar/benchmark_axes.py`) plus case-insensitive word-boundary rules over `name`, `domain`, `categories`, and `description`, evaluated in strict narrow-to-broad order:

1. **Safety, Alignment & Robustness** when `axes.goal` is `safety` or `reliability`, or `axes.subject == cybersecurity`.
2. **Robotics & Embodied AI** when `axes.subject == robotics_embodied`, `axes.modality == spatial_embodied`, or robotics/embodied keywords match.
3. **Web & Computer Use**, then **Tool Use & Function Calling**, when those specific agentic task signatures match.
4. **Specialized vertical domains** in order: **Medicine & Health**, **Law & Policy**, **Finance & Business**, **Education**, **Engineering & Design**.
5. **Coding** when `axes.subject == coding`.
6. **Agents** when `axes.interaction == agentic` or `axes.skill == tool_use` (capturing autonomous agent benchmarks not already routed to Web/Computer Use, Tool Use, Robotics, Coding, or a vertical domain).
7. **Mathematics** (`axes.subject == math`), **Natural Science** (`axes.subject == science`), and **Social Sciences & Humanities** (`axes.subject == humanities_academic` or humanities keywords).
8. **Long Context & Memory**, then **Retrieval & RAG** (`axes.skill == retrieval`, `source == mteb`, or retrieval/RAG keywords).
9. **Speech & Audio** (`axes.modality == audio` or audio/speech keywords), **Multimodal** (`axes.modality == multimodal`), and **Vision** (`axes.modality in {image, video}`).
10. **Text fallbacks** for records with `unknown` or `general` axes matching Mathematics, Natural Science, Coding, Safety/Alignment, or Vision.
11. **Reasoning** (`axes.skill == reasoning` or reasoning keywords), then **Language & Linguistics** (`axes.skill == language` or language/translation keywords).
12. **General** for all remaining broad or under-specified records (explicitly split in the summary above into 120 broad records vs. 153 records with `unknown` axes).

## The 22 categories (full-catalog counts)

| # | Category | Records | Share | Inclusion rule |
| ---: | --- | ---: | ---: | --- |
| 1 | General | 273 | 4.5% | Broad, mixed, or insufficiently specific benchmarks that do not fit a narrower discipline (includes 153 records with `unknown` catalog axes and no narrower text signal). |
| 2 | Multimodal | 390 | 6.5% | Evaluation requires combining two or more modalities (`axes.modality == multimodal`) outside a narrower specialized discipline. |
| 3 | Agents | 528 | 8.8% | Multi-step autonomous or semi-autonomous task completion (`axes.interaction == agentic` or `axes.skill == tool_use`) outside Web/Computer Use, Tool Use, Robotics, or Coding. |
| 4 | Coding | 786 | 13.1% | Code generation, completion, debugging, review, kernels, or software-engineering tasks (`axes.subject == coding` or coding metadata). |
| 5 | Mathematics | 163 | 2.7% | Mathematical problem solving, theorem proving, calculation, and quantitative reasoning (`axes.subject == math` or math metadata). |
| 6 | Natural Science | 146 | 2.4% | Physics, chemistry, biology, earth science, and general scientific knowledge or reasoning (`axes.subject == science` or science metadata). |
| 7 | Medicine & Health | 286 | 4.8% | Clinical, biomedical, public-health, medical imaging, and health-care tasks. |
| 8 | Law & Policy | 121 | 2.0% | Legal reasoning, regulation, policy, compliance, and governance. |
| 9 | Finance & Business | 237 | 3.9% | Finance, accounting, economics, tax, spreadsheet modeling, and enterprise operations. |
| 10 | Education | 69 | 1.1% | Teaching, tutoring, assessment, curriculum, and student learning outcomes. |
| 11 | Language & Linguistics | 364 | 6.0% | Language understanding, translation, multilingual evaluation, and linguistic structure (`axes.skill == language` or language metadata). |
| 12 | Reasoning | 151 | 2.5% | Logic, planning, commonsense, causal, puzzle, and abstract reasoning (`axes.skill == reasoning` or reasoning metadata). |
| 13 | Safety, Alignment & Robustness | 861 | 14.3% | Harm avoidance, refusal, bias, jailbreak resistance, factuality/reliability, and cybersecurity (`axes.goal in {safety, reliability}`, `axes.subject == cybersecurity`, or safety metadata). |
| 14 | Robotics & Embodied AI | 356 | 5.9% | Physical or simulated embodied perception, control, manipulation, autonomous driving, and navigation (`axes.subject == robotics_embodied` or `axes.modality == spatial_embodied`). |
| 15 | Speech & Audio | 134 | 2.2% | Speech recognition, synthesis, audio understanding, turn-taking, and spoken interaction (`axes.modality == audio` or audio metadata). |
| 16 | Vision | 517 | 8.6% | Image or video understanding where vision is the primary evaluated capability (`axes.modality in {image, video}` or vision metadata). |
| 17 | Retrieval & RAG | 139 | 2.3% | Search, retrieval, embeddings, reranking, citation grounding, and RAG (`axes.skill == retrieval`, MTEB records, or retrieval metadata). |
| 18 | Long Context & Memory | 82 | 1.4% | Long-document comprehension, needle-in-a-haystack recall, and persistent memory. |
| 19 | Tool Use & Function Calling | 210 | 3.5% | Selecting, calling, and chaining tools, APIs, or MCP servers with correct arguments. |
| 20 | Web & Computer Use | 52 | 0.9% | Browser, desktop, mobile GUI, and operating-system computer-use interaction. |
| 21 | Social Sciences & Humanities | 112 | 1.9% | History, philosophy, psychology, sociology, culture, arts, and humanities (`axes.subject == humanities_academic` or humanities metadata). |
| 22 | Engineering & Design | 42 | 0.7% | Hardware/chip design, CAD, circuits, manufacturing, and non-software engineering or visual/3D design. |
| | **Total (all 22 categories)** | **6,019** | **100.0%** | **Reconciles to all 6,019 catalog records across 11 sources** |

## Coverage matrix (measured from catalog axes)

Counts below show how each discipline distributes across `axes.modality` (`text`, `image`/`video`, `multimodal`, `audio`, `spatial_embodied`, `unknown`) and `axes.interaction == agentic` in `site/data/benchmark-index.json`:

| Category | Total | Text | Image/Video | Multimodal | Audio | Embodied | Modality unknown | Agentic |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| General | 273 | 189 | 0 | 0 | 0 | 0 | 84 | 0 |
| Multimodal | 390 | 0 | 0 | 390 | 0 | 0 | 0 | 0 |
| Agents | 528 | 469 | 23 | 28 | 5 | 0 | 3 | 527 |
| Coding | 786 | 722 | 21 | 18 | 0 | 0 | 25 | 411 |
| Mathematics | 163 | 130 | 16 | 15 | 0 | 0 | 2 | 0 |
| Natural Science | 146 | 108 | 11 | 21 | 0 | 0 | 6 | 0 |
| Medicine & Health | 286 | 166 | 70 | 43 | 3 | 0 | 4 | 44 |
| Law & Policy | 121 | 112 | 4 | 4 | 0 | 0 | 1 | 43 |
| Finance & Business | 237 | 208 | 13 | 11 | 4 | 0 | 1 | 110 |
| Education | 69 | 54 | 7 | 8 | 0 | 0 | 0 | 6 |
| Language & Linguistics | 364 | 364 | 0 | 0 | 0 | 0 | 0 | 0 |
| Reasoning | 151 | 146 | 0 | 0 | 0 | 0 | 5 | 0 |
| Safety, Alignment & Robustness | 861 | 709 | 76 | 52 | 9 | 10 | 5 | 298 |
| Robotics & Embodied AI | 356 | 61 | 58 | 38 | 1 | 142 | 56 | 174 |
| Speech & Audio | 134 | 10 | 7 | 35 | 77 | 0 | 5 | 0 |
| Vision | 517 | 4 | 512 | 0 | 0 | 0 | 1 | 0 |
| Retrieval & RAG | 139 | 87 | 28 | 19 | 5 | 0 | 0 | 0 |
| Long Context & Memory | 82 | 60 | 15 | 6 | 0 | 0 | 1 | 0 |
| Tool Use & Function Calling | 210 | 179 | 12 | 19 | 0 | 0 | 0 | 180 |
| Web & Computer Use | 52 | 19 | 24 | 9 | 0 | 0 | 0 | 47 |
| Social Sciences & Humanities | 112 | 83 | 14 | 13 | 1 | 0 | 1 | 0 |
| Engineering & Design | 42 | 28 | 4 | 10 | 0 | 0 | 0 | 13 |
| **Total** | **6,019** | **3,908** | **915** | **739** | **105** | **152** | **200** | **1,853** |

## Per-source distribution

| Category | `claire_radar` | `model_reports` | `llm_stats` | `huggingface_bench` | `harbor_hub` | Other 6 sources | Total |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| General | 25 | 7 | 13 | 171 | 25 | 32 | 273 |
| Multimodal | 110 | 22 | 15 | 176 | 0 | 67 | 390 |
| Agents | 202 | 85 | 33 | 0 | 165 | 43 | 528 |
| Coding | 177 | 167 | 141 | 16 | 203 | 82 | 786 |
| Mathematics | 35 | 22 | 56 | 2 | 2 | 46 | 163 |
| Natural Science | 63 | 37 | 17 | 4 | 3 | 22 | 146 |
| Medicine & Health | 160 | 13 | 39 | 4 | 13 | 57 | 286 |
| Law & Policy | 60 | 7 | 13 | 3 | 18 | 20 | 121 |
| Finance & Business | 129 | 25 | 22 | 3 | 35 | 23 | 237 |
| Education | 14 | 1 | 19 | 1 | 4 | 30 | 69 |
| Language & Linguistics | 204 | 5 | 13 | 64 | 0 | 78 | 364 |
| Reasoning | 47 | 13 | 23 | 2 | 5 | 61 | 151 |
| Safety, Alignment & Robustness | 422 | 277 | 42 | 5 | 20 | 95 | 861 |
| Robotics & Embodied AI | 243 | 15 | 39 | 6 | 25 | 28 | 356 |
| Speech & Audio | 58 | 16 | 18 | 20 | 1 | 21 | 134 |
| Vision | 233 | 31 | 75 | 118 | 0 | 60 | 517 |
| Retrieval & RAG | 43 | 3 | 11 | 8 | 0 | 74 | 139 |
| Long Context & Memory | 13 | 10 | 28 | 3 | 0 | 28 | 82 |
| Tool Use & Function Calling | 120 | 8 | 39 | 1 | 14 | 28 | 210 |
| Web & Computer Use | 18 | 7 | 13 | 0 | 8 | 6 | 52 |
| Social Sciences & Humanities | 35 | 12 | 16 | 0 | 1 | 48 | 112 |
| Engineering & Design | 36 | 0 | 2 | 0 | 2 | 2 | 42 |
| **Total** | **2,447** | **783** | **687** | **607** | **544** | **951** | **6,019** |

## Gaps and risks

### 1. Under-represented non-software disciplines

Across all 6,019 catalog records, **Engineering & Design** (42, 0.7%), **Web & Computer Use** (52, 0.9%), **Education** (69, 1.1%), **Long Context & Memory** (82, 1.4%), **Social Sciences & Humanities** (112, 1.9%), and **Law & Policy** (121, 2.0%) each make up 2% or less of the catalog. Some of this reflects true evaluation-ecosystem skew toward coding, safety, and agents; some reflects web/GUI benchmarks currently tagged generically under `Agents` or `Vision` without explicit GUI keywords.

### 2. Unresolved records waiting for axis review

153 of the 273 records in **General** (56.0%) have both `axes.subject == unknown` and `axes.skill == unknown` (primarily terse Hugging Face dataset or Harbor Hub records with minimal descriptions). Keeping them explicitly accounted for inside **General** avoids silent drops while marking them as candidates for `data/catalog/axis_reviews.yml`.

### 3. Single-label vs. multi-axis trade-off

Forcing each benchmark into one primary discipline makes counts sum cleanly to 100%, but hides cross-cutting structure—for example, a medical vision benchmark is counted once under **Medicine & Health** (with its `Image/Video` or `Multimodal` modality visible in the coverage matrix above), and a coding-agent benchmark is counted once under **Coding** (with its `Agentic` count shown in the rightmost column). For multi-dimensional filtering on the site and CLI, prefer the five orthogonal axes in `src/benchmark_radar/benchmark_axes.py`.
