# Transcript — Benchmark Radar: Keeping a Living Map of AI Evaluation

Cohere Labs Open Science Community · November 29, 2026 · Koutian Wu  
Slides: [`index.html`](index.html) (`#1`–`#23`)

---

## 1. Benchmark Radar

Hi everyone. Thanks to Prahitha Movva and Cohere Labs for having me. I'm Koutian Wu at UT Austin. Benchmark Radar is built by the sixteen people on this slide. Today I'll show what a living map of AI benchmarks reveals, and leave you with six simple checks to run before you trust a benchmark.

## 2. Before you build an eval

Every benchmark builder knows this feeling. You have an idea for a new eval. Before you write code, you have to check if someone already built it.

The answers are scattered across arXiv, GitHub, Hugging Face, model cards, reports, and leaderboards. Even when you find a name, you still don't know what it tests, whether the code still works, or how scores were run. And nearly three thousand new releases dropped in just three months. We didn't think of building a tracker until Lin Shi pushed us to do it — big credit to Lin. Benchmark Radar started as a tool for ourselves because checking new benchmarks by hand every day was just too repetitive.

## 3. Credit assignment: 225 leads, 2 papers

Here is a real search from our co-author Jiayu Wang. He wanted to build an eval on credit assignment in agent training using small Qwen models, and needed to know if anyone had just done it in August.

He hooked a coding agent up to Benchmark Radar. It pulled over two hundred leads, then filtered them down to a few dozen from August. Then Jiayu opened those papers and checked all four conditions by hand. Only two survived: SRPO and HindSearch. That split is the whole point of Radar. The tool narrows the pile, and the researcher makes the call.

## 4. What Benchmark Radar is

In one line, Benchmark Radar is a live database and search engine for AI benchmarks. We crawl dozens of public sources every day and keep every record tied to its original source and score history. Everything is open: MIT and AGPL-3.0 on GitHub, and MIT for the dataset on Hugging Face, while third-party data keeps its own terms.

*(If asked: 52,120 is records collected, not unique benchmarks, because one benchmark can appear on arXiv, GitHub, and a leaderboard.)*

## 5. Who is viewing or using it

*(Keep short.)* This slide isn't about flexing logos. It just shows that people who actually build and report on benchmarks are already looking things up here. Notice our careful wording: viewing or using.

## 6. How it works

It works in three steps. Discover: watch public sources every day so new releases show up fast. Extract: never separate a score from its source, reporter, and date. Track: keep the full history so new runs and versions stay visible. This screenshot is the front door.

## 7. Benchmarks’ First Exam

Once you look at thousands of benchmarks side by side, one thing jumps out. The word "benchmark" covers both a 30-second quiz and a 40-hour agent job.

So in my paper *Benchmarks' First Exam*, we sort benchmarks into 13 levels based on what it takes to pass.

At the bottom — Levels 0 to 2 — someone already holds the answer: simple lookup, quiz questions, and brutal PhD exams like Humanity's Last Exam. Models are climbing through these fast.

In the middle — Levels 3 to 5 — the model has to do real work inside an environment: real codebases, long agent tasks, whole paid jobs. Here scores drop sharply, and most real human work isn't even tested yet.

At Levels 6 and 7, we test the tests themselves — where audits sit — and reproduce published papers like ResearchClawBench and PaperBench. That's hard work, yet someone still holds the answer before the run starts. Truly unknown answers don't begin until Level 9.

*(Mention: if you open the slides online, click the `i` icon on any row for the exact source.)*

## 8. The ladder keeps going

Above Level 7, the ladder keeps going, and the right column shows how thin our coverage is today. Self-improvement tests are still fixed engineering tasks. Open problems only have a real foothold in math, where a verifier can check a brand-new proof. Forecasting covers future events, weather tests mostly score past data, and Level 12 — Laplace's demon — is the honest ceiling no test can reach.

Big credit to Hejia Geng and the AItonomy Foundation's AI4S Benchmark Index Tree for the stage names and that science count at the bottom, plus Jakub Pachocki and Brian Keating's Artificial Einstein Test. Quick disclosure: I'm a co-author of ResearchClawBench on the last slide. If your team builds evals, almost all the open space is at the top of this ladder.

## 9. What changes as you climb

Here is the one-slide lesson of the ladder: one floor does not predict the next. A model that looks near the ceiling on SWE-bench Verified or ARC-AGI-1 drops sharply on SWE-bench Pro or ARC-AGI-2. Our co-author Qiming Bao found a similar gap in an IJCAI 2024 paper on abstract reasoning — his dataset, PARARULE-Plus, is in OpenAI Evals.

Progress is real at every level — GDPval jumped fast in just three months. Just never use a lower-level score to settle a higher-level question.

*(If asked: SWE-bench Verified and Pro come from two sources with different harnesses; Anthropic's own Pro number is 52.0%, still nearly 29 points lower.)*

## 10. Hard is not the same as unknown

Now let's see where real benchmarks actually sit on this ladder. In *Benchmarks' First Exam* — live at benchmarkfirstexam.com, Zenodo, and alphaXiv — I ran our whole database from July to November through these 13 levels.

Look at the chart on the right. Blue is new benchmarks; orange striped is established catalog benchmarks. We had to break the horizontal axis because Level 1 quiz questions dwarf everything else. Three in four new benchmarks are still up here at the top, scoring one known answer — and that share didn't drop at all over four months.

Yes, new benchmarks are pushing into coding, agents, and research reproduction. Now look down at the yellow box at the bottom — "Unknown answers," Levels 9 to 12. Out of thousands of benchmarks, there is one lonely blue dot: a live macro forecast benchmark scored after official numbers come out. That's the headline: hard is not the same as unknown. Humanity's Last Exam is brutal, yet someone still wrote down every answer first.

*(If asked: 33,735 records total; 4,631 received a level, or 4,525 after exact-ID deduplication; 74.0% of 2,555 new benchmarks and 90.4% of catalog benchmarks sit at L0–L2.)*

## 11. Attention

Now let's look at what the Radar data shows about the benchmark ecosystem. First, attention. Most new benchmark repos have zero GitHub stars. Meanwhile, a tiny top 1% — roughly ten repos — capture almost all the stars. If your team finds evals by watching what's trending, you're only seeing that top sliver. Stars measure attention, not quality. The eval you actually need may be sitting quietly in that zero-star majority.

## 12. Papers

Second, papers. Most new benchmark repos ship without an arXiv paper, yet most of the ones that break a hundred stars have a paper. Now, that's correlation, not cause — well-resourced teams tend to get both. Still, for your team, a paper makes a benchmark much easier to check before you trust it.

*(If asked: 146 repos with a paper vs. 878 without; median 8.5 stars vs. 0; 21 of 29 repos with 100+ stars have a paper.)*

## 13. Abandoned repos

Third, maintenance. More than a third of new benchmark repos never get another commit after day one. Uploading a finished benchmark once isn't automatically bad — it shows activity, not quality. What really hurts is the slice of repos that now return a GitHub 404. GitHub follows renames, so these weren't moved — they were deleted or made private. Before a decision rests on a benchmark, make sure its repo still exists.

## 14. Saturation

*[Live demo: open the Saturation page, type `SWE-bench Verified`, and open its score history; the GIF is the backup.]*

Fourth, saturation. Look at SWE-bench Verified on LLM Stats: the best score climbed rapidly toward the ceiling, and most reported runs now crowd at the top. Saturated does not mean solved. It often just means the test stopped separating the best models.

*(If asked: one leaderboard, LLM Stats, 111 reported scores; not a cross-source saturation metric.)*

## 15. Broken tasks and graders (June Kim)

That brings us back to Level 6 — Testing the tests — because how a score was produced matters as much as the number. Independent auditors actually re-run benchmark setups, and these are their findings, not Radar's.

First, June Kim. On SWE-bench Pro, June found a large chunk of public tasks didn't even have enough detail to solve — weeks before OpenAI's own audit flagged broken tasks. On Terminal-Bench 2.1, nearly half of passing tasks still passed the grader even if you deleted workspace files. And on DeepSWE, several official solutions failed their own graders before v1.1 fixed most of them. Radar puts these audits right next to the scores. Big credit to June Kim.

*(If asked: June's 15% and OpenAI's ~30% on SWE-bench Pro measure different defect types, so don't add or compare them.)*

## 16. Benchmarks’ Last Exam (James Zhu)

And here is the bookend to *Benchmarks' First Exam*. First Exam grades what a benchmark claims to test at the start of the line. James Zhu's *Benchmarks' Last Exam* is the audit in action at the end of the line.

James went task by task across eight frontier benchmarks — checking every prompt, setup, reference answer, and grader. Some benchmarks had around three-quarters of their tasks fail review, like Terminal-Bench 4.0, Harvey's legal benchmark, and AutomationBench. Others, like HLE-Diamond and AA-Omniscience, had very few failures. Defect rates vary wildly, which is why you can't guess from the benchmark's name. Again, these are James's findings, not Radar's. Huge credit to James Zhu.

*(If asked: DeepSWE appears in both audits, but June checked official solutions in v1.0 while James checked task-level bugs in v1.1, so keep those counts separate.)*

## 17. Six checks before you trust a benchmark

So here are six checks to run before your team trusts a benchmark, starting Monday.

One: search wide, because attention is a power law. Two: check its Benchmarks' First Exam level, so you know if the answer was already known. Three: check the source and make sure the repo is still alive. Four: check saturation, to see if it still separates models. Five: check independent audits before you trust the score. Six: set a retirement date up front. Radar helps with the first five; the sixth is a team habit.

## 18. Let your agent draft Related Work

One practical tool if you're writing a paper right now. One command connects Benchmark Radar to your coding agent. Give it your themes, and it searches Radar plus arXiv, Hugging Face Papers, Semantic Scholar, OpenAlex, and Crossref to draft a cited Related Work section and the missing BibTeX. Always read every citation before you keep it.

## 19. Get involved

Here are five easy ways to join in. Grab the open dataset on Hugging Face. Search for your benchmark — if we missed it, add it on GitHub in two minutes. Sign up on the homepage for daily or weekly email briefs. Flag any wrong score or missing source. And if your team audits a benchmark, publish it and we'll link it next to the scores.

## 20. My career journey

*(Keep to one minute.)* A quick word on how I got here. I started in space physics at USTC, then joined UT Austin on the Ph.D. track working on Noah-MP, a land model inside climate models. For my M.A. report, I built Noah-MP-bench to check if AI code edits stay physically consistent. Tencent Hunyuan then offered me an AI for Science data and evaluation internship. That work led me to map everyone else's benchmarks with Benchmark Radar. Next, I'm looking for an AI eval role starting February 2027. The next slide shows why I switched from the Ph.D. track to the M.A. track.

*(If asked about other papers: first author of "What Git Does Not Record" at NeurIPS 2026 AI-Native Academia Workshop; co-author of ResearchClawBench, MatrAIx, and ScienceIDE.)*

## 21. Questions I asked myself

*(Read the three questions slowly and pause. Do not answer them for the room.)*

What's the thing I love?  
What's the thing people care about?  
What's the most important topic?

## 22. Acknowledgments

Thank you again to Prahitha Movva and Cohere Labs for hosting me. Thank you to June Kim and James Zhu for their independent audits — Radar only links their work. And thank you to all sixteen Benchmark Radar co-authors on the title slide.

One quick hi to pass along: Martin Ma at Thinking Machines Lab says hi to Brydon Eastman at Cohere!

## 23. Questions

I'll leave this question up for Q&A: which eval does your team trust most, and when did you last check it? I'm also looking for my next role in AI evaluation starting February 2027 — if your team is hiring or can refer me, please email me at ktwu@utexas.edu. Thanks everyone — happy to take questions!
