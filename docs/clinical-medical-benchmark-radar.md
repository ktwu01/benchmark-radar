# Clinical and medical benchmark radar

Looking for the benchmarks people use to test AI on medicine? This page lists the
established clinical and medical AI benchmarks in Benchmark Radar, says which ones
were already here, and which ones this backfill added.

The surprising part: before this backfill, the hand-curated registry held only five
`health` records. Of the 44 added here, 14 were already in the catalog under another
source, MedMCQA and PubMedQA among them, but had no registry id for a model card to
cite. The other 30 had no record with a matching name in any source.

## Use the radar

Search the public catalog for `medical`, `clinical`, a subtopic such as `EHR`,
`diagnosis` or `medical VQA`, or a benchmark name:

- Web: [Benchmark Radar search](https://benchmark-radar.org/?q=medical)
- CLI: `benchmark-radar search --query medical --limit 50`
- A working example is [HealthBench](https://benchmark-radar.org/benchmarks/healthbench-2/),
  an existing record that 15 registered vendor documents report.

The `health` domain is a discovery label, not a quality ranking. A release date is
recorded only when the cited source gives a complete `YYYY-MM-DD` date; otherwise it
stays unset. MentalHealthBench has no date for another reason: its announcement is
dated 2026-09-23, one day after the first registered card that reports it. No scores
were added.

## Coverage

The `added` and `curated` entries were checked against their primary source, 35 on
2026-12-19 and 15 on 2026-12-26. Names and aliases were matched
against every catalog source after removing case and punctuation; no fuzzy merge was used. Status is one of:

- `added`: new `health` record in `data/model_cards.yml`. Where the benchmark was
  already in the catalog under another source, that key is shown too. Both records
  stay, and the registry id lets a vendor card cite the benchmark.
- `curated`: was `uncategorized` in `data/model_cards.yml`; now `health`, with a
  source link and a caveat written from that source.
- `existing`: already a `health` record in `data/model_cards.yml`.
- `existing (other source)`: only in the catalog from another source.

| Benchmark | Registry id or catalog key | Status | Source |
| --- | --- | --- | --- |
| MedMCQA | `medmcqa` (also `evalscope:med_mcqa`) | added | [Paper](https://arxiv.org/abs/2203.14371) |
| PubMedQA | `pubmedqa` (also `evalscope:pubmedqa`) | added | [Paper](https://arxiv.org/abs/1909.06146) |
| MultiMedQA | `multimedqa` | added | [Paper](https://arxiv.org/abs/2212.13138) |
| AgentClinic | `agentclinic` | added | [Paper](https://arxiv.org/abs/2405.07960) |
| MedAgentBench | `medagentbench` (also `harbor-hub:stanford/medagentbench`) | added | [Paper](https://arxiv.org/abs/2501.14654) |
| MedHELM | `medhelm` | added | [Paper](https://arxiv.org/abs/2505.23802) |
| EHRSHOT | `ehrshot` | added | [Paper](https://arxiv.org/abs/2307.02028) |
| emrQA | `emrqa` | added | [Paper](https://arxiv.org/abs/1809.00732) |
| PathVQA | `pathvqa` | added | [Paper](https://arxiv.org/abs/2003.10286) |
| MedConceptsQA | `medconceptsqa` | added | [Paper](https://arxiv.org/abs/2405.07348) |
| CRAFT-MD | `craft_md` | added | [Paper](https://www.nature.com/articles/s41591-024-03328-5) |
| TREC Clinical Trials Track 2021 | `trec_clinical_trials_2021` | added | [Website](https://www.trec-cds.org/2021.html) |
| DDXPlus | `ddxplus` | added | [Paper](https://arxiv.org/abs/2205.09148) |
| BioASQ | `bioasq` | added | [Paper](https://bmcbioinformatics.biomedcentral.com/articles/10.1186/s12859-015-0564-6) |
| MedNLI | `mednli` | added | [Paper](https://arxiv.org/abs/1808.06752) |
| MIMIC-III Benchmarks | `mimic_iii_benchmarks` | added | [Paper](https://arxiv.org/abs/1703.07771) |
| BLURB | `blurb` | added | [Paper](https://arxiv.org/abs/2007.15779) |
| MedMNIST v2 | `medmnist_v2` | added | [Paper](https://arxiv.org/abs/2110.14795) |
| OmniMedVQA | `omnimedvqa` | added | [Paper](https://arxiv.org/abs/2402.09181) |
| Med-HALT | `med_halt` | added | [Paper](https://arxiv.org/abs/2307.15343) |
| Medbullets | `medbullets` | added | [Dataset](https://github.com/HanjieChen/ChallengeClinicalQA/tree/main/medbullets)<br>[Paper](https://arxiv.org/abs/2402.18060) |
| JAMA Clinical Challenge | `jama_clinical_challenge` | added | [Website](https://jamanetwork.com/collections/44038/clinical-challenge)<br>[Paper](https://arxiv.org/abs/2402.18060) |
| MedS-Bench | `meds_bench` (also `huggingface-bench:Henrychur/MedS-Bench`) | added | [Paper](https://arxiv.org/abs/2408.12547) |
| MMedBench | `mmedbench` (also `huggingface-bench:Henrychur/MMedBench`) | added | [Paper](https://arxiv.org/abs/2402.13963) |
| CMExam | `cmexam` | added | [Paper](https://arxiv.org/abs/2306.03030) |
| MedR-Bench | `medr_bench` | added | [Paper](https://arxiv.org/abs/2503.04691) |
| DiagnosisArena | `diagnosisarena` | added | [Paper](https://arxiv.org/abs/2505.14107) |
| MedCaseReasoning | `medcasereasoning` | added | [Paper](https://arxiv.org/abs/2505.11733) |
| SDBench | `sdbench` | added | [Paper](https://arxiv.org/abs/2506.22405) |
| ACI-Bench | `aci_bench` | added | [Paper](https://arxiv.org/abs/2306.02022) |
| LongHealth | `longhealth` | added | [Paper](https://arxiv.org/abs/2401.14490) |
| MedAlign | `medalign` | added | [Paper](https://arxiv.org/abs/2308.14089) |
| EHRSQL | `ehrsql` | added | [Paper](https://arxiv.org/abs/2301.07695) |
| AfriMed-QA | `afrimed_qa` | added | [Paper](https://arxiv.org/abs/2411.15640) |
| MIMIC-CDM | `mimic_cdm` | added | [Paper](https://www.nature.com/articles/s41591-024-03097-1) |
| HealthBench | `healthbench` | existing | [Website](https://openai.com/index/healthbench/) |
| HealthBench Professional | `healthbench_professional` | existing | [Paper](https://cdn.openai.com/dd128428-0184-4e25-b155-3a7686c7d744/HealthBench-Professional.pdf) |
| Med-Fact | `med_fact` | existing | [Paper](https://aclanthology.org/2023.eacl-main.194/) |
| LifeSci Diamond | `lifesci_diamond` | existing | [Website](https://www.arca.inc/blog/lifesci-diamond) |
| OncologyBench | `latchbio_oncologybench` | existing | [Repository](https://github.com/latchbio/oncologybench/blob/96eb31b7e5611dd8f5c178d9b962d6e0cc1a4c76/README.md) |
| MedXpertQA | `medxpertqa` | curated | [Paper](https://arxiv.org/abs/2501.18362) |
| MedCalc-Bench Verified | `medcalc_bench_verified` | curated | [Repository](https://github.com/nikhilk7153/MedCalc-Bench-Verified) |
| SLAKE | `slake` | curated | [Paper](https://arxiv.org/abs/2102.09542) |
| PMC-VQA | `pmc_vqa` | curated | [Paper](https://arxiv.org/abs/2305.10415) |
| MentalHealthBench | `mentalhealthbench` | curated | [Website](https://openai.com/index/introducing-mentalhealthbench/) |
| PhysicianBench | `physicianbench` | curated | [Paper](https://arxiv.org/abs/2605.02240) |
| MedQA (USMLE) | `medqa` (also `benchmark-saturation:59`) | added | [Paper](https://arxiv.org/abs/2009.13081) |
| HEAD-QA | `benchmark-saturation:29` | existing (other source) | catalog record |
| CheXpert | `chexpert` (also `llm-stats:chexpert-cxr`) | added | [Paper](https://arxiv.org/abs/1901.07031) |
| VQA-RAD | `vqa_rad` (also `llm-stats:vqa-rad`) | added | [Paper](https://www.nature.com/articles/sdata2018251) |
| MedCalc-Bench | `medcalc_bench` (also `opencompass:1241`) | added | [Paper](https://arxiv.org/abs/2406.12036) |
| EHRNoteQA | `ehrnoteqa` (also `opencompass:1327`) | added | [Paper](https://arxiv.org/abs/2402.16040) |
| MedSafetyBench | `medsafetybench` (also `opencompass:1331`) | added | [Paper](https://arxiv.org/abs/2403.03744) |
| MedHallu | `medhallu` (also `opencompass:1548`) | added | [Paper](https://arxiv.org/abs/2502.14302) |
| CMB | `cmb` (also `opencompass:1137`) | added | [Paper](https://arxiv.org/abs/2308.08833) |
| GMAI-MMBench | `gmai_mmbench` (also `huggingface-bench:OpenGVLab/GMAI-MMBench`, `opencompass:1927`) | added | [Paper](https://arxiv.org/abs/2408.03361) |

## Maintenance

Add a benchmark only after opening its paper, dataset card or official site, and
write the caveat from that source. Do not fuzzy-merge: a variant such as
MedCalc-Bench Verified stays separate from MedCalc-Bench until two independent
identity anchors justify an entry in `data/catalog/identity.yml`. Assigning the
`health-medicine` Library direction is a separate reviewed step in
`data/catalog/library_direction_reviews.yml`.
