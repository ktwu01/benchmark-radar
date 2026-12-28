# The Big Bench Theory: what benchmarks mean for science when models outrun weights

*Draft for review (December 2026). Built on Zhiyang Liu and Rui Zheng, "The Big Sleep Theory: When to Sleep in the Era of AI?" (arXiv:2612.38354v1).*

In late 2026, two half-serious slogans circulated between Chinese AI research circles and Silicon Valley. The first was the Big Sleep Theory: models improve so quickly that the smartest move is to rest and let next quarter's release do the work. The second was the Big Bench Theory: foundation models swallow every specialized architecture and training trick, so all a PhD student can still build is a benchmark.

The second slogan caught on mostly as dark humor, and then as a story about Silicon Valley data vendors selling private training pipelines behind public leaderboards. Both framings miss what benchmarks actually do for science.

Zhiyang Liu and Rui Zheng turned the first slogan into a formal model and tested it on public data in *The Big Sleep Theory: When to Sleep in the Era of AI?* (arXiv:2612.38354v1). Their findings point straight to a scientific version of the Big Bench Theory, one that explains why benchmarks have become the main durable asset in AI research, when they appreciate instead of rotting, and why the rush to build them is flooding the field with noise.

## 1. What survived 2026: the sleeper's blind spot

Liu and Zheng measure how fast AI gets cheaper and more capable across three public yardsticks. Across 34 price histories (119 price drops from Epoch AI, Aider, and SWE-bench Verified), the price of a fixed capability halves every 2.5 months. Because models ship in discrete releases instead of smoothly every day, a price drop arrives every 3.8 months on average and leaves 47% of the old price, cutting 53%. Waiting one month therefore saves about 14% of a fixed job on average ($g_J = 0.14$ per month). On METR's Time Horizon 1.1 benchmark, the length of task models complete half the time has doubled every 3.4 months since 2024 (3.6 months in METR's November 2026 update). On SWE-bench Verified, the share of GitHub issues left unsolved by `mini-SWE-agent`, a 100-line generic agent, halves every 7.5 months.

At that pace, specialized work expires quickly. Across 91 specialized systems submitted to SWE-bench Verified since November 2024, the median scaffold was matched by `mini-SWE-agent` running a newer model in 2.8 months, and one in six was matched on the day it was submitted. The median fine-tuned model was matched by an open-weight model inside the generic agent in 1.8 months; if closed models count too, 13 of 15 fine-tuned systems were matched on release day.

The paper's six 2026 case studies show the same turnover across fields:

- In 2024, Kevin Buzzard and colleagues at Imperial College London began a five-year, publicly funded project to formalize a modern proof of Fermat's Last Theorem in Lean. In September 2026, an internal Claude model completed a computer-checked proof in 11 days. Two months later, Claude Fable 5.2 did it in 30 hours.
- On 68 open Erdős problems written in Lean (all still open in August 2026), frontier models solved 0% before September, 3% with GPT-6 Astra in September (which also disproved Erdős's 1931 "first serious problem" outside the test budget), 31% with GPT-6.3 Astra in December, and 37% with GPT-Ada.
- A black-hole calculation for small universes, set up in 2003 and left unfinished as too laborious, was completed largely autonomously by Claude Fable 5.2 in November 2026.
- In tactile robotics, $N_0$-TWAM was pretrained on 128 H800 GPUs and posted in late July 2026, scoring 84.6% across five simulated tasks on UniVTAC. Less than six weeks later, GPT-6 Astra with frozen weights reached 93.8% on the same five tasks.
- On 266 real household instructions on Franka robot arms (PhAIL), trained robot policies reached 51.7% ($\pi_{0.5}$) and 68% (best trained policy). A December 2026 report showed frozen GPT-6.2 Astra completing 81.1%.
- In medicine, three general models beat specialized clinical AI tools built on curated literature (OpenEvidence and UpToDate Expert AI) on 500 exam questions and in a blinded review of 100 real physician queries.

From these cases, Liu and Zheng draw the central distinction of their paper: lock-in ($\theta$). Work stored in trained weights or bound to fixed hardware is tied work ($\theta = 1$). Once started, it gains nothing from the next model release. Under their Big Sleep Theorem (Theorems 1 and 2), a team working alone should sleep on tied work if it would take longer than about 7.2 months with today's tools when only the finish date matters ($\kappa = 0$), or 3.6 months when a month of work costs as much as a month of delay ($\kappa = 1$), and wake up once a release shrinks the job below that threshold. Backtested on the 34 price histories, waking by job size captures 71% to 82% of the best possible saving for tied work, against 27% to 47% for picking a start date in advance.

Portable work ($\theta = 0$) behaves oppositely. Because it moves cleanly to every later model and keeps absorbing capability jumps even while under way, waiting saves less than a month of work per month waited. When effort is free ($\kappa = 0$), portable work should start immediately; when effort is as costly as delay ($\kappa = 1$), its wake-up threshold is still larger (5.7 months) than tied work's. When doing the work also teaches the team or compounds reusable infrastructure, lock-in turns negative ($\theta < 0$), and waiting stops making sense altogether.

Now look at the rightmost column of Liu and Zheng's Table 1, titled "What carried over":

- From the Fermat's Last Theorem project: pieces of the formalization, 60 target statements, 47 proved lemmas, and the Mathlib library.
- From the Erdős collection: the problem list and its Lean statements, which became the test for every new model.
- From the 2003 physics paper: the mathematical formulation of the problem.
- From tactile robotics: 40 expert demonstrations per task, summarized as text, which guided frozen GPT-6 Astra to 93.8%.
- From real-arm robotics: the physical arms, cameras, motion controller, and the 266-task test harness.

Every single item that survived the turnover of 2026 is a component of a benchmark.

Liu and Zheng close Section 6.3 with an honest boundary on their own model: "Someone has to stay awake. We take the progress of AI as given. That is fair for one team, but the progress that sleepers wait for is made by people who are awake: they train the models, write the tests and collect the data. If everyone slept, there would be nothing to wait for. Our rule is advice for a team, not for a field."

The Big Bench Theory picks up where The Big Sleep Theory stops. If sleeping is rational for tied work, what is the lasting output of the researchers who stay awake? It is the portable layer that every future model inherits, and its clearest, most complete form is the benchmark.

## 2. Anatomy of the portable layer: problem statement, verifier, and data

People often talk about a benchmark as if it were a static spreadsheet of questions and an online leaderboard. That picture explains why benchmarks get dismissed as bookkeeping. A real scientific benchmark is a three-part engineering contract, and each part maps onto what carried over in Liu and Zheng's cases.

First is the problem statement. Defining a question cleanly enough that an agent can work on it without hand-holding is scientific work in its own right. The 2003 black-hole setup sat on paper for 23 years until a model was strong enough to carry out the algebra. Erdős's conjectures sat in notebooks and papers for decades until researchers translated 68 still-open problems into Lean statements. Until a messy research question is expressed as a precise problem statement, stronger models have nowhere to apply their extra capacity.

Second is the verifier. A verifier takes any candidate solution and grades it without knowing or caring which model produced it. Lean checks a proof whether it came from Kevin Buzzard, an internal Claude run, or GPT-Ada. A Dockerized test suite grades a patch whether it came from a fine-tuned 7B model or a frontier agent. A real Franka robot arm either completes the household instruction or drops the object. Because the verifier is independent of the solver's weights, it sits at $\theta = 0$: every jump $J$ in model capability flows straight through it without rewriting the grader.

Third is the data and task environment. Realistic codebases, curated fixtures, physical hardware setups, and expert demonstrations anchor the problem in reality instead of toy syntax. When frozen GPT-6 Astra jumped to 93.8% on UniVTAC, it did not train on $N_0$-TWAM's weights; it read 40 expert demonstrations per task summarized as text. The weights vanished as an advantage in six weeks. The demonstrations carried over.

Put those three pieces together and you have the exact inverse of a trained checkpoint. A checkpoint freezes today's capability into parameters ($\theta = 1$) and loses value at roughly 14% a month as inference costs fall. A benchmark freezes a specification of what capability ought to achieve ($\theta \le 0$). When a researcher builds problem statements, verifiers, and clean environments, their labor compounds across model generations, and the craft they gain while building them gives them negative lock-in ($\theta < 0$).

## 3. Why benchmarks appreciate as models improve (and when they stop)

Most research artifacts depreciate when general tools improve. A faster general model turns yesterday's domain-tuned model into dead weight, and yesterday's hand-engineered workflow into scaffolding that generic agents match in three months. Benchmarks reverse that direction during their active life.

Consider what happens to a hard benchmark when models get stronger. Before September 2026, the 68 open Erdős problems in Lean sat at 0%. On paper, the test looked unproductive because no model could budge it. Once GPT-6 Astra hit 3% in September, and GPT-6.3 Astra and GPT-Ada climbed to 31% and 37% by December, that same portable artifact became worth far more than on the day it was created. Frontier labs ran their best models on it, compared reasoning strategies on it, and used it to settle open mathematical questions that humans had not resolved for decades. Every jump $J$ in model capability increased the benchmark's scientific yield.

That appreciation is real, and it also has a sharp ceiling. A careless version of the Big Bench Theory claims that any benchmark appreciates forever. The data says otherwise.

A benchmark moves through three regimes:

1. Cold start. Models score near zero. The benchmark looks premature, and only patient teams invest in it.
2. Active appreciation. Models enter the sensitive middle of the curve. Scores separate genuinely stronger systems from weaker ones, guide post-training, and sometimes produce new scientific results directly. As models improve, more teams run the benchmark, cite it, and extract signal from it.
3. Saturation or verifier failure. Models reach the top of the scale, or the grader breaks. FrontierMath Tier 4, built from research-level problems, already reached 100% for the newest models in late 2026. Classic quizzes like MMLU, GSM8K, and HumanEval sit near 87% to 97%. On SWE-bench Verified, OpenAI audited 138 hard tasks in February 2026 and found flaws in 59% of them, while frontier models had already encountered many repository issues during training.

Once a benchmark enters the third regime, portability no longer saves it. A saturated or corrupted benchmark stops appreciating and starts distorting the field: labs spend compute chasing broken grading rules or memorized items instead of genuine capability.

The theoretical lesson is precise. Portability ($\theta \le 0$) is a necessary condition for an appreciating research asset, not a sufficient one. What appreciates across model generations is a benchmark that still has headroom and an intact verifier, or a benchmark architecture (the verifier, environment, and problem-generation pipeline) that can generate fresh tasks as old ones saturate.

## 4. Benchmarks decide what counts as progress

Return to Liu and Zheng's caveat: AI progress $A(t)$ looks like weather to one team deciding whether to sleep, but for the research community as a whole, $A(t)$ is chosen. What steers the vector of that progress?

Benchmarks perform three governance functions for science.

First, they set the optimization target. In reinforcement-learning post-training and agentic search, a low-noise verifier is indistinguishable from a reward function. Where the field built clean verifiers, general models accelerated rapidly: formal proofs in Lean, contest and research mathematics, single-repository software engineering, and structured medical exams. Where verifiable benchmarks are thin or physically expensive, progress lags visibly. Even in Liu and Zheng's late-2026 robotics cases, GPT-6 Astra succeeded on only 19% of dexterous-hand attempts (compared with 37% to 61% for trained policies), and on multi-step robot tasks no autonomous system exceeded 37%. Capabilities grow fastest along the axes science knows how to grade.

Second, benchmarks are the only cross-generational memory of the field. Notice how Liu and Zheng know that general models caught up to specialists in Table 10 of their paper. We can compare Codex-12B (28.8% in 2021) with GPT-4 (67.0% in 2023) only because HumanEval existed. We can compare BloombergGPT (43.4%) with GPT-4 (76.5%) because ConvFinQA existed, Med-PaLM 2 (86.5%) with GPT-4 plus Medprompt (90.2%) because MedQA existed, OpenEvidence (89.6%) with Gemini 3.1 Pro (97.4%) because MedQA-500 existed, AlphaProof plus AG2 (66.7%) with Gemini Deep Think (83.3%) because the IMO grading scheme existed, and $\pi_{0.5}$ (51.7%) with GPT-6.2 Astra (81.1%) because PhAIL existed. Models come and go in months. Benchmarks are the coordinate system that lets science tell whether progress happened at all.

Third, looking at the benchmark corpus as a whole exposes where science is steering blind.

Our own empirical tracking makes that blind spot measurable. Benchmark Radar (Wu et al., arXiv:2609.11115) pulls daily evidence from 42 public sources (18 direct connectors and 24 first-party research feeds) alongside its multi-source benchmark catalog; by December 25, 2026, it had collected 78,153 observation records across 149 daily snapshots (over 74,000 collected records). The community is producing evaluation artifacts at industrial scale.

Yet when Benchmarks' First Exam (Wu and Shang, arXiv:2612.02337) graded 4,631 levelled benchmark records (4,525 exact-identifier deduplicated benchmarks, screened from 33,735 total records in Benchmark Radar v0.16.0) onto a 13-level structural scale from L0 (retrieval) to L12 (problem formulation), the distribution was lopsided:

- 81.1% of deduplicated levelled benchmarks (3,672 of 4,525) sit in Band 1 (L0 to L2): exams that score a single answer the evaluator already holds.
- 13.8% (623) sit in Band 2 (L3 to L5): real work inside an environment, such as coding repositories, multi-hour agent tasks, or whole jobs.
- 5.1% (229) sit in Band 3 (L6 to L8): evaluating evaluations, reproducing published papers, or optimizing known baselines.
- Only 1 of 4,525 deduplicated levelled benchmarks (0.02%, LiveMacroEval at L10) sits in Band 4 (L9 to L12), asking a question whose answer nobody already held when the run began.

Checking what frontier labs actually report in model cards narrows the gap only slightly. Across 121 model cards from 18 organizations in Benchmark Radar v0.18.0 (169 levelled benchmarks, 1,613 mentions), Band 2 rises to 36.1% of benchmarks and 43.1% of mentions. Even there, Band 1 known-answer exams remain 59.8% of benchmarks and 55.2% of mentions, while Band 4 unknown-answer benchmarks stand at 2 benchmarks (ForecastBench and Prophet Arena, both L10), accounting for 4 mentions, or 0.2%.

Known-answer exams are not automatically easy. Humanity's Last Exam and FrontierMath sit at L2 because they check against a fixed answer key, even when top models struggle on them. Still, the structural imbalance matters: frontier labs market AI for scientific discovery, while over half of model-card evaluation mentions and four-fifths of the wider benchmark census test whether a model can recover an answer a human already knows. If benchmarks decide what counts as progress, building another L0 to L2 quiz steers AI toward exam-taking. Building L9 and above verifiable open-problem benchmarks steers AI toward discovery.

## 5. Race dynamics on portable work: why the benchmark boom is full of noise

If benchmarks are portable and worth building, why are so many newly published benchmarks shallow, broken, or unusable? Liu and Zheng's game theory (Section 6.2, Theorem 3, and Figure 8) gives an unexpectedly sharp answer.

In their race model, two identical labs compete for a prize $P$ for finishing first. Under discrete model releases, racing barely changes tied work. On a 12-month tied project with costly effort ($\kappa = 1$), starting today beats a sleeper who waits for the job to shrink to 3.6 months in only 29% of simulated futures, because both teams are likely to be overtaken by the next model jump. Even when being first is worth a full year of delay, racing shifts the average start on tied work only from about month 8 to month 7.3, and the extra rushing consumes about 1% of the prize.

Portable work breaks that restraint. On portable work, every team absorbs later releases equally, so the team that starts first finishes first. In Liu and Zheng's simulation of a 12-month portable job with $\kappa = 1$, a team working alone sleeps until month 6.3 on average. Under competition, racing labs move to month 4.9 when the prize is worth two months, and start immediately when the prize is worth 4.5 months. At that point, the rush burns 94% of the prize. The race becomes an all-pay auction (Lemma 2) where rivals spend nearly the entire value of winning just to avoid finishing second.

Benchmark creation has that exact payoff structure. It is portable work ($\theta \le 0$) with a winner-take-most standard-setting prize $P$: the first credible benchmark for a new agent capability or scientific niche captures the citations, leaderboard mindshare, and often commercial data contracts.

The predictable equilibrium is what daily tracking on Benchmark Radar shows:

1. Premature flag-planting. Teams announce benchmark repositories containing only a README, a license, or teaser figures before shipping executable code or data. Benchmark Radar has to explicitly detect and demote placeholder repositories below shipped releases so empty announcements with viral promotion do not outrank working evaluations.
2. Under-disclosed evaluation protocols. Rushing to publish first cuts corners on documentation. In Benchmarks' First Exam, only 25% of newly discovered benchmarks (2,555 of 10,271) even stated clearly enough in their abstracts what is scored, what the agent sees, what the evaluator knew beforehand, and who checks the answer to be assigned a level. Three-quarters shipped without basic structural disclosure.
3. Crowding into low-cost quizzes. When speed beats depth, the rational shortcut is assembling another L0 to L2 question set instead of building a containerized environment, a physical testbed, or a formal verifier.

Liu and Zheng's Appendix A.3 adds two more theorems that complete the diagnosis of the benchmark ecosystem.

Theorem 5 (Sharing softens the race) shows that when a losing lab recovers a share $\sigma$ of the winner's work through open papers, open tools, or shared infrastructure, both sides rush less and keep more of the surplus. If $\sigma = 1$, expected waste drops from $P/2$ to $P/e$ (37% of the prize) with secret starts, and with observable starts each side keeps half the prize. In benchmark research, shared open harnesses like `mini-SWE-agent` and Harbor, shared formal libraries like Mathlib, and shared registries like Benchmark Radar raise $\sigma$. They lower the wasted effort of building closed evaluation plumbing from scratch just to win a race.

Theorem 6 (Copying delays everyone) reveals the mirror-image pathology. When there is no prize for being first ($P = 0$) and a follower can freely reuse a share $\lambda$ of the leader's work, the race flips into a war of attrition where every lab waits for someone else to go first. On Liu and Zheng's 12-month example (solo start at month 8.7), allowing a follower to copy 20% to 80% of the work pushes the first start out to months 11.3 to 13.6 on average, even though both teams together would be better off starting in months 7.9 to 5.0.

That theorem explains the chronic neglect of benchmark maintenance. Auditing a public leaderboard for flawed tasks, submitting pull requests to fix broken test cases, checking for training-set contamination, or keeping a live benchmark updated pays almost zero first-mover prize ($P \approx 0$), and every other lab free-rides on the cleanup ($\lambda$ close to 1). Everyone benefits if someone fixes SWE-bench Verified or audits a popular exam; nobody wants to pay the cost first. So races produce too many rushed new benchmarks, while free-riding produces too little maintenance of the ones science already relies on.

## 6. What separates a living benchmark from a dead one

Because portability alone does not keep a benchmark useful, researchers need a way to tell a compounding scientific asset from a dead test before spending months building or trusting one. Five properties separate the two.

| Dimension | Living (compounding) benchmark | Dead (or dying) benchmark |
| --- | --- | --- |
| Answer status (BFE axis) | Work in a real environment (L3 to L5) or verifiable unknown answers (L9 to L10), such as open formal conjectures or live forecasting | Static single known-answer quiz (L0 to L2) easily memorized or exhausted |
| Verifier design | Solver-independent and mechanical or physical: proof checkers (Lean), sandboxed test suites, real hardware outcomes, or future real-world resolution | Fragile string matching, unverified answer keys, or an opaque same-family LLM judge |
| Headroom and renewal | Clear room across multiple model generations, or a documented mechanism to generate fresh tasks and retire saturated splits | Top models already above 90%, or no path beyond a single frozen file |
| Contamination and audit hygiene | Versioned item audits, held-out private evaluation sets where needed, and recorded failure checks | High share of broken items (like the 59% flaw rate found in OpenAI's audit of 138 hard SWE-bench Verified tasks) or public answers scraped into pretraining |
| Protocol disclosure | Code, data, harness, token or dollar budget, and attempt count published openly so scores are comparable across releases | Placeholder repository, missing harness details, or an abstract that never states what is graded |

Notice how each row connects back to the theory. A benchmark stays alive when its lock-in stays at or below zero across solver generations, its verifier cannot be gamed without solving the underlying problem, and its protocol is explicit enough that two models separated by two years are measured on the same ruler.

## 7. What researchers should build now

The Big Sleep Theory gives individual teams a wake-up rule based on project size $W$, lock-in $\theta$, and effort cost $\kappa$. The Big Bench Theory turns that rule into a research agenda for four groups deciding where to put their effort right now.

### PhD students and small academic labs

Stop fighting frontier labs on tied training runs ($\theta = 1$) whose median shelf life on public coding benchmarks is under two months against open-weight models and zero days against closed models. Unless you control unique physical hardware or proprietary experimental data, training one more domain fine-tune is the exact tied work Liu and Zheng advise sleeping on.

Shift into portable work where deep domain knowledge creates negative lock-in ($\theta < 0$): formalizing unsolved problems in your subfield, building realistic simulation and lab-execution harnesses, and collecting clean, verified failure cases from real workflows. A doctoral student who builds a rigorous verifier and problem suite for an unsolved scientific task owns an asset that becomes more cited every time a frontier lab releases a stronger model.

### Domain scientists in math, physics, biology, robotics, and medicine

The 2003 black-hole calculation and the 68 Erdős problems show the new division of labor. Scientists do not need to pretrain foundation models to get leverage from them. The bottleneck is turning ambiguous domain goals into crisp problem statements paired with reliable verifiers and high-signal demonstrations (like the 40 expert tactile demonstrations on UniVTAC).

When you formalize an open problem and its acceptance test, you invert the Big Sleep anxiety: every future model jump accelerates your research program instead of erasing your prior work.

### Benchmark builders and evaluation engineers

Do not add to the 81.1% pile of Band 1 known-answer quizzes or the 75% of new benchmark papers whose abstracts hide what is actually graded. Three concrete priorities follow from the data:

1. Move up the BFE ladder. The crowded space is L0 to L2; the open space is real long-horizon environments (L3 to L5) and verifiable unknown-answer benchmarks (L9 to L10), where passing a test produces genuine new knowledge or validated future predictions.
2. Build on shared harnesses instead of racing on plumbing. Using open execution frameworks and publishing complete protocol metadata (model version, prompt/harness, attempt budget, cost per task) invokes Theorem 5: it cuts wasted duplication and lets scores join a cross-generational record.
3. Ship code, data, and audits together. A benchmark without a runnable verifier and an explicit error audit is not a finished scientific instrument.

### Institutions, journals, and funding agencies

Individual incentives alone will not fix the Theorem 6 copying trap. As long as hiring committees, conferences, and grants reward only first-mover model announcements and flashy new leaderboards, maintenance will remain chronically underfunded.

Funding benchmark audits, contamination forensics, live verifier maintenance, and public evaluation registries as first-class scientific outputs changes the payoff $P$ from zero to positive. Without that institutional change, science will keep building faster models while letting its measuring instruments rot.

## 8. Staying awake on purpose

The Big Sleep Theory is right about one thing: grinding blindly on tied work while inference prices halve every 2.5 months is a losing bet. Knowing when to defer a fine-tuning run or a brittle custom policy saves months of wasted work.

The Big Bench Theory supplies the other half of the answer. Sleeping only works because someone stays awake to push capability forward and to define what forward means. For researchers who choose to stay awake, benchmarks are not a fallback career after foundation models took the interesting problems. A benchmark that pairs a real problem statement with an independent verifier and clean data is the portable layer of science: the one artifact that survives model generations, turns faster models into higher scientific yield, and determines whether AI spends the next decade passing exams humans already solved or answering questions nobody knows yet.

## Sources

1. Zhiyang Liu and Rui Zheng (2026). *The Big Sleep Theory: When to Sleep in the Era of AI?* arXiv:2612.38354v1. https://arxiv.org/html/2612.38354v1
2. Koutian Wu et al. (2026). *Benchmark Radar: A Living Database and Search Engine for AI Benchmarks and Evaluation.* arXiv:2609.11115. Live collection badge (78,153 observation records across 149 daily snapshots as of December 25, 2026): https://benchmark-radar.org/
3. Koutian Wu and Ergan Shang (2026). *Benchmarks' First Exam: 13 Levels of AI Benchmarks.* arXiv:2612.02337 (v0.16.0 census: 33,735 total records, 4,631 levelled records, 4,525 deduplicated levelled benchmarks; v0.18.0 model cards: 121 cards from 18 organizations, 169 levelled benchmarks, 1,613 mentions). https://benchmarkfirstexam.com
4. OpenAI (February 23, 2026). *Why SWE-bench Verified no longer measures frontier coding capabilities* (cited in Liu and Zheng, Ref. [62]).
5. Tom Adamczewski and Thomas F. Bloom (2026). *FrontierMath Erdős.* arXiv:2609.25050 (cited in Liu and Zheng, Ref. [1]).
6. Sergey Arkhangelskiy, Dmitry Matov, Vladimir Yakunin, and Alexander Sobol (2026). *PhAIL: Real-robot policy benchmarking from first principles.* arXiv:2612.16633 (cited in Liu and Zheng, Ref. [8]).
7. Ziyong Wang et al. (2026). *GPT-6-Astra understands touch and outperform vision-tactile-language-action models.* arXiv:2610.28457 (cited in Liu and Zheng, Ref. [76]).
