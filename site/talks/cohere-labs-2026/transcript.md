# Transcript — Benchmark Radar: Keeping a Living Map of AI Evaluation

Cohere Labs Open Science Community · November 29, 2026 · Koutian Wu  
Slides: [`index.html`](index.html) (`#1`–`#23`)

---

## 1. Benchmark Radar

Hi everyone. Thanks to Prahitha Movva and Cohere Labs for having me. I'm Koutian Wu at UT Austin. Benchmark Radar is built by the sixteen people on this slide. Today I'll show what our benchmark data tells us, and share a six-step check your team can use on Monday.

## 2. Before you build an eval

Every benchmark builder knows this problem. You have an idea for a new eval. First, you have to check if someone already built it.

The answers sit in six different places: arXiv, GitHub, Hugging Face, model cards, reports, and leaderboards. Even when you find a name, you still have to ask: what does it test, is the code still there, and who ran it? Meanwhile, 2,940 new benchmark releases came out in 90 days. We didn't think of building a tracker until Lin Shi pushed us to do it. Credit to Lin. We built Benchmark Radar for ourselves because checking new benchmarks by hand every day was too slow.

## 3. Credit assignment: 225 leads, 2 papers

Here is one real search by our co-author Jiayu Wang. He wanted to build an eval on credit assignment in agent training with small Qwen models. He asked: did anyone already do this in August 2026?

He connected a coding agent to Benchmark Radar. It found 225 matches. 47 matched every word. 38 were from August. Then Jiayu opened those papers and checked all four rules by hand. Only two matched: SRPO and HindSearch. That split is the point of Radar. The tool narrows the pile, and the human makes the call.

## 4. What Benchmark Radar is

Benchmark Radar is a live database and search engine for AI benchmarks. We have 52,120 records from 41 public sources, updated every day. One note: 52,120 is records collected, not unique benchmarks, because one benchmark can show up on arXiv, GitHub, and a leaderboard. Everything is open. On GitHub, the pipeline is MIT and the web UI is AGPL-3.0. On Hugging Face, the dataset is MIT, and third-party data keeps its own terms.

## 5. Who is viewing or using it

*(Keep short.)* This slide is not about flexing logos. It just shows that people who build and report on benchmarks already check Radar. We use careful words: viewing or using, across 37 labs, companies, and schools.

## 6. How it works

It works in three steps. First, Discover: we check 41 public sources every day. Second, Extract: every score keeps its source, who reported it, and the date. Third, Track: we keep the full history so new scores and versions stay visible. This screenshot is the homepage.

## 7. Benchmarks’ First Exam

Benchmarks are not all the same kind of test. The word "benchmark" covers a 30-second quiz and a 40-hour agent task.

So in my paper *Benchmarks' First Exam*, we put AI benchmarks on 13 levels, from L0 to L12, based on what it takes to pass.

Level 0 is Retrieval. The answer is already in a source, and the model just finds it and copies it back, like needle-in-a-haystack or basic RAG lookup. Level 1 is Quiz questions, like MMLU and GSM8K. Top scores are 87 to 97%, so Level 1 is basically solved. Level 2 is Expert-level questions, like Humanity's Last Exam and FrontierMath. They started under 10% and reached about 50% in under two years.

Level 3 is Real coding work. Models that score 84 to 89% on toy code drop to 25 to 34% on real codebases. Level 4 is Long agent tasks. METR estimates top models finish half of roughly 40-hour expert tasks, with a wide error bar. Level 5 is Whole jobs. Mercor estimates about 90% of US work hours still have little or no benchmark coverage. Level 6 is Testing the tests, where audits live. A 2026 study found that tests with the same score format can agree more than tests for the same skill. Level 7 is Reproducing research where someone already has the answer. ResearchClawBench is rediscovery, and PaperBench is replication. New answers nobody knows yet start at Level 9. *(Mention: click the `i` button on any row online to see its source.)*

## 8. The ladder keeps going

Above Level 7, the ladder keeps going. On the right is the closest benchmark today, and what is still missing. Level 8, self-improvement, is still fixed engineering tasks like RE-Bench and MLE-bench. Level 9, open problems, only has a real foothold in math, where a program can check a new proof. Level 10 is hidden facts that the world reveals later, like ForecastBench. Level 11 is chaotic systems, like WeatherBench 2, which still scores 2020 weather on past data. Level 12, Laplace's demon, is the ceiling — no test can cover everything.

Credit to Hejia Geng and the AItonomy Foundation's AI4S Benchmark Index Tree for the stage names and that 32-of-361 science count, plus Jakub Pachocki and Brian Keating's Artificial Einstein Test. Quick disclosure: I'm a co-author of ResearchClawBench on the last slide. If your team builds evals, the open space is at the top of this ladder.

## 9. What changes as you climb

Here is the main point of the ladder: one level does not predict the next. Claude Opus 4.5 gets 80.9% on SWE-bench Verified, then 45.9% on SWE-bench Pro. Those two use different harnesses; Anthropic's own Pro score is 52.0%, still 29 points lower. Same on ARC-AGI: o3 gets 53% on ARC-AGI-1 and 2.9% on ARC-AGI-2. Our co-author Qiming Bao found a similar gap in an IJCAI 2024 paper on abstract reasoning. Qiming's dataset, PARARULE-Plus, is in OpenAI Evals.

Progress is real at every level — GDPval rose from 47.6% to 70.9% in three months. Just don't use a Level 1 score to answer a Level 4 question.

## 10. Hard is not the same as unknown

Now let's count where real benchmarks sit on this ladder. In *Benchmarks' First Exam* — live at benchmarkfirstexam.com, Zenodo, and alphaXiv — I ran all 33,735 Benchmark Radar records from July to November through the 13 levels. 4,631 records had enough detail to get a level — 4,525 after removing exact duplicates.

Look at the chart on the right. Blue is new benchmarks. Orange striped is catalog benchmarks. We broke the x-axis between 14% and 50% because Level 1 quiz questions dwarf everything else. Three in four new benchmarks — 74.0% of 2,555 — still test one known answer. In catalogs, it is 90.4%. And that share did not fall from August to November.

New benchmarks are moving into coding, agents, and research reproduction — 18.5% in L3 to L5, and 7.5% in L6 to L8. Now look at the shaded box at the bottom: "Unknown answers," Levels 9 to 12. Out of 4,631 benchmarks, there is just one blue dot at L10 — a live macro nowcast benchmark scored after official numbers come out. Hard is not the same as unknown. Humanity's Last Exam is very hard, yet someone still wrote down every answer first.

## 11. Attention

Now let's look at what Radar shows about the benchmark ecosystem. First, attention. Out of 1,024 GitHub repos behind 2,940 new releases, 70% have zero stars. The top 1% — about ten repos — hold 78% of all stars. The top 10% hold 98%. If your team only looks at what's trending, you only see the top 1%. Stars show attention, not quality. The eval you need may be in that 70%.

## 12. Papers

Second, papers. Only 14% of recent benchmark repos have an arXiv paper — 146 with a paper, 878 without. Yet 21 of the 29 repos with 100 or more stars have a paper. The median is 8.5 stars with a paper versus 0 without. That is correlation, not cause — big teams tend to get both. Still, a paper makes a benchmark easier to check.

## 13. Abandoned repos

Third, dead repos. 35% of new benchmark repos never get another commit after day one. Uploading a finished benchmark once is fine, so one-day repos show activity, not quality. What hurts is the 5.3% — 57 of 1,081 repos — that now return GitHub 404. GitHub follows renames, so these were deleted or made private. Before you trust a benchmark, check that its repo is still up.

## 14. Saturation

*[Live demo: open the Saturation page, type `SWE-bench Verified`, and open its score history; the GIF is the backup.]*

Fourth, saturation. On one leaderboard — LLM Stats, 111 scores — the top SWE-bench Verified score jumped from 16.8 in May 2024 to 95.0 in June 2026. 65 of those 111 scores are 70 or higher. The top is crowded. Saturated does not mean solved. It just means the test stopped separating top models. Note: this is one source's scores, not a cross-source metric.

## 15. Broken tasks and graders (June Kim)

Now we're back to Level 6, Testing the tests. How a score was made matters as much as the number. Independent auditors re-run real setups. These are their findings, not Radar's.

First, June Kim. On SWE-bench Pro, June found at least 15% of public tasks — 109 of 728 — were missing details needed to solve them. June posted this on June 21, 17 days before OpenAI's July 8 audit found about 30% broken. They measure different bugs, so don't add or compare the two numbers. On Terminal-Bench 2.1, 40 of 83 passing tasks still passed after deleting workspace files. On DeepSWE v1.0, 4 official solutions failed their own graders, and v1.1 fixed 3. Radar puts these audits right next to the scores. Credit to June Kim.

## 16. Benchmarks’ Last Exam (James Zhu)

Next is the pair to *Benchmarks' First Exam*. First Exam checks what a benchmark claims to test at the start. James Zhu's *Benchmarks' Last Exam* checks the tasks and graders at the end.

James audited 749 tasks across eight frontier benchmarks. He checked each prompt, setup, answer, and grader. On Terminal-Bench 4.0, 50 of 66 tasks failed. On Harvey's legal benchmark and AutomationBench, 71 of 100 failed each. Meanwhile, HLE-Diamond had 5 of 100 fail and AA-Omniscience had 1 of 100. Defect rates vary a lot. Again, these are James's findings, not Radar's. DeepSWE is in both audits, but June checked official solutions in v1.0 while James checked task bugs in v1.1, so don't compare the two numbers. Credit to James Zhu.

## 17. A six-step check

Here is a six-step check your team can use on Monday.

One: search wide, because attention follows a power law. Two: check the Benchmarks' First Exam level, so you know if the answer was already known. Three: check the source and make sure the repo is still alive. Four: check saturation, to see if the test still separates models. Five: check audits before you trust the score. Six: set a retirement date for the eval up front. Radar helps with the first five. The sixth is up to your team.

## 18. Let your agent draft Related Work

One quick tool if you are writing a paper. One command adds Benchmark Radar to your coding agent. Give it your topics, and it searches Radar plus arXiv, Hugging Face Papers, Semantic Scholar, OpenAlex, and Crossref. It drafts a cited Related Work section and the missing BibTeX. Always read every citation before you keep it.

## 19. Get involved

Here are five easy ways to join in. Use the open dataset on Hugging Face. Search for your benchmark — if it's missing, add it on GitHub in two minutes. Sign up on the homepage for daily or weekly emails. Flag any wrong score or missing source. And if your team audits a benchmark, publish it and we'll link it next to the scores.

## 20. My career journey

*(Keep to one minute.)* A short version of my path. I studied space physics at USTC. Then I joined UT Austin on the Ph.D. track working on Noah-MP, a land model inside climate models. For my M.A. report, I built Noah-MP-bench to check if AI code edits stay physically right. That led me to map everyone else's benchmarks with Benchmark Radar. *(If asked about other papers: first author of "What Git Does Not Record" at NeurIPS 2026 AI-Native Academia Workshop; co-author of ResearchClawBench, MatrAIx, and ScienceIDE.)* Next, I'm looking for an AI eval role starting February 2027. The next slide shows why I moved from the Ph.D. track to the M.A. track.

## 21. Questions I asked myself

*(Read the three questions slowly and stop. Do not answer them for the room.)*

What's the thing I love?  
What's the thing people care about?  
What's the most important topic?

## 22. Acknowledgments

Thank you to Prahitha Movva and Cohere Labs for hosting me. Thank you to June Kim and James Zhu for their independent audits — Radar only links their work. And thank you to all sixteen Benchmark Radar co-authors on the title slide.

One quick hi: Martin Ma at Thinking Machines Lab says hi to Brydon Eastman at Cohere!

## 23. Questions

I'll leave this question up for Q&A: which eval does your team trust most, and when did you last check it? I'm also looking for an AI eval role starting February 2027. If your team is hiring, please email me at ktwu@utexas.edu. Thanks everyone — happy to take questions!
