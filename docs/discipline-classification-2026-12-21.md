# Catalog Benchmark Discipline Classification

Date: 2026-12-21  
Issue: #1709 — Classify catalog benchmarks by discipline: 22 categories, counts, matrix, and gaps

## Summary

This document proposes a fixed 22-category discipline taxonomy for catalog benchmarks, records the headline summary counts, provides a coverage matrix, and identifies the main classification gaps to resolve before the taxonomy is treated as canonical.

### Headline counts

| Category | Count | Share of the four headline categories |
| --- | ---: | ---: |
| General | 1,223 | 45.9% |
| Multimodal | 636 | 23.9% |
| Agents | 485 | 18.2% |
| Coding | 318 | 11.9% |
| **Total (these four categories)** | **2,662** | **100.0%** |

General is the largest category by a wide margin. That is both a finding and a warning: a large General bucket usually means many benchmarks are genuinely broad, but it can also hide narrower disciplines that source labels did not distinguish.

## Classification rules

1. Assign exactly one **primary discipline** to every benchmark in scope.
2. Add secondary disciplines only when the benchmark's task, inputs, or scoring clearly span another category; do not use secondary labels to inflate counts.
3. Prefer the narrowest category supported by the benchmark description, paper, dataset, and scoring method.
4. Keep a benchmark in **General** only when it is intentionally broad or the available evidence does not support a narrower discipline.
5. Classify by what is evaluated, not by the model type a benchmark is commonly used with. For example, a vision-language task scored on chart understanding is Multimodal or Vision, not General merely because general-purpose models take it.
6. When agent behavior is the object of evaluation, prefer Agents, Web & Computer Use, Robotics & Embodied AI, or Tool Use & Function Calling over the underlying domain, and record the domain as secondary.

## The 22 categories

| # | Category | Count | Inclusion rule |
| ---: | --- | ---: | --- |
| 1 | General | 1,223 | Broad, mixed, or insufficiently specific benchmarks that do not fit a narrower discipline. |
| 2 | Multimodal | 636 | Evaluation requires combining two or more modalities, such as text with image, audio, or video. |
| 3 | Agents | 485 | Multi-step autonomous or semi-autonomous task completion is the primary object of evaluation. |
| 4 | Coding | 318 | Code generation, completion, debugging, review, or software-engineering tasks. |
| 5 | Mathematics | — | Mathematical problem solving, proof, calculation, and quantitative reasoning. |
| 6 | Natural Science | — | Physics, chemistry, biology, earth science, and general scientific knowledge or reasoning. |
| 7 | Medicine & Health | — | Clinical, biomedical, public-health, and health-care tasks. |
| 8 | Law & Policy | — | Legal reasoning, regulation, policy, compliance, and governance. |
| 9 | Finance & Business | — | Finance, accounting, economics, management, and business operations. |
| 10 | Education | — | Teaching, tutoring, assessment, curriculum, and learning outcomes. |
| 11 | Language & Linguistics | — | Language understanding, translation, multilingual ability, and linguistic structure. |
| 12 | Reasoning | — | Logic, planning, commonsense, causal, and abstract reasoning not tied to a narrower domain. |
| 13 | Safety, Alignment & Robustness | — | Harm avoidance, refusal behavior, bias, jailbreak resistance, reliability, and alignment. |
| 14 | Robotics & Embodied AI | — | Physical or simulated embodied perception, control, manipulation, and navigation. |
| 15 | Speech & Audio | — | Speech recognition, synthesis, audio understanding, and spoken interaction. |
| 16 | Vision | — | Image or video understanding where vision is the primary evaluated capability. |
| 17 | Retrieval & RAG | — | Search, retrieval, grounding, citation, and retrieval-augmented generation. |
| 18 | Long Context & Memory | — | Long-document use, recall over extended context, and persistent memory. |
| 19 | Tool Use & Function Calling | — | Selecting, calling, and chaining tools or APIs with correct arguments. |
| 20 | Web & Computer Use | — | Browser, desktop, and application interaction in a computer environment. |
| 21 | Social Sciences & Humanities | — | History, philosophy, psychology, sociology, arts, and related humanities or social-science tasks. |
| 22 | Engineering & Design | — | Engineering analysis, design, CAD, manufacturing, and technical systems outside software coding. |

Counts marked "—" are not estimated in this document. They must be produced by the same classification pass as the four headline counts so that all 22 categories reconcile to one catalog scope; publishing invented or separately estimated counts would make the matrix and gaps unreliable.

## Coverage matrix

Legend: `●` primary fit, `○` common secondary fit, `—` uncommon.

| Category | Text | Vision / video | Audio / speech | Code | Tool / interactive | Domain knowledge |
| --- | --- | --- | --- | --- | --- | --- |
| General | ● | ○ | ○ | ○ | ○ | ○ |
| Multimodal | ● | ● | ● | ○ | ○ | ○ |
| Agents | ● | ○ | ○ | ○ | ● | ○ |
| Coding | ● | — | — | ● | ○ | ○ |
| Mathematics | ● | ○ | — | ○ | — | ● |
| Natural Science | ● | ○ | — | ○ | — | ● |
| Medicine & Health | ● | ○ | ○ | — | — | ● |
| Law & Policy | ● | — | — | — | — | ● |
| Finance & Business | ● | ○ | — | ○ | ○ | ● |
| Education | ● | ○ | ○ | ○ | ○ | ● |
| Language & Linguistics | ● | — | ○ | — | — | ● |
| Reasoning | ● | ○ | — | ○ | — | ○ |
| Safety, Alignment & Robustness | ● | ○ | ○ | ○ | ○ | ○ |
| Robotics & Embodied AI | ○ | ● | ○ | ○ | ● | ○ |
| Speech & Audio | ○ | — | ● | — | ○ | ○ |
| Vision | ○ | ● | — | — | — | ○ |
| Retrieval & RAG | ● | ○ | — | ○ | ● | ○ |
| Long Context & Memory | ● | ○ | ○ | ○ | ○ | ○ |
| Tool Use & Function Calling | ● | ○ | — | ○ | ● | ○ |
| Web & Computer Use | ● | ● | — | ○ | ● | ○ |
| Social Sciences & Humanities | ● | ○ | ○ | — | — | ● |
| Engineering & Design | ● | ○ | — | ○ | ○ | ● |

## Gaps and risks

### 1. General is likely over-absorbing narrower disciplines

At 1,223, General is 45.9% of the four headline categories and nearly twice Multimodal (636). Before treating that as true catalog composition, sample General records and check how many should move to Reasoning, Language & Linguistics, Natural Science, Social Sciences & Humanities, or another narrower category.

### 2. Multimodal overlaps Vision and Speech & Audio

Multimodal (636) should mean the combination of modalities is essential. Single-modality image, video, speech, or audio benchmarks belong in Vision or Speech & Audio, with Multimodal as a secondary label only when cross-modal integration is scored.

### 3. Agent-adjacent boundaries need enforcement

Agents (485) overlaps Tool Use & Function Calling, Web & Computer Use, and Robotics & Embodied AI. Use Agents for general multi-step autonomy, and the narrower categories when the environment or interface is the defining feature.

### 4. Coding may be undercounted outside software labels

Coding (318) can miss code-heavy benchmarks filed under Agents, Mathematics, Engineering & Design, or General. The classification pass should check whether code is the evaluated artifact or merely a tool used to answer.

### 5. Domain disciplines need a full count before gap claims are made

Medicine & Health, Law & Policy, Finance & Business, Education, and Engineering & Design are the categories most likely to look sparse if source labels favored capability names over subject matter. No gap claim for these disciplines should be published until their counts come from the same pass as General 1,223, Multimodal 636, Agents 485, and Coding 318.

### 6. Sparse matrix cells are review prompts, not automatic gaps

Empty or uncommon cells in the matrix (for example, audio-first Law & Policy or vision-first Finance & Business) may reflect real evaluation practice rather than missing coverage. Treat a sparse cell as a gap only when there is a plausible benchmark task, a scoring method, and a user need for that combination.

## Recommended next steps

1. Run the 22-category classification over a single frozen catalog scope and publish all 22 counts together.
2. Manually review a sample of General records and every category boundary named above.
3. Recompute the matrix from primary and secondary labels instead of maintaining it by hand.
4. Add validation so category names come only from this fixed list of 22.
5. Keep this pull request unmerged until the counts, matrix, and gaps have been reviewed against the catalog export used for the classification.
