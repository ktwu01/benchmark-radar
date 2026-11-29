# Transcript — Benchmark Radar: Keeping a Living Map of AI Evaluation

Cohere Labs Open Science Community · November 29, 2026 · Koutian Wu  
Slides: [`index.html`](index.html) (`#1`–`#23`)

---

## 1. Benchmark Radar

Hi everyone. First, thank you to Prahitha Movva and Cohere Labs for having me here today. I'm Koutian Wu, a master's student at UT Austin. Everything I'm about to show you for Benchmark Radar is really the work of the sixteen people listed on this slide. Today I want to share what we've learned from keeping a living record of AI benchmarks, and leave you with a simple six-step check your team can use on Monday morning.

## 2. Before you build an eval

Let's start with a moment pretty much every benchmark researcher has lived through. You have an idea for a new eval, and before you write a single line of code, you have to ask: has someone already built this?

Right now, the answers are scattered across arXiv, GitHub, Hugging Face, model cards, technical reports, and leaderboards. Even when you find a benchmark's name, that only opens more questions — what does it actually test, is the repo still alive, who reported the scores, and under what setup? Meanwhile, the pile keeps growing: 2,940 new benchmark releases in just 90 days. Honestly, we hadn't thought much about building a full tracker until Lin Shi pushed us to do it — huge credit to Lin. Benchmark Radar started as a tool for our own research simply because checking new benchmarks by hand every day was way too repetitive.

## 3. Credit assignment: 225 leads, 2 papers

Here is one real search from our co-author Jiayu Wang. Jiayu was planning an eval on credit assignment in agent training using small Qwen baselines, and wanted to know if August 2026 papers had already done it.

He hooked a coding agent up to Benchmark Radar. It searched both the catalog and the discovery feed: 225 matches came back, 47 matched every query word, and 38 were from August. Then came the human part — opening those papers and checking all four conditions by hand. In the end, two papers survived: SRPO and HindSearch. That split is really the whole point of Benchmark Radar: the tool narrows the pile and pulls the evidence, and the researcher makes the call.

## 4. What Benchmark Radar is

In one sentence, Benchmark Radar is a living database and search engine for AI benchmarks. We've collected 52,120 records across 41 public sources crawled daily. Just to be transparent, 52,120 is records collected, not distinct benchmarks, because the same benchmark often shows up on arXiv, GitHub, and a leaderboard. Everything is open: the pipeline is MIT on GitHub, the web UI is AGPL-3.0, and the dataset is on Hugging Face under MIT, while third-party data keeps its own terms.

## 5. Who is viewing or using it

*(Keep this brief.)* The point of this slide isn't the logos — it's that the people who actually build and report on benchmarks are already looking things up here. We're careful with our wording: "viewing or using," across 37 labs, companies, and universities.

## 6. How it works

The pipeline has three simple steps. First, Discover: we watch 41 public sources every day so new benchmarks show up as they drop. Second, Extract: a score never travels alone — it keeps its original source, who reported it, and the date. Third, Track: we keep the history so new results and versions stay visible over time. This screenshot is the front door of the site.

## 7. Benchmarks’ First Exam

Now, once you look at thousands of benchmarks together, one thing jumps out immediately: the catalog isn't flat. Calling something a "benchmark" covers everything from a 30-second multiple-choice quiz to a 40-hour agent task.

So in my paper *Benchmarks' First Exam*, we place AI benchmarks on 13 levels based on the ability a passing score actually requires. Level 1 — quiz questions like MMLU, GSM8K, and HumanEval — is basically solved, with top scores sitting between 87 and 97%. Level 2 tests written to stump PhDs, like Humanity's Last Exam and FrontierMath, launched under 10% and climbed to around 50% in under two years.

Then you hit Level 3, real coding work: the same models that score 84 to 89% on synthetic toy code drop to 25 to 34% on real codebases. At Level 4, long agent tasks, METR estimates top models now finish half of tasks that take an expert around 40 hours — though with a very wide confidence interval. At Level 5, whole jobs, Mercor estimates about 90% of US working hours still have little or no benchmark coverage. Level 6 is Testing the tests — where validity studies and benchmark audits live; a 2026 study showed that tests sharing a score format can correlate more strongly than tests claiming the same skill. And Level 7 is reproducing research whose answer is already known — ResearchClawBench is rediscovery, PaperBench is replication. Creating an answer nobody has yet doesn't start until Level 9. *(Mention: if you open the slides online, you can click the `i` button on any row to see the exact source.)*

## 8. The ladder keeps going

Above Level 7, the ladder keeps going, and this is where the gap really shows. On the right is the closest benchmark we have today, and what still holds it back. At Level 8, self-improvement benchmarks like RE-Bench and MLE-bench are still fixed engineering tasks. At Level 9, open problems have a real foothold only in math, where a formal verifier can check an answer nobody knew before. Level 10 covers hidden facts revealed later, like ForecastBench. Level 11 is chaotic systems — WeatherBench 2 covers weather, but scores 2020 forecasts against past data rather than live future observations. And Level 12, Laplace's demon, is the honest theoretical ceiling that no finite benchmark can test.

I want to credit Hejia Geng and the AItonomy Foundation's AI4S Benchmark Index Tree for the stage labels and that striking 32-out-of-361 count in AI for science, as well as Jakub Pachocki and Brian Keating's Artificial Einstein Test. Quick disclosure too: I'm a co-author of ResearchClawBench on the previous slide. The takeaway here is simple: if your team builds evals, almost all the open space is at the top of this ladder.

## 9. What changes as you climb

Here is the one-slide takeaway of the ladder: one floor doesn't predict the next. Look at Claude Opus 4.5 — 80.9% on SWE-bench Verified, then 45.9% on SWE-bench Pro. To be fair, those are two different harnesses, and Anthropic's own Pro number is 52.0%, which is still nearly 29 points lower. Same story on ARC-AGI: o3 hits 53% on ARC-AGI-1 and drops to 2.9% on ARC-AGI-2. And our co-author Qiming Bao showed something similar in an IJCAI 2024 paper on abstract reasoning — LLMs that look strong on everyday language tasks struggle on multi-step deduction, and Qiming's PARARULE-Plus dataset is part of OpenAI Evals.

Don't get me wrong: progress is very real at every level — GDPval jumped from 47.6% to 70.9% in just three months. Just never use a Level 1 number to settle a Level 4 question.

## 10. Hard is not the same as unknown

Now let's put real numbers on this ladder. In *Benchmarks' First Exam* — which is live at benchmarkfirstexam.com, Zenodo, and alphaXiv — I ran all 33,735 records Benchmark Radar collected from July to November through the 13-level rubric. 4,631 records had enough evidence to receive a level — 4,525 after deduplicating by exact identifier.

Look at the chart on the right. The blue bars are new benchmarks from discovery sources, and the orange striped bars are established catalog benchmarks. We had to break the x-axis between 14% and 50% because Level 1 quiz questions dominate everything else. Three in four new benchmarks — 74.0% of 2,555 — still score a single known answer, and in catalogs it's 90.4%. Even more surprising, that share didn't drop at all from August to November.

Yes, new benchmarks are shifting upward toward coding, agents, and research reproduction — 18.5% in L3 to L5 and 7.5% in L6 to L8. Now look down at the shaded amber box at the bottom, "Unknown answers," Levels 9 through 12. Out of 4,631 levelled benchmarks, there is literally one tiny blue dot at L10 — a live macroeconomic nowcast benchmark whose answers aren't revealed until official numbers come out. That's the headline: hard is not the same as unknown. Humanity's Last Exam is brutally hard, yet someone still wrote down every answer beforehand.

## 11. Attention

Now let's zoom out to what the Benchmark Radar data shows about the benchmark ecosystem itself. First, attention. Out of 1,024 GitHub repos we tracked behind 2,940 recent releases, 70% have zero stars. Meanwhile, the top 1% — roughly ten repos — hold 78% of all stars, and the top 10% hold 98%. So if your team finds benchmarks by watching what's trending, you're really only sampling the top 1%. Remember, stars measure attention, not quality — the eval your product actually needs might be sitting quietly in that 70%.

## 12. Papers

Second, papers. Only 14% of recent benchmark repos come with an arXiv paper — 146 with a paper versus 878 without — yet 21 of the 29 repos that broke 100 stars have a paper. The median is 8.5 stars with a paper versus 0 without. Of course, that's correlation, not cause: well-resourced teams tend to ship both papers and popular repos. Still, for a practitioner, a paper makes the benchmark's setup much easier to verify.

## 13. Abandoned repos

Third, maintenance. More than a third of new benchmark repos — 35% — never get a single commit after day one. Now, uploading a finished benchmark once isn't automatically bad; one-day repos tell you about activity, not quality. What *is* a real problem is the 5.3% — 57 out of 1,081 repos — that now return a GitHub 404. GitHub's repo endpoint follows renames, so these weren't renamed; they were deleted or made private. If an important decision rests on a benchmark, check that the repo actually still exists.

## 14. Saturation

*[Live demo: open the Saturation page, type `SWE-bench Verified`, and open its score history to show where the best score flattens; the GIF is the fallback.]*

Fourth, saturation. Looking at one leaderboard — LLM Stats, 111 reported scores — the top SWE-bench Verified score climbed from 16.8 in May 2024 to 95.0 in June 2026, and 65 of those 111 scores are 70 or higher. That top band is crowded. Just remember: saturated doesn't mean the underlying problem is solved; it often just means this particular test stopped separating the best models. And note that this is one source's reported scores, not a cross-source saturation metric.

## 15. Broken tasks and graders (June Kim)

That brings us back to Level 6 — Testing the tests — because how a score was produced matters just as much as the number itself. Independent auditors actually re-run benchmark setups, and these are the auditors' findings, not Radar's.

First, June Kim. On SWE-bench Pro, June found at least 15% of public tasks — 109 of 728 — didn't have enough detail to solve, and published that on June 21, 17 days before OpenAI's July 8 audit estimated around 30% broken. They measure different defect types, so don't add or compare the two percentages. On Terminal-Bench 2.1, June found 40 of 83 passing tasks still passed the grader even after deleting files in the workspace. And on DeepSWE v1.0, 4 official solutions failed their own graders — v1.1 fixed 3 of them. What Radar does is put the audit right next to the scores it examines. Big credit to June Kim.

## 16. Benchmarks’ Last Exam (James Zhu)

And here is the bookend to *Benchmarks' First Exam*. If First Exam grades what a benchmark claims to test at the start of the line, James Zhu's *Benchmarks' Last Exam* is the audit in action at the end of the line.

James reviewed 749 tasks across eight frontier benchmarks — checking every task statement, environment, reference answer, and grader — and marked each one accepted, doubtful, or failed. On Terminal-Bench 4.0, 50 of 66 tasks failed review. On Harvey's legal agent benchmark and AutomationBench, 71 of 100 failed each. Meanwhile, HLE-Diamond had only 5 of 100 fail and AA-Omniscience had 1 of 100, so defect rates vary wildly from benchmark to benchmark. Again, these are James's findings, not Radar's, and even though DeepSWE shows up in both audits, June checked official solutions in v1.0 while James checked task-level defects in v1.1, so keep those numbers separate. Huge credit to James Zhu.

## 17. A six-step check

So if you want something concrete to bring back to your team on Monday, here's a six-step check that ties everything together.

One: search wide, because attention is a power law. Two: check the Benchmarks' First Exam level, so you know whether the answer was already known beforehand. Three: check the source — paper, repo, reporter — and make sure the repo is still alive. Four: check saturation, to see if the test still separates your models. Five: check independent audits before you trust the number. And six: schedule retirement — write down in advance when you'll drop the eval. Radar helps with the first five; the sixth is a team habit.

## 18. Let your agent draft Related Work

One practical tool if you're writing a paper right now: one command installs Benchmark Radar as a skill for your coding agent. You give it your themes, and it searches the Radar catalog plus arXiv, Hugging Face Papers, Semantic Scholar, OpenAlex, and Crossref to draft a cited Related Work section and the missing BibTeX. Always read every entry before you keep it, of course — it gets you from zero to a grounded first draft fast.

## 19. Get involved

If you'd like to jump in, here are a few easy ways. Grab the open dataset on Hugging Face. Search for the benchmark you built or rely on — if we missed it, submitting it on GitHub takes two minutes. If you'd rather have new benchmarks come to you, sign up on the homepage for the daily or weekly email brief. Flag any wrong score or missing source. And if your team audits a benchmark, publish it and we'll link it right next to the scores.

## 20. My career journey

*(Keep to about one minute.)* A quick word on how I ended up here. I started in space physics at USTC, then came to UT Austin on the Ph.D. track working on Noah-MP, a land surface model inside weather and climate models. For my M.A. report, I built Noah-MP-bench to check whether AI-generated code changes to Noah-MP stay physically consistent. That pulled me into mapping everyone else's benchmarks with Benchmark Radar. *(If asked about other papers: first author of "What Git Does Not Record" at the NeurIPS 2026 AI-Native Academia Workshop; co-author of ResearchClawBench, MatrAIx, and ScienceIDE.)* Next, I'm looking for a role in AI evaluation starting February 2027. And on the next slide is why I made the move from the Ph.D. track to the M.A. track.

## 21. Questions I asked myself

*(Read the three questions out loud slowly, then pause and let them sit — no need to preach or answer them for the room.)*

What's the thing I love?  
What's the thing people care about?  
What's the most important topic?

## 22. Acknowledgments

Before we open up for questions, I want to thank three people and groups directly. Thank you again to Prahitha Movva and Cohere Labs for hosting me in the Open Science Community. Thank you to June Kim and James Zhu for doing the hard, independent audit work we highlighted today — Radar only links their work. And thank you to all sixteen Benchmark Radar co-authors on the title slide.

Also, a quick message to pass along: Martin Ma at Thinking Machines Lab says hi to Brydon Eastman at Cohere!

## 23. Questions

I'll leave this slide up during Q&A: which eval does your team trust most, and when did you last check it? Also, as I mentioned, I'm looking for my next role in AI evaluation starting February 2027 — if your team is hiring or you know someone I should talk to, I'd love to hear from you at ktwu@utexas.edu. Thank you, and happy to take any questions!
