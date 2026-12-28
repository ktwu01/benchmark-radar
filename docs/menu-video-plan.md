# Benchmark Radar Menu-Bar Video Series Plan (13 Videos)

*Written by Gemini · Verified live against `https://benchmark-radar.org/`, `https://ai-benchmark-book.com/`, repo `main` (`5120b8b7`), and `github.com/ktwu01/benchmark-radar` on **2026-12-21**.*

## Executive Summary

Every major AI launch ships a bar chart, yet almost nobody can verify what sits behind it—whether the benchmark is already saturated, which harness produced the score, or whether a viral repo is an actual eval or an empty README. This execution plan turns the full **benchmark-radar.org** top menu bar into a **13-video narrative series** (**1 Main Series Opener + 12 Menu-Bar Videos**, every video **2:05–2:35** long).

Every video follows one dramatic arc—**Hook/Pain (0:00–0:10) → Conflict → Concrete Demo/Decision → Proof → Call to Action**—and speaks to two audiences at once: a 16-year-old newcomer who understands the stakes without jargon, and a frontier eval engineer who expects exact provenance and protocol rigor.

---

## 1. Verified Live Menu-Bar Inventory (`benchmark-radar.org`)

Audited byte-for-byte against live `https://benchmark-radar.org/` and [`site/index.html`](https://github.com/ktwu01/benchmark-radar/blob/main/site/index.html#L274-L323) on **2026-12-21**. Zero menus invented.

| # | Menu Label (EN) | Label (ZH) | Exact URL | `<nav class="view-nav">` Element | Visible? | Video |
| --- | --- | --- | --- | --- | --- | --- |
| — | *(Brand / Opener)* | Benchmark Radar™ | `https://benchmark-radar.org/` | `<a class="brand" href="/">` | Yes (logo) | **Video 00** |
| 1 | `Today` | `今日` | `https://benchmark-radar.org/` | `<button data-view="today">` | **Yes** | **Video 01** |
| 2 | `CLI` | `CLI` | `https://benchmark-radar.org/cli/` | `<a href="/cli/" id="cli-nav">` (dialog + route) | **Yes** | **Video 02** |
| 3 | `Library` | `Benchmark 库` | `https://benchmark-radar.org/library/` | `<a href="/library/" data-view="library">` | **Yes** | **Video 03** |
| 4 | `Models` | `模型` | `https://benchmark-radar.org/models/` | `<a href="/models/" data-view="models">` | **Yes** | **Video 04** |
| 5 | `Trends` | `趋势` | `https://benchmark-radar.org/trends/` | `<a href="/trends/" data-view="trends">` | **Yes** | **Video 05** |
| 6 | `Saturation` | `饱和度` | `https://benchmark-radar.org/saturation/` | `<a href="/saturation/" data-view="saturation">` | **Yes** | **Video 06** |
| 7 | `Landscape` | `全景` | `https://benchmark-radar.org/leaderboard/` | `<a href="/leaderboard/" data-view="leaderboard">` | **Yes** | **Video 07** |
| 8 | `Cite` | `引用` | `https://benchmark-radar.org/cite/` | `<a href="/cite/" id="cite-nav">` (dialog + route) | **Yes** | **Video 08** |
| 9 | `Talks` | `演讲` | `https://benchmark-radar.org/talks/` | `<a href="/talks/">` (static page) | **Yes** | **Video 09** |
| *(DOM)* | `Media` *(hidden)* | `Media` | `https://benchmark-radar.org/media/` | `<a href="/media/" hidden>` (footer & `/cite/`) | No (`hidden`) | In **Video 08** |
| 10 | `Blog` | `博客` | `https://benchmark-radar.org/blog/` | `<a href="/blog/">` (static index) | **Yes** | **Video 10** |
| 11 | `Bench Book` | `评测书` | `https://ai-benchmark-book.com/` | `<a href="https://ai-benchmark-book.com/" target="_blank">` | **Yes** | **Video 11** |
| 12 | `About` | `关于` | `https://benchmark-radar.org/about/` | `<a href="/about/">` (static page) | **Yes** | **Video 12** |

**Masthead utilities (`<div class="masthead-end">`, not nav tabs):** `中` (`#lang-toggle`, English/Chinese in-place toggle) and `Star` (`https://github.com/ktwu01/benchmark-radar`, live star count).

---

## 2. Live-Verified Metrics Snapshot (2026-12-21)

Per [`principle.md`](https://github.com/ktwu01/benchmark-radar/blob/main/principle.md), **discovery artifact records** and **catalog benchmark records** have different units—**never sum them**. Re-check live badges on recording day if filming later.

| Metric | Verified Value | Live Source |
| --- | --- | --- |
| GitHub Stars / Forks | **461 stars · 66 forks** | `gh repo view ktwu01/benchmark-radar` |
| Discovery Corpus | **74,784 records · 145 days** from **42 public sources** (18 connectors + 24 lab feeds) | `benchmark-radar.org/data/records-badge.json`, `config.yml` |
| Unified Catalog | **4,530 benchmarks** across **8 sources** (Claire Radar 2,447 · Model reports 760 · LLM Stats 687 · OpenCompass Hub 461 · MTEB 87 · Benchmark Saturation 60 · Artificial Analysis 25 · Aider 3) | `benchmark-radar.org/data/benchmark-index.json` |
| Scored Catalog / Taxonomy | **919** scored benchmarks · **15,961** score observations · **9 groups / 36 directions** | `benchmark-radar.org/data/benchmark-index.json` |
| Models / Model Cards | **1,201 models** across **113 AI labs** (182 multi-source) · **121 model cards** / **48 source docs** / **2,893 curated rows** | `site/data/models.json`, `data/model_cards.yml`, `data/benchmark_scores.yml` |
| Blog / Bench Book / Papers | **35 posts** on `/blog/` · **v0.2.0 14 chapters** (EN & 中文) on `ai-benchmark-book.com` · `arXiv:2609.11115` (HF #1 Paper of the Day, Sep 14, 2026) & `arXiv:2612.02337` | Live pages |

**Production Spec:** 1920×1080 60fps capture at 125% browser zoom (`1440×810` logical) so table numbers read cleanly on phones; ~145–155 wpm delivery (**305–370 spoken words** per video = **2:05–2:35** runtime).

---

## Video 00 (Main Series Opener): Every AI Launch Has a Bar Chart. Almost Nobody Can Check What's Behind It.

- **Menu / URL:** Series Opener — `https://benchmark-radar.org/` | **Runtime:** 2:30
- **Audience:** Students/builders confused by competing AI leaderboards + frontier eval engineers needing auditable evidence.
- **Story Arc:** Hook (0:00–0:10): 95% launch bar charts hide broken/saturated tests → Conflict: Evidence is scattered across 40+ sources and aggregators average incompatible protocols → Demo/Decision: Tour how two separated populations + 12 menu tabs turn benchmark chaos into 60-second checks → Proof: 74,784 discovery records (42 sources), 4,530 catalog benchmarks (8 sources), 1,201 models, 461 GitHub stars, HF #1 Paper of the Day, top-lab users → CTA: Open site, watch playlist, star repo.
- **Opening Hook Line:** *"Every week, a new AI model drops with a gorgeous 95% bar chart—and almost nobody can tell you whether that test is already broken, or what rules it was actually run under."*
- **Closing Line:** *"Bookmark benchmark-radar.org, hit the playlist to pick the exact tab you need next, and star the repo so the next eval builder finds the evidence before the hype."*
- **Where to Publish:** YouTube (channel trailer + playlist #0), README embed, X/Twitter launch thread, LinkedIn native video, Bilibili & WeChat Video Account (ZH subtitles).

| Time | Spoken Script | Screen Action |
| --- | --- | --- |
| 0:00–0:10 | Every week, a new AI model drops with a gorgeous 95% bar chart—and almost nobody can tell you whether that test is already broken, or what rules it was actually run under. | Flash generic launch bar charts → hard cut to `https://benchmark-radar.org/` masthead. |
| 0:10–0:35 | Think about what happens when your team actually has to make a call. You want to pick a coding model, or design a new benchmark for your paper. So you open twenty tabs—arXiv, GitHub, Hugging Face, three leaderboards, and four lab blogs. Half the links are dead. One benchmark is already saturated. Another repo has two thousand stars and zero code. Worse, most aggregators silently mash incompatible scores into one magic number. | Quick montage of scattered tabs → zoom onto the 12-item Benchmark Radar menu bar. |
| 0:35–1:15 | That is why Benchmark Radar exists. It is a living database built on one stubborn rule: a number is only worth as much as the document it came from. Notice it keeps two populations strictly apart. First, the daily discovery radar scans 42 public sources every day—18 connectors and 24 first-party lab feeds—collecting 74,784 discovery records across 145 days. Second, the unified catalog normalizes 4,530 benchmarks across 8 sources, carrying 15,961 verified score observations across 1,201 models—never averaging incompatible protocols together. | Hover `Today` + `All-time totals` (`74,784`) → click `Library` (`4,530`) → `Models` (`1,201`), highlighting source badges. |
| 1:15–1:55 | Each tab answers one concrete decision. Catching what shipped today? **Today**. Searching offline from your coding agent without hallucinations? **CLI**. Checking if an eval already exists? **Library**. Comparing labs on shared tests only? **Models**. Spotting rising directions? **Trends**. Watching SWE-Bench Verified climb from 8.7% to 95%? **Saturation**. Separating real frontier evals from empty repos? **Landscape**. Plus **Cite**, **Talks**, **Blog**, the 14-chapter **Bench Book**, and **About**—with one-click English and Chinese switching. | Glide left-to-right across all 12 tabs (`Today` → `About`), flashing each view; toggle `中` once and back. |
| 1:55–2:15 | That provenance-first design is why the technical report hit #1 Paper of the Day on Hugging Face, why the repo has 461 stars, and why researchers at OpenAI, Anthropic, Google, Meta, Microsoft, NVIDIA, Amazon, and ByteDance use it to check claims instead of trusting marketing charts. | Show HF #1 badge, institution logos on `/about/`, and `Star 461` badge. |
| 2:15–2:30 | In the next 12 videos, we take one real decision per tab—no fluff, just live data. Bookmark benchmark-radar.org, hit the playlist to pick the exact tab you need next, and star the repo so the next eval builder finds the evidence before the hype. | End card: `benchmark-radar.org`, 12-episode grid, GitHub Star arrow. |

---

## Video 01 (`Today`): How to Catch Today's Real AI Benchmarks in 90 Seconds (Without Drowning in arXiv)

- **Menu / URL:** `Today` — `https://benchmark-radar.org/` | **Runtime:** 2:20
- **Audience:** Eval engineers, PhD students, and AI researchers scanning daily releases in two minutes.
- **Story Arc:** Hook (0:00–0:10): Social feeds show hype, not real daily evals → Conflict: Checking 42 sources manually is impossible → Demo/Decision: Run a 90-second triage using split-pane briefing + radar list, `Latest`/`30d`/`90d`, `Filters` drawer, and archive-wide search → Proof: Open `Sources` fetch health & `All-time totals` (74,784 records / 145 days / 42 sources) + `(i)` sort disclosure → CTA: Subscribe to Daily or Monday weekly email.
- **Opening Hook Line:** *"If you rely on your social feed to find new AI benchmarks, you are only seeing the loudest announcements—not the benchmarks your competitors are actually testing on today."*
- **Closing Line:** *"Start your morning on benchmark-radar.org, drop your email in the sidebar for the Monday roundup, and stop letting your feed decide which evals you see."*
- **Where to Publish:** YouTube (Playlist #1), X/Twitter (90-sec triage clip), LinkedIn, Discord `#daily-radar`, Bilibili & WeChat Video Account.

| Time | Spoken Script | Screen Action |
| --- | --- | --- |
| 0:00–0:10 | If you rely on your social feed to find new AI benchmarks, you are only seeing the loudest announcements—not the benchmarks your competitors are actually testing on today. | Open `https://benchmark-radar.org/` (`Today` active); zoom onto ranked list. |
| 0:10–0:32 | Every morning, new papers hit arXiv, datasets land on Hugging Face, code drops on GitHub, and frontier labs quietly update their engineering blogs. Nobody has two hours a day to check 42 separate sources. So teams either miss critical new evaluations for months, or react only when a flashy demo goes viral. | Briefly expand `Sources` in right sidebar showing live connectors, then collapse. |
| 0:32–1:16 | Here is my 90-second morning check on **Today**. The screen is a resizable split pane. On the right, read **Daily briefing** and **Questions for today**—a plain-English summary of what changed in the last 24 hours, with clickable citations to primary records. On the left is **Today's radar**, ranked by disclosed attention signals. Click the `(i)` icon next to the count to inspect the exact sort logic. Need a wider window? Flip **Latest** to **30 days** or **90 days**, switch **Attention** to **Newest**, or open **Filters** to slice by kind, category, source, or organization. | Drag split divider; highlight `Daily briefing` + `Questions for today`; click `(i)` sort note; toggle `Latest` → `30 days`; open `Filters` drawer. |
| 1:16–1:40 | And here is the shortcut most visitors miss: typing in the **Today** search bar searches the entire archive at once—separating exact catalog benchmark matches at the top from historical discovery leads below—so one query checks both today's news and five months of history. | Type `"SWE-bench"` in `#search-filter`; point to `search-scope-banner` and `Benchmarks with this name`. |
| 1:40–2:04 | Want proof the pipeline isn't hiding blind spots? Open **Sources** and **All-time totals** in the right rail. You see live fetch health across all 42 public sources—18 direct connectors and 24 first-party lab feeds—and all 74,784 discovery records across 145 days. If a source returned zero records today, it says so out loud. | Expand `Sources` and `All-time totals` panels; hover over live counts. |
| 2:04–2:20 | Prefer it delivered? The signup card sits right above the briefing—pick **Daily** or the **Monday weekly roundup**. Start your morning on benchmark-radar.org, drop your email in the sidebar for the Monday roundup, and stop letting your feed decide which evals you see. | Scroll to `Get benchmark updates by email`; click input to reveal `Daily` / `Weekly` choices. |

---

## Video 02 (`CLI`): Stop Letting Your Coding Agent Hallucinate Benchmarks: Give It an Offline Radar

- **Menu / URL:** `CLI` — `https://benchmark-radar.org/cli/` | **Runtime:** 2:20
- **Audience:** Engineers using coding agents (Claude Code, Codex, Cursor, Antigravity) + researchers drafting Related Work sections.
- **Story Arc:** Hook (0:00–0:10): Coding agents cite stale or fabricated benchmarks → Conflict: Web-browsing agents are slow and pull SEO spam → Demo/Decision: Click `CLI`, run `npx skills add ktwu01/benchmark-radar`, execute `search`, `show`, and `related-work` offline → Proof: Deterministic JSON (`matched_tokens`, `missing_tokens`, `data_version`, `verification` flags), same `QueryService` as site, zero silent web fallback → CTA: Install the Skill in one command today.
- **Opening Hook Line:** *"Ask your coding agent to find benchmarks for a paper or an eval harness, and half the time it hands you a stale 2022 dataset—or hallucinates a paper that never existed."*
- **Closing Line:** *"Click CLI on benchmark-radar.org, run `npx skills add ktwu01/benchmark-radar`, and make your coding agent cite real local evidence instead of guessing."*
- **Where to Publish:** YouTube (Playlist #2), X/Twitter (dev terminal demo), Hacker News / `r/LocalLLaMA` / `r/MachineLearning`, README CLI section, Bilibili.

| Time | Spoken Script | Screen Action |
| --- | --- | --- |
| 0:00–0:10 | Ask your coding agent to find benchmarks for a paper or an eval harness, and half the time it hands you a stale 2022 dataset—or hallucinates a paper that never existed. | Split screen: hallucinated agent response vs. clicking `CLI` in `benchmark-radar.org` nav bar. |
| 0:10–0:32 | Model weights freeze months ago, and ad-hoc web searches pull SEO blog spam instead of structured records. When an agent drafts a Related Work table from memory, you end up wasting an hour checking whether every BibTeX entry is even real. | Show `/cli/` modal (`Query it locally (CLI version)`) and one-click `Install` block. |
| 0:32–1:24 | Click **CLI** in the menu bar. One command—`npx skills add ktwu01/benchmark-radar`—hands your agent the local CLI and its consumer Skill. On your first question, it installs the tool and syncs the full offline dataset onto your machine, so you can query all 4,530 catalog benchmarks and recent Radar leads straight from your terminal. Watch three real commands. First, `benchmark-radar search "agentic coding" --scope catalog --json` runs deterministic BM25F lexical search—keeping verified **catalog** records separate from unverified **radar** leads. Second, `benchmark-radar show <slug> --json` pulls the exact paper, repo, dataset, openness, and reported scores. Third, writing a paper? `benchmark-radar related-work "Agent eval=agent benchmark" --json` outputs LaTeX, BibTeX, and a Markdown comparison table straight from real records. | Terminal: run `npx skills add ktwu01/benchmark-radar`, `benchmark-radar status --json`, `search`, `show`, and `related-work --json`. |
| 1:20–1:56 | Look at the proof that this is built for rigor, not demos. Every JSON result prints `matched_tokens`, `missing_tokens`, `data_version`, and `verification` flags like `authors_missing` or `radar_lead_unverified`—forcing the agent to verify primary sources before calling a draft final. If no record covers all query terms, it returns `no_confident_match` with zero silent web fallback. And if you typed a query on the site first, clicking **CLI** pre-fills a ready-to-paste agent prompt carrying that exact query. | Highlight `matched_tokens`, `missing_tokens`, `verification`, `data_version`; flash `/cli/` dynamic `Agent prompt` box. |
| 1:56–2:20 | One `QueryService` powers both the website and your terminal—offline, fast, and reproducible. Click **CLI** on benchmark-radar.org, run `npx skills add ktwu01/benchmark-radar`, and make your coding agent cite real local evidence instead of guessing. | Large terminal command overlay + `benchmark-radar.org/cli/`. |

---

## Video 03 (`Library`): Before You Spend 3 Months Building an Eval, Check Whether It Already Exists

- **Menu / URL:** `Library` — `https://benchmark-radar.org/library/` | **Runtime:** 2:20
- **Audience:** Startup eval leads, grad students scoping a thesis benchmark, and dataset authors.
- **Story Arc:** Hook (0:00–0:10): Teams waste months reinventing benchmarks that already exist → Conflict: Keyword searches miss acronym-named benchmarks spread across 8 registries → Demo/Decision: Browse `Library` (9 groups, 36 directions → `Agentic Coding & SWE`), sort by `Most documented` & `Most stars gained (30 days)`, save 3 candidates, follow direction → Proof: Full 4,530-benchmark catalog across 8 sources (unscored entries kept visible) with direct paper/code/dataset links → CTA: Build your Saved shortlist before writing a harness.
- **Opening Hook Line:** *"The most expensive mistake in AI evaluation isn't a bad prompt—it's spending three months building a benchmark that someone already published last quarter."*
- **Closing Line:** *"Open benchmark-radar.org/library, follow your research direction, and build your shortlist before you spend a single dollar reinventing an existing test."*
- **Where to Publish:** YouTube (Playlist #3), LinkedIn (eval PM / eng-lead audience), X/Twitter, WeChat / Bilibili.

| Time | Spoken Script | Screen Action |
| --- | --- | --- |
| 0:00–0:10 | The most expensive mistake in AI evaluation isn't a bad prompt—it's spending three months building a benchmark that someone already published last quarter. | Open `https://benchmark-radar.org/library/`, showing direction tree and cards. |
| 0:10–0:32 | You try to do your homework on arXiv and GitHub awesome-lists, and still miss half the field—because real benchmarks sit scattered across model cards, OpenCompass Hub, LLM Stats, MTEB, Artificial Analysis, Aider, and fresh papers with cryptic acronyms that never match your keyword search. | Pan left sidebar highlighting **9 taxonomy groups** (`Reasoning & Knowledge`, `Coding & AI R&D`, `Agents`, `Safety & Security`, etc.). |
| 0:32–1:22 | **Library** fixes that. Instead of guessing keywords, browse all **4,530 normalized benchmarks** organized into **9 groups and 36 research directions**—from Reasoning and Multimodal all the way to Embodied AI and Safety. Suppose my team wants to evaluate an autonomous coding agent. I click **Coding & AI R&D**, then **Agentic Coding & SWE** to inspect the entire population for that niche, not just the three names trending on social media. Next, open the sort menu: **Most documented** shows which tests frontier labs report in model cards, while **Most stars gained (30 days)** surfaces the newest challengers engineers are adopting right now. Click **Save** on three finalists, hit **Follow this direction**, and **Saved** plus **My directions** become your living shortlist. | Click `Coding & AI R&D` → `Agentic Coding & SWE`; switch sort (`Most documented` → `Most stars gained (30 days)`); click Save on 3 items; toggle `Saved` and `My directions`. |
| 1:18–1:54 | Notice why you can trust the completeness here: Benchmark Radar normalizes **8 catalog sources** under one contract without deleting unscored benchmarks. Even a brand-new dataset with zero model scores yet remains visible here—showing its source badge, release date, paper, repo, and dataset links—so you audit all 4,530 records, never a hand-picked top-30 list. | Open one benchmark detail page showing paper/repo/dataset links and provenance; return to `/library/` full status count. |
| 1:54–2:20 | If five maintained benchmarks already cover your exact task, adopt one and ship months faster. If the Library confirms a genuine gap in the literature, you now have the exact related work and citations to prove why your new benchmark needs to exist. Open benchmark-radar.org/library, follow your research direction, and build your shortlist before you spend a single dollar reinventing an existing test. | End card: `benchmark-radar.org/library/` highlighting `Saved` and `My directions`. |

---

## Video 04 (`Models`): Why Two Labs Claim "#1" on the Same Benchmark (And How to Check Both in 30 Seconds)

- **Menu / URL:** `Models` — `https://benchmark-radar.org/models/` | **Runtime:** 2:20
- **Audience:** AI developers picking production models, ML researchers checking baselines, and technical leads vetting vendor claims.
- **Story Arc:** Hook (0:00–0:10): Multiple labs claim "#1" on the same test in the same month → Conflict: Cherry-picked benchmark subsets and hidden protocol differences distort launch blogs → Demo/Decision: Open `Models`, filter labs/models, check **`Only benchmarks all shown models share`**, and click a score cell to inspect exact protocol and source document → Proof: 1,201 models across 113 labs (182 multi-source), exact protocol notes (e.g., `Thinking (High), No tools`), source-partitioned dropdown → CTA: Check `/models/` before migrating a single prompt.
- **Opening Hook Line:** *"Ever notice how three different AI labs can launch a model in the same month and all three claim '#1' on the exact same benchmark?"*
- **Closing Line:** *"Before you migrate a single prompt to a new model, open benchmark-radar.org/models, check 'Only benchmarks all shown models share', and click the score to verify the rules behind the number."*
- **Where to Publish:** YouTube (Playlist #4), X/Twitter (45-sec teaser on the shared-benchmarks toggle + cell panel), LinkedIn, Bilibili & WeChat Video Account.

| Time | Spoken Script | Screen Action |
| --- | --- | --- |
| 0:00–0:10 | Ever notice how three different AI labs can launch a model in the same month and all three claim "#1" on the exact same benchmark? | Open `https://benchmark-radar.org/models/`, showing the model × benchmark matrix. |
| 0:10–0:34 | That isn't always lying—it is cherry-picking and protocol drift. Lab A publishes the six tests where it wins and drops the two where it trails. Lab B uses max thinking effort averaged over five trials, while Lab C runs single-shot without tools. A static blog table hides all of that. | Scroll columns; click `(i)` next to `Models` (`Select a score to see its setting and source`). |
| 0:34–1:22 | Open **Models**. It tracks **1,201 models across 113 AI labs**, with **182 models** covered by multiple independent sources. Suppose I'm comparing frontier models for a reasoning workload. I filter by **Lab** or type into **Search models**, sort by **Most benchmarks** or **Newest**, and tick the most honest checkbox on the web: **Only benchmarks all shown models share**. Instantly every cherry-picked one-off test vanishes, leaving pure head-to-head overlap. Now click one score cell—say GPQA Diamond. The side panel slides out with the exact reporting source, date, test protocol like `Thinking (High), No tools`, and the direct link to the source card. | Filter labs/search; check `#models-shared` (`Only benchmarks all shown models share`); click a GPQA Diamond score cell to open `#models-panel` (`Score details`). |
| 1:22–1:58 | Equally important is what **Models** refuses to do. Open the **Source** filter—Model reports, Artificial Analysis, LLM Stats, Aider. Benchmark Radar never blends a lab's self-reported score with an independent third-party harness into one hidden average, because those measurements were run under different prompts, budgets, and scaffolding. When two sources disagree on the same model, both numbers sit right next to each other with their full receipts, dates, and clickable evidence links so you decide which evaluation setup matches your real production environment. | Open `#models-source` dropdown; click a cell from a second source to compare provenance. |
| 1:54–2:20 | That 30-second check saves weeks of blind A/B testing and keeps marketing decks from steering your stack. Before you migrate a single prompt to a new model, open benchmark-radar.org/models, check **Only benchmarks all shown models share**, and click the score to verify the rules behind the number. | Hold split view of shared matrix + open `Score details` panel + URL card. |

---

## Video 05 (`Trends`): Where AI Evaluation Is Actually Moving Next — Measured, Not Guessed

- **Menu / URL:** `Trends` — `https://benchmark-radar.org/trends/` | **Runtime:** 2:20
- **Audience:** Research leads, PhD students picking thesis topics, analysts, and eval roadmap owners.
- **Story Arc:** Hook (0:00–0:10): Everyone has hot takes on what's booming or dead, without period-over-period data → Conflict: Raw counts mislead when undated items, re-announcements, or scraper outages aren't separated → Demo/Decision: Open `Trends`, compare `Last 30 days` vs `Previous period`, inspect `Agentic Coding & SWE` (`43` vs `31`, `+12`, `+361` stars) vs cooling directions, toggle `Releases only`, audit `Dev checker` → Proof: Explicit `Undated` column, 16-week sparklines, and raw daily `Fetch health` table → CTA: Check `/trends/` before setting next quarter's eval roadmap.
- **Opening Hook Line:** *"Everyone in AI loves declaring what's booming and what's dead—until you ask them for a 30-day delta with the prior period sitting right next to it."*
- **Closing Line:** *"Before you lock in your next research direction or eval roadmap, check benchmark-radar.org/trends—and let real release velocity beat social-media vibes."*
- **Where to Publish:** YouTube (Playlist #5), LinkedIn, X/Twitter (clip of 30-day direction delta table), Bilibili & WeChat Video Account.

| Time | Spoken Script | Screen Action |
| --- | --- | --- |
| 0:00–0:10 | Everyone in AI loves declaring what's booming and what's dead—until you ask them for a 30-day delta with the prior period sitting right next to it. | Open `https://benchmark-radar.org/trends/`, zooming onto `New benchmark records by research direction`. |
| 0:10–0:32 | Whether you are a PhD student choosing a research direction or an eval lead planning next quarter, social hype is a terrible compass. One viral post makes a tiny niche look massive, while a real wave of new benchmarks quietly doubles in volume off your timeline. | Pan columns: `New`, `Previous period`, `Change`, `Undated`, `Stars gained, 30 days`, `16-week trend`. |
| 0:32–1:20 | **Trends** turns guesswork into a live instrument panel. At the top, every research direction compares the **Last 30 days**—or 60 or 90—against the prior period of equal length. Look at **Agentic Coding & SWE** live: **43** new records versus **31** in the previous period—a **+12** surge with **+361 GitHub stars gained** in 30 days. Contrast that with **Factuality & Hallucination** or **Knowledge & Expert QA**, both down **-10** over the same window. Click any direction row and the focus panel opens its 16-week weekly curve and the exact newest releases driving the move, linked straight into Library. | Toggle `30 / 60 / 90 days`; highlight `Agentic Coding & SWE` (`43 | 31 | +12 | +361`) vs `Factuality & Hallucination` (`15 | 25 | -10`); click row to open `#direction-focus`. |
| 1:20–1:58 | Now notice three honesty checks most dashboards hide. First, the explicit **Undated** column—records without verified release dates are never faked into recent counts, so old benchmarks backfilled this week don't create fake spikes. Second, scroll down to **New by domain** and **Daily evidence and attention volume**, then check **Releases only** to strip out re-announced updates and count genuinely new launches. Third, expand **Dev checker** at the bottom: raw daily **Fetch health** per source lets you confirm a dip is real research slowdown, not a broken scraper. | Point to `Undated`; scroll to daily chart and tick `#trend-released-only`; expand `Dev checker` table. |
| 1:56–2:20 | That is how you separate a genuine shift in AI evaluation from a noisy week online. Before you lock in your next research direction or eval roadmap, check benchmark-radar.org/trends—and let real release velocity beat social-media vibes. | Return to direction table + 16-week sparklines with `benchmark-radar.org/trends/`. |

---

## Video 06 (`Saturation`): Is Your Favorite Benchmark Already Broken? Watch SWE-bench Verified Hit 95%

- **Menu / URL:** `Saturation` — `https://benchmark-radar.org/saturation/` | **Runtime:** 2:25
- **Audience:** Frontier model evaluators, engineering teams gating releases on public benchmarks, and newcomers curious why famous benchmarks retire.
- **Story Arc:** Hook (0:00–0:10): Gating releases on a 95%-saturated test measures noise, not capability → Conflict: Trackers either hide saturated tests or draw fake smooth lines across incompatible runs → Demo/Decision: Search `SWE-Bench Verified` (showing search bypasses the `< 70` slider), trace 8.7% → 95.0% (111 models on LLM Stats; 96.0% on Model reports), read `How to read this chart`, then clear search to find `< 70` replacements (`HLE` 55.5%, `CritPt` 32.3%) → Proof: Verbatim cited dots, non-interpolated record line, full 4,530-record search → CTA: Audit your team's go-to benchmark at `/saturation/`.
- **Opening Hook Line:** *"If your team is still picking models using a benchmark where everyone scores 95%, you aren't measuring intelligence anymore—you're measuring noise."*
- **Closing Line:** *"Type your team's favorite benchmark into benchmark-radar.org/saturation right now—and if the curve is kissing the ceiling, use the 70 slider to pick its replacement before your next release."*
- **Where to Publish:** YouTube (Playlist #6), X/Twitter (viral clip of SWE-Bench Verified climbing 8.7% → 95%), LinkedIn, README cross-link, Bilibili & WeChat Video Account.

| Time | Spoken Script | Screen Action |
| --- | --- | --- |
| 0:00–0:10 | If your team is still picking models using a benchmark where everyone scores 95%, you aren't measuring intelligence anymore—you're measuring noise. | Open `https://benchmark-radar.org/saturation/?lscore=70&lfrontier=llm-stats-swe-bench-verified`. |
| 0:10–0:32 | Benchmarks have a shelf life. Early on, 30% versus 55% is a massive signal. Eighteen months later, frontier models pile up at 94%, 95%, 96%—well inside label noise and harness tweaks. Yet teams keep putting saturated scores in exec decks because nobody checked the trajectory. | Hover early 2024 points vs. tight 2026 cluster near ceiling. |
| 0:32–1:22 | Let's test this on **Saturation**. The top slider defaults to **below 70** so browsing surfaces tests with headroom. Now watch what happens when I search **SWE-Bench Verified**: searching bypasses the 70 cutoff and scans the entire **4,530-benchmark catalog**—including saturated and unscored entries—so nothing gets hidden. Select the LLM Stats record: **111 models** plotted by each model's release date (a model-release proxy, not an evaluation timestamp), climbing from **8.7%** on GPT-4o mini (July 2024) to **95.0%** (June 2026)—and **96.0%** on the separate Model reports record. You can even filter by a single model name to see every benchmark where it has a reported score. | Highlight slider at `70`; type `SWE-Bench Verified`; hover 8.7% start and 95.0% peak; point to `#benchmark-model-input`. |
| 1:22–1:58 | Open **How to read this chart** for the methodological proof behind every dot. Every value is read verbatim from a cited source, and the date basis stays explicit by source: Model reports plot each score at its cited document's publication date, while aggregators like LLM Stats plot by model release date as a proxy rather than claiming an evaluation-time trend. The record line connects only actual new reported highs—never interpolating across missing months and never pretending two labs ran identical harnesses or prompts. When no newer number exists, the gap stays visible. Whether a benchmark is truly saturated stays *your* informed conclusion, backed by receipts instead of an opaque red badge. | Open `#frontier-explainer-sub`; hover legend below chart; click a dot to show source citation and date basis. |
| 1:54–2:25 | Clear the search box and the **below 70** cutoff snaps back—surfacing active replacements with real headroom, like **Humanity's Last Exam** at **55.5%** across 577 models, or **CritPt** at **32.3%** across 492 models. Type your team's favorite benchmark into benchmark-radar.org/saturation right now—and if the curve is kissing the ceiling, use the 70 slider to pick its replacement before your next release. | Clear search; click `Humanity's Last Exam` or `CritPt`; end card with `benchmark-radar.org/saturation/`. |

---

## Video 07 (`Landscape`): Viral Empty Repo vs. Real Frontier Benchmark: Reading the Full Eval Landscape

- **Menu / URL:** `Landscape` — `https://benchmark-radar.org/leaderboard/` | **Runtime:** 2:30
- **Audience:** Dual — newcomers learning which benchmarks matter + eval researchers picking hard, widely adopted benchmarks for a suite.
- **Story Arc:** Hook (0:00–0:10): Two traps ruin eval suites—viral empty repos and obscure zero-adoption tests → Conflict: Buzz leaderboards reward README-only hype while tiny shortlists drop thousands of benchmarks → Demo/Decision: Inspect `Landscape` Mode 1 (`Latest releases` + data-coverage tag + demoted-not-deleted placeholder holdbacks), then Mode 2 (`Model-card adoption` → **Benchmark Frontier** + gold Pareto staircase + `(i)` notes) → Proof: Live `Latest releases` (`WorldRender` 67, `RSI-Exam 1.0` 62, `AutoResearch Arena` 59) & Pareto giants (`HLE` 577 models, `SciCode` 577, `CritPt` 492, `Terminal-Bench Hard` 432) → CTA: Pick your next eval off the gold Pareto frontier.
- **Opening Hook Line:** *"Two traps ruin almost every AI evaluation suite: falling for a viral benchmark repo with zero code inside, or picking a hard test that nobody else actually runs."*
- **Closing Line:** *"Open benchmark-radar.org/leaderboard, inspect the gold Pareto frontier, and choose benchmarks that are both hard enough to matter and widely tested enough to compare."*
- **Where to Publish:** YouTube (Playlist #7), X/Twitter (hero clip of Benchmark Frontier + Pareto staircase), LinkedIn, Bilibili & WeChat Video Account.

| Time | Spoken Script | Screen Action |
| --- | --- | --- |
| 0:00–0:10 | Two traps ruin almost every AI evaluation suite: falling for a viral benchmark repo with zero code inside, or picking a hard test that nobody else actually runs. | Open `https://benchmark-radar.org/leaderboard/` (`Landscape`), flashing `Latest releases` then `Benchmark Frontier`. |
| 0:10–0:32 | Rank purely by buzz and a flashy README with "code coming soon" takes number one. Ignore adoption completely and you burn compute on a test with zero baseline scores from other models. You need a full landscape—not a vanity leaderboard. | Point to mode tabs: `Latest releases`, `Model-card adoption`, `Saturation`. |
| 0:32–1:16 | Start in **Latest releases**, defaulted to **30 days** with **7-day** and **90-day** switches. Look at current leaders like **WorldRender**, **RSI-Exam 1.0**, and **AutoResearch Arena**. Under each attention score sits a separate **data-coverage tag**—like `high data`—showing how many signals backed the number, not a quality grade. And look at the held-back section below: repos with only a README or images—no code, no data—are **demoted, never deleted**. They stay inspectable with the exact reason why, so empty hype never outranks shipped benchmarks. | Toggle `7d / 30d / 90d`; hover `(i)` beside `Attention score`; scroll briefly to held-back placeholder disclosure. |
| 1:16–2:12 | Now click **Model-card adoption** to open **Benchmark Frontier**. Every mark is a scored benchmark from 2024 onward: left-to-right is release or first-score date, depth is highest reported score synced to the **below 70** slider, and **height** is distinct **Models with reported scores**—or flip the dropdown to **Source documents**. Look at the gold staircase projected on the left wall: the **Pareto frontier** of the hardest benchmarks with the broadest model coverage—**Humanity's Last Exam** with **577** scored models, **SciCode** with **577**, **CritPt** with **492**, and **Terminal-Bench Hard** with **432**. Hollow marks flag unverified scales so they stay inspectable without distorting the frontier, and one collapsed `(i)` note below reconciles every excluded, undated, or pre-2024 record. | Switch to `Model-card adoption`; slide `70` → `100` → `70`; flip `Height` dropdown; hover `HLE`, `SciCode`, `CritPt`, `Terminal-Bench Hard`; open `(i)` note. |
| 2:08–2:30 | Scroll below the chart to audit **Most documented benchmarks** and inspect every source document in the catalog. Open benchmark-radar.org/leaderboard, inspect the gold Pareto frontier, and choose benchmarks that are both hard enough to matter and widely tested enough to compare. | Scroll past `Most documented benchmarks` + `Audit the counts`; end card on `Benchmark Frontier`. |

---

## Video 08 (`Cite`): Don't Lose Reviewer Trust Over a Sloppy Benchmark Citation

- **Menu / URL:** `Cite` — `https://benchmark-radar.org/cite/` *(includes the `/media/` archive mirrored inside the card)* | **Runtime:** 2:15
- **Audience:** Academic paper authors (NeurIPS/ICLR/ACL/ICML), technical-report writers, and students citing corpus counts or score histories.
- **Story Arc:** Hook (0:00–0:10): 15 minutes before deadline, co-author asks how to cite the benchmark data → Conflict: Bare URLs invite reviewer pushback and hunting for BibTeX wastes critical minutes → Demo/Decision: Click `Cite` (`/cite/`), copy one-click **APA**, **BibTeX** (`arXiv:2609.11115`), or **`CITATION.cff`**, and verify third-party coverage in **In the media** (`/media/`) → Proof: 16-author technical report (`arXiv:2609.11115`, HF #1 Paper of the Day Sep 14, 2026), BFE companion (`arXiv:2612.02337`), and 17 listed external references → CTA: Bookmark `/cite/` and cite cleanly.
- **Opening Hook Line:** *"It is fifteen minutes before your paper deadline, you pulled benchmark coverage numbers from the web, and your co-author asks: 'Wait—how do we actually cite this?'"*
- **Closing Line:** *"Bookmark benchmark-radar.org/cite, drop the BibTeX straight into your `.bib` file, and help keep a free, living benchmark database maintained for the whole community."*
- **Where to Publish:** YouTube (Playlist #8), X/Twitter (pre-conference-deadline tip), Academic Discord / WeChat research groups.

| Time | Spoken Script | Screen Action |
| --- | --- | --- |
| 0:00–0:10 | It is fifteen minutes before your paper deadline, you pulled benchmark coverage numbers from the web, and your co-author asks: "Wait—how do we actually cite this?" | Open `https://benchmark-radar.org/` and click `Cite`, opening `/cite/` modal. |
| 0:10–0:32 | Dropping a bare website URL in a footnote is the fastest way to get a reviewer questioning whether your dataset is reproducible, versioned, or documented. And digging through a GitHub repo for author lists and BibTeX fields right before submission is pure friction. | Zoom onto `Cite this work` (`Pick the format your paper or repository needs, then click it to copy.`). |
| 0:32–1:18 | That is why **Cite** lives right in the menu bar—and at its own short link, **benchmark-radar.org/cite**. Three one-click copy blocks cover every workflow. Writing a memo or report? Click **APA** for the complete 2026 citation to **arXiv:2609.11115**. Writing in LaTeX? Click **BibTeX** for an escape-safe `@misc` block with all sixteen authors ready to paste. Maintaining a repo or dataset card? Click **Citation file (.cff)** to copy or open the machine-readable `CITATION.cff`. And if you use the 13-level taxonomy from Benchmarks' First Exam, cite **arXiv:2612.02337** alongside it—the exact data terms stay crystal clear. | Click `APA`, `BibTeX`, and `Citation file (.cff)` copy blocks sequentially; flash `View the citation file`. |
| 1:18–1:56 | Scroll down inside the same modal and you get **In the media**—17 verifiable external links including the **Cohere Labs** open-science talk, **Pebblous**, **Daily AI Wire News**, **Papers with Code**, **alphaXiv**, and **Hugging Face Papers**, where the technical report reached **#1 Paper of the Day** on September 14, 2026. That exact public archive also lives at `/media/` in the footer whenever a reviewer, collaborator, or journalist asks for independent third-party coverage—and if you use a coding agent with the Benchmark Radar Skill, it can even insert the BibTeX entry and suggest three clean places to cite it in your manuscript. | Scroll `In the media`; briefly open `/media/` and flash HF #1 badge. |
| 1:52–2:15 | Benchmark Radar is free for non-commercial research, and citations are what keep 42 daily crawlers and 4,530 catalog records maintained. Bookmark benchmark-radar.org/cite, drop the BibTeX straight into your `.bib` file, and help keep a free, living benchmark database maintained for the whole community. | Return to `/cite/` BibTeX card + end screen. |

---

## Video 09 (`Talks`): 60 Minutes of Hard-Won Eval Reality — With Every Slide and Speaker Note Open

- **Menu / URL:** `Talks` — `https://benchmark-radar.org/talks/` | **Runtime:** 2:15
- **Audience:** Lab reading groups, engineering managers onboarding eval teams, and students who learn faster from a structured narrative talk.
- **Story Arc:** Hook (0:00–0:10): Onboarding a team on why benchmarks break takes a clear talk, not a spreadsheet → Conflict: Most great talks vanish behind missing decks and zero speaker notes → Demo/Decision: Open `Talks` (`/talks/`), inspect the Cohere Labs talk (*"Benchmark Radar: Keeping a Living Map of AI Evaluation"*, Nov 29, 2026) with YouTube **Recording**, open **Slides + Speaker Notes**, and **Benchmarks' First Exam** link → Proof: Live YouTube talk (`1J4scKjeUoI`), written speaker notes covering 13 levels, saturation, audits, and **six checks before trusting a benchmark** → CTA: Drop `/talks/` in your team reading group this week.
- **Opening Hook Line:** *"A dashboard can show you 4,530 benchmarks—but when you need to get a whole engineering team aligned on why benchmarks fail, you don't send them a spreadsheet."*
- **Closing Line:** *"Drop benchmark-radar.org/talks into your team's reading-group channel this week—and run those six checks before trusting the next benchmark on your roadmap."*
- **Where to Publish:** YouTube (Playlist #9 — linked alongside the full Cohere Labs talk), LinkedIn, X/Twitter, University & Lab Discords, Bilibili.

| Time | Spoken Script | Screen Action |
| --- | --- | --- |
| 0:00–0:10 | A dashboard can show you 4,530 benchmarks—but when you need to get a whole engineering team aligned on why benchmarks fail, you don't send them a spreadsheet. | Open `https://benchmark-radar.org/talks/`, framing the Cohere Labs talk card. |
| 0:10–0:32 | Most conference and community talks suffer from the same flaw: you watch a great one-hour lecture, try to share one key slide with your team a month later, and the deck is gone—no speaker notes, no links to the underlying data, just a blurry screenshot. | Hover over `Recording`, `Slides`, and `Benchmarks' First Exam` links. |
| 0:32–1:22 | **Talks** ships every talk as a reusable learning kit. Open **Benchmark Radar: Keeping a Living Map of AI Evaluation**—the November 29, 2026 **Cohere Labs Open Science Community** talk by Koutian Wu at UT Austin. Right on one page you get three companion artifacts. First, the full YouTube **Recording** for your reading group. Second, the open web **Slides** with full written **speaker notes**—so if you only have five minutes before an architecture review, you can skim the entire argument without scrubbing an hour of video. Third, direct links to the empirical record behind the deck, including **Benchmarks' First Exam** across 13 capability levels. | Click `Slides` to open slides + speaker notes; step through 2–3 visual slides (13 levels, saturation, audits); flash YouTube recording. |
| 1:22–1:58 | The fastest section to steal for your own team? Jump straight to the **six checks before a team trusts a benchmark**—walking through what independent audits actually uncover when they re-run popular evals, why social attention is not construct validity, how fast static benchmarks saturate once frontier labs optimize for them, and why so many benchmarks cluster at lower capability levels. Every single slide links directly back to live, inspectable records instead of frozen screenshots you can't verify. | Pause on the six-checks slide showing crisp speaker notes underneath. |
| 1:54–2:15 | Whether you are running a university seminar, onboarding a new eval engineer, or convincing leadership to audit an internal leaderboard, this page does the heavy lifting. Drop benchmark-radar.org/talks into your team's reading-group channel this week—and run those six checks before trusting the next benchmark on your roadmap. | Return to `/talks/` card + URL overlay. |

---

## Video 10 (`Blog`): Fact-Checking Viral AI Benchmark Claims Against the Real Corpus

- **Menu / URL:** `Blog` — `https://benchmark-radar.org/blog/` | **Runtime:** 2:20
- **Audience:** AI builders, researchers, and technical leads tired of unverified viral hot takes about model scores and evals.
- **Story Arc:** Hook (0:00–0:10): Viral AI posts drop shocking stats ("100% on math, 54% at work"; "93.6% vs. 17.5%") that nobody fact-checks → Conflict: Distorted screenshots turn into engineering dogma inside company Slacks → Demo/Decision: Open `Blog` (`/blog/`), show both formats across **35 published posts**—daily briefs (`Dec 21 2026: CVDP-Verified +5`) + evidence-checked deep dives (`Howe Wang`, `Sharath Majjigi`, `Hamel Husain & Antaripa Saha`, `John Yang CS329Z`)—and trace cited receipts inside one article → Proof: 35 live open-HTML posts, explicit labeling of personal essays vs. benchmark studies, bilingual synthesis → CTA: Check `/blog/` before sharing the next viral eval take.
- **Opening Hook Line:** *"Every week a viral AI post drops a shocking stat—'100% on math, 54% at work,' or '93.6% versus 17.5%'—and almost nobody stops to check if the numbers are real."*
- **Closing Line:** *"Next time a viral benchmark claim hits your team chat, check benchmark-radar.org/blog first—and subscribe so the fact-checked brief lands before the hot takes do."*
- **Where to Publish:** YouTube (Playlist #10), X/Twitter (companion clip for new fact-check threads), LinkedIn, WeChat Official Account & Bilibili.

| Time | Spoken Script | Screen Action |
| --- | --- | --- |
| 0:00–0:10 | Every week a viral AI post drops a shocking stat—"100% on math, 54% at work," or "93.6% versus 17.5%"—and almost nobody stops to check if the numbers are real. | Open `https://benchmark-radar.org/blog/` (`What changed in AI evaluation, and why it matters`). |
| 0:10–0:34 | That is how myths harden into engineering policy. Someone screenshots a quote from a podcast or an X thread, drops it in a team Slack, and suddenly an org either abandons evals completely or trusts a broken leaderboard—without ever opening the primary paper, the benchmark harness, or the actual error traces behind the headline. | Scroll down `/blog/` index showing the stream of daily briefs and fact-checked posts. |
| 0:34–1:28 | The **Blog** tab—already **35 published posts** and growing daily—runs two tight formats. First, the **Daily AI benchmark brief**, like December 21's brief on **CVDP-Verified** plus five new releases, giving you a permanent, searchable log of what shipped each day. Second, **evidence-checked deep dives** that test popular practitioner claims against primary sources and the live Radar corpus. Look right on the front page: fact-checking Howe Wang on saturating benchmarks versus enterprise evals, checking Sharath Majjigi's 93.6% vs. 17.5% gap, checking Hamel Husain and Antaripa Saha on reading traces before trusting scores, and distilling John Yang's Stanford CS329Z lecture on agent benchmark design. Open any article: every quantitative claim links directly to receipts, and when a post is a personal essay rather than an empirical study, it says so right in the deck. | Click into `100% on math, 54% at work` (or `Read the traces before you trust the score`), highlight cited links; flash `AI benchmark brief, Dec 21 2026`. |
| 1:28–2:00 | It also bridges English and Chinese evaluation communities—translating sharp writing on Big Bench economics, neo-lab data loops, and agent harnesses so high-signal lessons don't stay trapped in one language bubble. And unlike paywalled newsletters, every article is open HTML with clean permalinks you can drop straight into a design doc or RFC. | Scroll past translated essays (`Big Bench Theory`, `John Yang CS329Z`) and highlight clean permalink + RSS/email signup. |
| 2:00–2:20 | Opinion is cheap; checked evidence is rare. Next time a viral benchmark claim hits your team chat, check benchmark-radar.org/blog first—and subscribe so the fact-checked brief lands before the hot takes do. | Return to `/blog/` top view + URL/RSS callout. |

---

## Video 11 (`Bench Book`): A 2-Point Benchmark Lead Is Coin-Flip Noise: Inside the Open-Source Bench Book

- **Menu / URL:** `Bench Book` — `https://ai-benchmark-book.com/` | **Runtime:** 2:30
- **Audience:** Dual — students wanting a rigorous textbook on AI evals + senior engineers designing harnesses, verifiers, and production trace flywheels.
- **Story Arc:** Hook (0:00–0:10): A 2-point lead on a 300-item benchmark is coin-flip noise → Conflict: Engineers learn evals from scattered posts instead of probability, psychometrics, and adversarial systems → Demo/Decision: Click `Bench Book` (`ai-benchmark-book.com`), navigate the 14-chapter monograph (v0.2.0, EN & 简体中文 + PDFs + `calculations/calc.py`) using Ch 4 (McNemar 2.7× speedup), Ch 8 (verifiers & judge bias), and Ch 13 (14 release gates) → Proof: Live monograph findings (half-life down 75% from 15.0 to 3.8 mo; uncalibrated judges +21.9 pp; Lean 4 spec omissions 19.6%–25.5%; 74.0% newly levelled / 90.4% catalog at L0–L2; 1 of 4,631 at L9+) → CTA: Open Chapter 4 or 13 and run `calc.py`.
- **Opening Hook Line:** *"A two-point lead on a 300-item benchmark looks great on a launch slide—until you run the math and realize it is statistically indistinguishable from a coin flip."*
- **Closing Line:** *"Click Bench Book in the Benchmark Radar menu bar, open Chapter 4 or the Chapter 13 release checklist, and start engineering evaluations that actually survive contact with reality."*
- **Where to Publish:** YouTube (Playlist #11), X/Twitter (4 headline quantitative stats + book tour), Hacker News / `r/MachineLearning`, LinkedIn, Bilibili & WeChat Video Account (highlight `简体中文` edition!).

| Time | Spoken Script | Screen Action |
| --- | --- | --- |
| 0:00–0:10 | A two-point lead on a 300-item benchmark looks great on a launch slide—until you run the math and realize it is statistically indistinguishable from a coin flip. | Click `Bench Book` in `benchmark-radar.org` menu bar → opens `https://ai-benchmark-book.com/`. |
| 0:10–0:34 | That is the blind spot behind most broken AI evaluations. Teams treat a score as one magic number, when it is really a seven-variable function of model, dataset, prompt, harness, verifier, metric, and time. Until recently, there was no single quantitative handbook deriving evaluation design from first principles. | Highlight hero block on `ai-benchmark-book.com` with empirical stats. |
| 0:34–1:28 | Click **Bench Book** in the menu bar to open **Understanding AI Benchmarks**—a free, open-source **14-chapter quantitative monograph** in **English and Simplified Chinese**, with compiled PDFs and zero-dependency Python calculators in `calculations/calc.py` reproducing every table in the book. Read the Table of Contents as a decision tree. Comparing two models? Jump to **Chapter 4** on statistical power—using paired McNemar tests for a **2.7× sample-size speedup** instead of guessing whether +2% is real. Building an LLM judge or formal verifier? Read **Chapter 8**: uncalibrated LLM judges inflate weak models by **+21.9 percentage points**, and agents authoring their own Lean 4 specs omit required clauses on **19.6% to 25.5%** of tasks while proving 100% of their own theorems. Shipping a new benchmark? Run **Chapter 13's 14 release gates** before v1.0. | Scroll 14-chapter TOC (`00`–`13`), pausing on Ch 3, Ch 4, Ch 6, Ch 8, Ch 13; flash `简体中文` toggle and PDF links. |
| 1:28–2:04 | None of this is abstract theory—it is grounded in empirical data from Benchmark Radar and Benchmarks' First Exam. Two numbers should change how every team builds evals: median static benchmark half-life has collapsed **75%, from 15.0 months down to 3.8 months**, and **74.0%** of newly released levelled benchmarks—**90.4%** of catalog benchmarks—still test single-answer L0 to L2 exams, with only **1 of 4,631** levelled records reaching Level 9 or higher. | Open Chapter 3 or Chapter 6 briefly showing equations/tables and `calculations/calc.py`. |
| 2:04–2:30 | The dashboard gives you the live map; **Bench Book** gives you the math to read it without fooling yourself. Click **Bench Book** in the Benchmark Radar menu bar, open Chapter 4 or the Chapter 13 release checklist, and start engineering evaluations that actually survive contact with reality. | End card: `ai-benchmark-book.com` beside `benchmark-radar.org` menu bar. |

---

## Video 12 (`About`): Why Benchmark Radar Refuses to Invent One Magic Score (And Who Trusts It Because of That)

- **Menu / URL:** `About` — `https://benchmark-radar.org/about/` | **Runtime:** 2:15
- **Audience:** Research directors, enterprise eval leads, open-source contributors, and skeptical visitors evaluating trust and governance.
- **Story Arc:** Hook (0:00–0:10): Before trusting any benchmark site, ask what it does when data is missing → Conflict: Leaderboards fake blanks, silently drop records, or monetize opaque rankings → Demo/Decision: Audit `/about/`—the silence/provenance rule, two separated populations, institutional users, transparent split licensing, and structured GitHub contribution paths → Proof: OpenAI, Anthropic, Google, Meta, Microsoft, NVIDIA, Amazon, IBM, ByteDance, Unitree users; MIT/AGPL-3.0/free research data terms; 461 GitHub stars & 66 forks → CTA: Star the repo and open an issue to add a missing benchmark or model card.
- **Opening Hook Line:** *"Before you trust any AI benchmark website with your research or your product decisions, ask one question: what does it do when the data is missing?"*
- **Closing Line:** *"Read the full contract at benchmark-radar.org/about, star the repository on GitHub, and if you spot a missing benchmark or model card, open an issue and help keep the map honest."*
- **Where to Publish:** YouTube (Playlist #12 — series closer), LinkedIn (institutional/enterprise trust), GitHub README / CONTRIBUTING link, X/Twitter, Bilibili & WeChat Video Account.

| Time | Spoken Script | Screen Action |
| --- | --- | --- |
| 0:00–0:10 | Before you trust any AI benchmark website with your research or your product decisions, ask one question: what does it do when the data is missing? | Open `https://benchmark-radar.org/about/`. |
| 0:10–0:32 | Most leaderboards hate blanks. When a model card omits a protocol or a benchmark lacks a date, they guess, copy from a similar name, silently drop the record, or mash incompatible runs into one sponsored ranking. Serious researchers and engineers cannot build on a black box. | Scroll to `Why it exists` and `The rule the whole project follows`. |
| 0:32–1:20 | Open **About** to audit the entire contract in two minutes. First, **the rule the whole project follows**: *"A number is only worth as much as the document it came from."* Scores stay strictly partitioned by source—never merged across incompatible test setups—and missing fields stay unknown instead of being invented. Second, **what it collects**: two populations kept completely apart—the daily discovery stream across 42 public sources, and the normalized catalog across 8 sources—rebuilt daily. Third, **who uses it**: researchers and eval engineers at OpenAI, Anthropic, Google, Meta, Microsoft, NVIDIA, Amazon, IBM, ByteDance, Unitree, and leading universities already view and use it. | Highlight `Who uses it`, `What it collects`, and `The rule the whole project follows`. |
| 1:20–1:54 | Finally, check the **licensing and contribution paths**—zero ambiguity. The pipeline and CLI are **MIT-licensed**. The web UI is **AGPL-3.0**. The data files are free for research and non-commercial use with a citation to `arXiv:2609.11115`, while bulk commercial redistribution requires a written license. And every link under **Contribute** in the footer opens a structured GitHub form—to submit a benchmark, flag a missed model card, or report a single wrong number. | Scroll to `Who makes it` licensing + footer `Contribute` column + `Star 461` badge. |
| 1:54–2:15 | That is all 12 tabs of Benchmark Radar—built in the open, updated daily, and auditable down to the last citation. Read the full contract at benchmark-radar.org/about, star the repository on GitHub, and if you spot a missing benchmark or model card, open an issue and help keep the map honest. | Final end card: `benchmark-radar.org/about/`, GitHub Star (`461`), Discord & WeChat links. |

---

## 3. Series Rollout & Execution Checklist

### Recommended 4-Week Publishing Cadence
1. **Week 1 (Hook & Daily Habit):** Video 00 (Opener) → Video 06 (`Saturation`) → Video 01 (`Today`) → Video 04 (`Models`)
2. **Week 2 (Power Workflows):** Video 02 (`CLI`) → Video 07 (`Landscape`) → Video 03 (`Library`)
3. **Week 3 (Insight & Depth):** Video 05 (`Trends`) → Video 11 (`Bench Book`) → Video 10 (`Blog`)
4. **Week 4 (Trust & Community):** Video 08 (`Cite`) → Video 09 (`Talks`) → Video 12 (`About`)

### Production Tracker
- [ ] **Video 00** — Main Series Opener (`https://benchmark-radar.org/`) — 2:30
- [ ] **Video 01** — `Today` (`https://benchmark-radar.org/`) — 2:20
- [ ] **Video 02** — `CLI` (`https://benchmark-radar.org/cli/`) — 2:20
- [ ] **Video 03** — `Library` (`https://benchmark-radar.org/library/`) — 2:20
- [ ] **Video 04** — `Models` (`https://benchmark-radar.org/models/`) — 2:20
- [ ] **Video 05** — `Trends` (`https://benchmark-radar.org/trends/`) — 2:20
- [ ] **Video 06** — `Saturation` (`https://benchmark-radar.org/saturation/`) — 2:25
- [ ] **Video 07** — `Landscape` (`https://benchmark-radar.org/leaderboard/`) — 2:30
- [ ] **Video 08** — `Cite` (`https://benchmark-radar.org/cite/`) — 2:15
- [ ] **Video 09** — `Talks` (`https://benchmark-radar.org/talks/`) — 2:15
- [ ] **Video 10** — `Blog` (`https://benchmark-radar.org/blog/`) — 2:20
- [ ] **Video 11** — `Bench Book` (`https://ai-benchmark-book.com/`) — 2:30
- [ ] **Video 12** — `About` (`https://benchmark-radar.org/about/`) — 2:15
