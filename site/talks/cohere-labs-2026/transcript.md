# Transcript — Benchmark Radar: Keeping a Living Map of AI Evaluation

Cohere Labs Open Science Community · November 29, 2026 · Koutian Wu  
Slides: [`index.html`](index.html) (`#1`–`#23`)

---

## 1. Benchmark Radar

*(First 15 seconds)* Thank Prahitha Movva and Cohere Labs for hosting. One sentence on who I am: Koutian Wu, UT Austin. Benchmark Radar is the work of the sixteen people on this slide. Today I'll cover what a living record of AI benchmarks shows, and a six-step check your team can use on Monday.

## 2. Before you build an eval

Start with the moment every benchmark researcher knows. You have an idea for an eval, and the first job is to check whether someone already measured it. The answers sit in six different places, and a benchmark name only opens more questions. Then the scale: 2,940 new releases in 90 days. We hadn't thought much about this until Lin Shi pushed us — credit Lin by name. Benchmark Radar began as a tool for our own research because following benchmarks every day by hand was too repetitive.

## 3. Credit assignment: 225 leads, 2 papers

One real search, from our co-author Jiayu Wang. The question: is this new eval already done? The agent searched the catalog and discovery layer: 225 matches, 47 matched every word, 38 from August. Then the human part: open each paper and check all four conditions. Two survived, SRPO and HindSearch. That split is the point of the whole project: the tool narrows the pile, and the researcher makes the call. Now, what Radar is.

## 4. What Benchmark Radar is

One line: a living database and search engine for AI benchmarks. 52,120 is records collected, not distinct benchmarks — many records point at the same benchmark from different sources. Everything is open: code on GitHub (pipeline MIT, web UI AGPL-3.0) and dataset on Hugging Face (MIT; third-party data keeps its own terms).

## 5. Who is viewing or using it

*(Keep short.)* The point is not the logos; it's that the people who build and report on benchmarks already look things up here. 37 institutions on the strip. Wording is deliberate: viewing or using.

## 6. How it works

Three steps. Discover: 41 public sources every day. Extract: a score never travels without its source, reporter, and date. Track: the history stays. The screenshot is the front door; the demo starts here.

## 7. Benchmarks’ First Exam

The catalog isn't flat. In my paper *Benchmarks' First Exam*, we place AI benchmarks on 13 levels by the ability a passing score actually requires — because the word "benchmark" covers everything from a 30-second quiz item to a 40-hour agent task. Level 1 is saturated: top scores sit at 87 to 97%. Level 2 tests built to stump experts launched under 10% and reached about 50% within 18 to 20 months. On real code, the same models that score 84 to 89% on toy tasks fall to a quarter or a third. METR estimates the best models finish half of tasks that take an expert about 40 hours, with a very wide confidence interval. Mercor estimates about 90% of US working hours have little or no benchmark coverage. At Level 6, Testing the tests — where benchmark audits sit — a 2026 study found that tests sharing a score format can agree more than tests claiming the same skill. The same gap appears in robotics: in a pilot, FAITH-Manip, by our co-author Qiming Bao, finds that the setting that scores best offline is not the one that succeeds best on the robot. Level 7 reproduces research whose answer is already known: ResearchClawBench is rediscovery, PaperBench is replication. Creating something new starts at Level 9. Which level a benchmark sits on decides what its score can claim. *(Mention: click the `i` on any row for its source.)*

## 8. The ladder keeps going

Above Level 7, the capabilities people talk about next keep going. The right column is the closest benchmark today and what limits it. Self-improvement benchmarks are fixed engineering tasks. Open problems have a real foothold only in math, where a verifier can check an answer nobody knew. Forecasting covers future events; WeatherBench 2 covers one chaotic system and scores 2020 forecasts against past data. Credit Hejia Geng and the AItonomy Foundation's AI4S Benchmark Index Tree for the stage labels and the 32 of 361 count. Disclosure: I am a co-author of ResearchClawBench on the previous slide. The point: if your team builds evals, the open space is at the top of this ladder.

## 9. What changes as you climb

The one-slide version of the ladder. As you climb, the unit changes — model alone, then model with tools and budget, then the occupation. The failure mode changes too: saturation, then label errors, then flawed tests and gamed graders, then sampling the wrong work. Note on the SWE-bench pair: two sources with different harnesses; Anthropic's own Pro number is 52.0%, still about 29 points lower. Abstract reasoning shows the same gap: in an IJCAI 2024 study by our co-author Qiming Bao and colleagues, LLMs strong on other language tasks had very limited performance on abstract reasoning; Qiming's multi-step deduction dataset, PARARULE-Plus, is part of OpenAI Evals. Progress is real — GDPval went from 47.6% to 70.9% in three months — but each level's headline number overstates the next.

## 10. Hard is not the same as unknown

Now let's count the whole corpus on this ladder. *Benchmarks' First Exam* — live at benchmarkfirstexam.com, Zenodo, and alphaXiv — places all 33,735 records Benchmark Radar collected from July to November on the 13-level scale; 4,631 records received a level (4,525 after exact-identifier deduplication). Three in four new benchmarks — 74.0% of 2,555 — still score a single known answer (90.4% in catalogs), and that share did not fall from August to November. Only 1 of the 4,631 reaches Level 9 or above, where nobody knew the answer when the question was asked. Hard is not the same as unknown: Humanity's Last Exam is hard, yet someone wrote down every answer. That sets the frame at the start of the line; next we'll look at what the Radar data shows about attention, repos, saturation, and independent audits at Level 6.

## 11. Attention

Now what the data shows about the benchmark firehose. Of the 1,024 repos we have facts for, 70% have zero stars. The top 1% — about ten repos — hold 78% of all stars. If your team discovers benchmarks through what is trending, you are sampling the top 1%. Careful: stars measure attention, not quality.

## 12. Papers

Paper repos are one in seven of the recent cohort (146 with a paper, 878 without), yet 21 of the 29 repos that reached 100 stars have a paper. Clarify releases versus repos: 2,940 releases come from 1,081 repos. Median 8.5 versus 0 stars. Say the caveat out loud: correlation, not cause. Practical reading: a paper makes the setup easier to check.

## 13. Abandoned repos

One in three new benchmark repos never gets a second day of commits. And 57 of 1,081 repos are gone — a 404 on GitHub's repository endpoint, which follows renames, so these aren't renames; they were deleted or made private. If a decision rests on a benchmark, check that its repo still exists.

## 14. Saturation

*[Live demo: open the Saturation page, type `SWE-bench Verified`, and open its score history to show where the best score flattens; the recording is the fallback.]*

One leaderboard, LLM Stats, 111 reported scores. The best score climbed from 16.8 in May 2024 to 95.0 in June 2026, as dated by LLM Stats. 65 of the 111 are 70 or higher, so the top is crowded. Saturated does not mean solved; it can mean the test stopped measuring the hard part. Note: these are reported scores from one source, not a cross-source saturation metric.

## 15. Broken tasks and graders (June Kim)

How a score was produced matters as much as the number. Independent audits sit at Level 6, Testing the tests — re-running the setup to check whether the tasks and graders actually work. These are the auditor's findings, not Radar's. SWE-bench Pro: at least 15% of public tasks underspecified — June published this on June 21, 2026, 17 days before OpenAI's July 8 audit estimated about 30% broken. The two measure different defect types, so don't add or compare the percentages. Terminal-Bench 2.1: deleting workspace files goes unnoticed on 40 of 83 tasks. DeepSWE: 4 official solutions failed their own graders in v1.0, and v1.1 fixed 3. Radar shows the audit next to the scores it examines. Credit June Kim.

## 16. Benchmarks’ Last Exam (James Zhu)

A second independent auditor, and the bookend to Benchmarks' First Exam: if First Exam grades what a benchmark claims to test at the start of the line, James Zhu's Benchmarks' Last Exam is the audit in action at the end of the line — reviewing 749 tasks across eight frontier benchmarks (each task's statement, environment, reference answer, and grader) and marking each accepted, doubtful, or failed/refused (confirmed material defect). Terminal-Bench 4.0: 50 of 66 failed. Harvey's legal agent benchmark and AutomationBench: 71 of 100 each. Meanwhile HLE-Diamond had 5 of 100 and AA-Omniscience 1 of 100, so defect rates vary widely across benchmarks. These are the reviews' findings, not Radar's. DeepSWE appears in both audits, but June's count covers official solutions in v1.0 and James's covers task-level defects in v1.1, so don't compare the numbers. Credit James Zhu.

## 17. A six-step check

Each step ties back to what we just saw. Search wide, because attention is a power law. Check the Benchmarks' First Exam level, because below Level 9 the answer was already known. Check the source, because many repos go quiet or disappear. Check saturation. Check audits. Then schedule retirement — the step teams skip. Radar helps with the first five; the sixth is a team decision.

## 18. Let your agent draft Related Work

One ask for anyone writing a paper. One command connects Benchmark Radar to your coding agent to write a cited Related Work draft and the missing BibTeX. It searches the Radar catalog plus arXiv, Hugging Face Papers, Semantic Scholar, OpenAlex, and Crossref. Always read every entry before you keep it.

## 19. Get involved

Concrete asks. Use the open dataset. Search for the benchmark you built or rely on — if Radar missed it, submitting it on GitHub takes two minutes. If you want new benchmarks without checking the site, sign up on the homepage for daily or weekly emails. Flag wrong scores or missing sources. And if your team audits a benchmark, publish it and Radar will link it next to the scores.

## 20. My career journey

*(Keep to one minute.)* The short version: physics training, a benchmark for AI changes to a physics model (Noah-MP), then a map of everyone else's benchmarks. *(If asked about papers: first author of "What Git Does Not Record" at NeurIPS 2026 AI-Native Academia Workshop; co-author of ResearchClawBench, MatrAIx, and ScienceIDE.)* The move from the Ph.D. track to the M.A. track is the next slide.

## 21. Questions I asked myself

*(Read the three questions out loud, and stop there. Do not answer them for the audience; the point is the questions, not a verdict on either track.)*

## 22. Acknowledgments

Read all three names. Thank Prahitha Movva and Cohere Labs again for hosting. June Kim's audits and James Zhu's Benchmarks' Last Exam reviews are the independent audit work in this talk; Radar only links them. The sixteen authors are on the title slide.

*(Say out loud:)* Martin Ma at Thinking Machines Lab says hi to Brydon Eastman at Cohere.

## 23. Questions

*(Say the job callout out loud, then leave this slide up for the whole Q&A.)*
