"""The /showcase/ page: the benchmarks the maintainer has created (issue #1513).

A buyer who hears "we build benchmarks" needs one link that answers three
questions: what was built, what exactly was this person's part, and what does
a real task look like. This page answers them for Koutian Wu's work.

It is written the way /about/ and /talks/ are: the masthead and footer come
from ``site/index.html`` through the shared chrome extractor, so a nav change
reaches it. The body layout is its own (``site/assets/showcase.css``).

Three rules shape the content, each with a named harm:

* Led and contributed work are separate tiers, and every entry states its
  scope in the words of its public record. Calling contributor work "led", or a
  listed contributor a "core author", is a claim a buyer can check and find false.
* Every figure carries its source link and the date of the version it was read
  from. A figure nobody can trace is not shown.
* The page is not listed in the nav, the sitemap, or the catalog search. It is
  about the maintainer's own work, and the catalog ranks nothing by it.

The Radar figures are fetched live in the browser (``site/assets/showcase.js``)
from the same files the dashboard publishes, so they are never typed in here.
"""

from __future__ import annotations

from pathlib import Path
from typing import NamedTuple

from .blog_shell import chrome_i18n_table, extract_site_chrome, render_page
from .feed import SITE_URL
from .site_shell import breadcrumb_schema, esc, website_reference

SHOWCASE_PATH = "/showcase/"
SHOWCASE_TITLE = "Benchmark creation · Koutian Wu"
SHOWCASE_DESCRIPTION = (
    "Benchmarks Koutian Wu designed and led, and the ones he contributed to: Earth system "
    "model coding, scientific agents, and a 13-level map of AI benchmarks. Each with its "
    "scope, sources and a real sample task."
)
CONTACT_EMAIL = "ktwu@utexas.edu"
CONTACT_SUBJECT = "Benchmark creation enquiry"


class Fact(NamedTuple):
    figure: str
    label: str
    source: str
    as_of: str


class Work(NamedTuple):
    name: str
    role: str
    summary: str
    scope: str
    facts: tuple[Fact, ...]
    # (label, href) in display order.
    links: tuple[tuple[str, str], ...]


ESM_PAPER = "https://arxiv.org/abs/2611.28477"
BFE_PAPER = "https://arxiv.org/abs/2612.02337"
NOAHMP_RECORD = "https://zenodo.org/records/24884493"
TBS = "https://github.com/harbor-framework/terminal-bench-science"

LED: tuple[Work, ...] = (
    Work(
        name="ESM-Bench",
        role="Designed and led",
        summary=(
            "Can an AI agent change the code of an Earth system model without breaking "
            "its physics? Each task is a real developer commit from a climate or "
            "hydrology model, posed as a scientific objective."
        ),
        scope=(
            "First and corresponding author. Built the task corpus from six model "
            "repositories: Noah-MP, CLM5, SUMMA, ParFlow, MOM6 and VIC."
        ),
        facts=(
            Fact("60", "developer-commit tasks", ESM_PAPER, "arXiv, Nov 21, 2026"),
            Fact("6", "Earth system model codebases", ESM_PAPER, "arXiv, Nov 21, 2026"),
        ),
        links=(("Paper (arXiv)", ESM_PAPER),),
    ),
    Work(
        name="Benchmarks' First Exam",
        role="Designed and led",
        summary=(
            "A 13-level scale for AI benchmarks, from looking up an answer to predicting "
            "something nobody knows yet. It places every new benchmark Benchmark Radar "
            "found from July to November 2026 on that scale."
        ),
        scope="First author. Designed the scale and ran the census.",
        facts=(
            Fact("33,735", "records placed in the census", BFE_PAPER, "arXiv, Dec 7, 2026"),
            Fact(
                "1 of 4,631",
                "levelled benchmarks asks a question nobody could answer when it was posed",
                BFE_PAPER,
                "arXiv, Dec 7, 2026",
            ),
        ),
        links=(
            ("Paper (arXiv)", BFE_PAPER),
            ("Interactive site", "https://benchmarkfirstexam.com/"),
            ("Code", "https://github.com/ktwu01/benchmark-first-exam"),
        ),
    ),
    Work(
        name="Noah-MP-bench",
        role="Designed and led",
        summary=(
            "Are AI-written changes to a land surface model physically right, not just "
            "compilable? Each task is scored by a controlled numerical experiment that "
            "checks the response, its timing, and conservation."
        ),
        scope="Sole author. Seven tasks covering snow, runoff, crop carbon and urban setup.",
        facts=(
            Fact("7", "physics-scored tasks", NOAHMP_RECORD, "Zenodo, Dec 5, 2026"),
            Fact(
                "14 of 17",
                "scored attempts passed by a coding agent (Codex); all 3 failures on snow drainage",
                NOAHMP_RECORD,
                "Zenodo, Dec 5, 2026",
            ),
        ),
        links=(("Report (Zenodo)", NOAHMP_RECORD),),
    ),
)

CONTRIBUTED: tuple[Work, ...] = (
    Work(
        name="Terminal-Bench Science",
        role="Task author",
        summary="Hard scientific tasks for terminal agents, run in the Harbor framework.",
        scope=(
            "Authored 3 geoscience tasks: Noah-MP state restart, SUMMA runoff accounting, "
            "and VIC snow albedo. All three PRs were closed without merging."
        ),
        facts=(),
        links=(
            ("#296 Noah-MP", f"{TBS}/pull/296"),
            ("#384 SUMMA", f"{TBS}/pull/384"),
            ("#385 VIC", f"{TBS}/pull/385"),
        ),
    ),
    Work(
        name="Harbor",
        role="Design proposal",
        summary="The evaluation framework that runs Terminal-Bench tasks.",
        scope=(
            "Opened a design discussion on provenance-aware decision events for ATIF "
            "(issue #2343, open). The three tasks above are written in Harbor's task format."
        ),
        facts=(),
        links=(("Issue #2343", "https://github.com/harbor-framework/harbor/issues/2343"),),
    ),
    Work(
        name="ScienceIDE",
        role="Co-author",
        summary="Turns scientific codebases into environments that agents can learn in.",
        scope=(
            "Fifth of 63 authors. Wrote the merged CaMa-Flood river and floodplain routing "
            "task (PR #802)."
        ),
        facts=(),
        links=(
            ("Paper (arXiv)", "https://arxiv.org/abs/2609.19134"),
            ("PR #802", "https://github.com/aitofound/ScienceIDE_Env/pull/802"),
        ),
    ),
    Work(
        name="ASI-Bench",
        role="Contributor",
        summary=(
            "60 research projects across 11 domains, with the human guidance withdrawn "
            "step by step."
        ),
        scope=(
            "Listed as a contributor, a task contributor and a human reviewer "
            "(paper, Appendix B)."
        ),
        facts=(),
        links=(
            ("Paper (arXiv)", "https://arxiv.org/abs/2608.17271"),
            ("Site", "https://asibench.apexin.ai/"),
        ),
    ),
    Work(
        name="ResearchClawBench",
        role="Contributor",
        summary="End-to-end autonomous research: 40 tasks from 10 scientific domains.",
        scope="Listed as a contributor (paper, Appendix A).",
        facts=(),
        links=(("Paper (arXiv)", "https://arxiv.org/abs/2606.07591"),),
    ),
)

# The sample task. ESM-Bench's tasks are not public yet: the paper states that
# this version claims no public code or dataset deposit. The closest public task
# Koutian Wu wrote is the VIC canopy-snow task in Terminal-Bench Science PR
# #385, which has all four parts in the open: statement, deliverable, verifier,
# and agent trials. Every quote is from the pinned head commit below.
SAMPLE_SHA = "7886747a5df72b116a6e82dd4e7e10d0a9e33326"
SAMPLE_DIR = f"{TBS}/blob/{SAMPLE_SHA}/tasks/earth-sciences/geosciences/vic-snow-albedo"
SAMPLE_PR = f"{TBS}/pull/385"
SAMPLE_TRIALS = f"{SAMPLE_PR}#issuecomment-5261520367"
SAMPLE_STATEMENT = (
    "Reconstruct and calibrate the reduced VIC canopy-snow timestep in "
    "`/workspace/vic_snow/src/snow_energy.c`, which is the required deliverable. "
    "Keep the public structs and function signatures in "
    "`/workspace/vic_snow/src/snow_energy.h` unchanged, and keep the project "
    "building under the strict C11 flags in `/workspace/vic_snow/Makefile`."
)
SAMPLE_DUTIES: tuple[str, ...] = (
    "Write a C11 snow model for one grid cell that keeps its state from one time "
    "step to the next and survives a restart.",
    "Solve the coupled canopy and ground energy balance, and close the water and "
    "energy budgets from one step to the next.",
    "Calibrate shared canopy parameters across several sites, then forecast a "
    "held-out period and a site with no observations.",
    "Report 46 constants read from the pinned VIC source, graded exactly: "
    "“a value that is close is wrong.”",
)
SAMPLE_CHECK = """\
if python -m pytest --ctrf /logs/verifier/ctrf.json /tests/test_snow_energy.py -rA; then
  echo 1 > /logs/verifier/reward.txt
else
  echo 0 > /logs/verifier/reward.txt
  exit 1
fi"""
SAMPLE_ASSERTION = """\
def test_water_ledger_and_canopy_transfers_close(observed_rows):
    for _, met, previous, row in _prior_rows(observed_rows):
        for error in _water_ledger(previous, row, met):
            assert error == _absolute_approx(0.0, abs=ABS_TOL)
        for error in _transfer_subledgers(previous, row):
            assert error == _absolute_approx(0.0, abs=ABS_TOL)
        assert _number(row, "water_residual") == _absolute_approx(0.0, abs=ABS_TOL)"""
# (agent, model, trial 1, trial 2) from the bot comment of Aug 12, 2026.
SAMPLE_TRIALS_TABLE: tuple[tuple[str, str, str, str], ...] = (
    ("Claude Code", "claude-opus-5", "pass · 76 min", "fail · 81 min"),
    ("Codex", "gpt-5.6-sol", "pass · 23 min", "fail · 28 min"),
)


def _ext(href: str) -> str:
    return "" if href.startswith("/") else ' rel="noopener"'


def _code_inline(text: str) -> str:
    """Escape text and turn `backtick` spans into <code>."""
    parts = esc(text).split("`")
    return "".join(f"<code>{part}</code>" if i % 2 else part for i, part in enumerate(parts))


def _fact(fact: Fact) -> str:
    return (
        f'<div class="sc-fact"><dt>{esc(fact.figure)}</dt>'
        f"<dd>{esc(fact.label)}"
        f'<a class="sc-src" href="{esc(fact.source)}" rel="noopener">{esc(fact.as_of)}</a>'
        "</dd></div>"
    )


def _links(work: Work) -> str:
    return "".join(
        f'<a href="{esc(href)}"{_ext(href)}>{esc(label)}</a>' for label, href in work.links
    )


def _led_card(index: int, work: Work) -> str:
    facts = "".join(_fact(fact) for fact in work.facts)
    return f"""<article class="sc-led-card">
  <div class="sc-led-index" aria-hidden="true">{index:02d}</div>
  <div class="sc-led-body">
    <p class="sc-role sc-role-lead">{esc(work.role)}</p>
    <h3>{esc(work.name)}</h3>
    <p class="sc-summary">{esc(work.summary)}</p>
    <dl class="sc-facts">{facts}</dl>
    <p class="sc-scope"><span>Scope</span> {esc(work.scope)}</p>
    <p class="sc-links">{_links(work)}</p>
  </div>
</article>"""


def _contrib_row(work: Work) -> str:
    return f"""<li class="sc-contrib">
  <div class="sc-contrib-head"><h3>{esc(work.name)}</h3>
  <span class="sc-role">{esc(work.role)}</span></div>
  <p class="sc-summary">{esc(work.summary)}</p>
  <p class="sc-scope"><span>Scope</span> {esc(work.scope)}</p>
  <p class="sc-links">{_links(work)}</p>
</li>"""


def _trial_cell(outcome: str) -> str:
    kind = "sc-pass" if outcome.startswith("pass") else "sc-fail"
    return f'<td class="{kind}">{esc(outcome)}</td>'


def _sample() -> str:
    duties = "".join(f"<li>{esc(duty)}</li>" for duty in SAMPLE_DUTIES)
    trials = "".join(
        f'<tr><th scope="row">{esc(agent)} <span>{esc(model)}</span></th>'
        f"{_trial_cell(one)}{_trial_cell(two)}</tr>"
        for agent, model, one, two in SAMPLE_TRIALS_TABLE
    )
    return f"""<section class="sc-sample" id="sample-task" aria-labelledby="sample-heading">
  <div class="sc-section-head">
    <p class="sc-eyebrow">One task, end to end</p>
    <h2 id="sample-heading">VIC snow under a forest canopy</h2>
    <p class="sc-note">ESM-Bench tasks are not public yet; its paper makes no public code or
    data deposit. This is the closest public equivalent: a task Koutian Wu wrote on the same
    VIC model for <a href="{esc(SAMPLE_PR)}" rel="noopener">Terminal-Bench Science (PR #385)</a>.
    Every excerpt below is quoted from <a href="{esc(SAMPLE_DIR)}" rel="noopener">the task
    files at commit {SAMPLE_SHA[:7]}</a>.</p>
  </div>
  <ol class="sc-steps">
    <li class="sc-step">
      <p class="sc-step-label"><span>1</span>The task statement</p>
      <blockquote>{_code_inline(SAMPLE_STATEMENT)}</blockquote>
      <p class="sc-step-foot">
      <a href="{esc(SAMPLE_DIR)}/instruction.md" rel="noopener">instruction.md</a>
      · 2-hour agent limit · expert estimate 14 hours</p>
    </li>
    <li class="sc-step">
      <p class="sc-step-label"><span>2</span>What the agent must do</p>
      <ul class="sc-duties">{duties}</ul>
    </li>
    <li class="sc-step">
      <p class="sc-step-label"><span>3</span>The check</p>
      <p>A hidden test suite compiles only the submitted file and runs it on new sites, new
      weather and new restart points. The reward is all or nothing: one failing test scores 0.</p>
      <pre><code>{esc(SAMPLE_CHECK)}</code></pre>
      <p>One of its 33 tests, which checks that no water is created or lost:</p>
      <pre><code>{esc(SAMPLE_ASSERTION)}</code></pre>
      <p class="sc-step-foot">
      <a href="{esc(SAMPLE_DIR)}/tests/test.sh" rel="noopener">tests/test.sh</a> ·
      <a href="{esc(SAMPLE_DIR)}/tests/test_snow_energy.py"
      rel="noopener">tests/test_snow_energy.py</a></p>
    </li>
    <li class="sc-step">
      <p class="sc-step-label"><span>4</span>The result</p>
      <p class="sc-result"><strong>2 of 4</strong> frontier agent runs passed.</p>
      <table class="sc-trials">
        <thead><tr><th scope="col">Agent</th><th scope="col">Run 1</th>
        <th scope="col">Run 2</th></tr></thead>
        <tbody>{trials}</tbody>
      </table>
      <p>The failing Codex run passed 32 of 33 tests. It missed only the randomized contract
      sweep, accepting 91.7% of valid inputs where 95% was required.</p>
      <p class="sc-step-foot"><a href="{esc(SAMPLE_TRIALS)}" rel="noopener">Trial results</a>,
      run by the benchmark's CI on Aug 12, 2026</p>
    </li>
  </ol>
</section>"""


def _live_band() -> str:
    """The Radar's own figures, filled in by showcase.js from the published data files."""
    return """<section class="sc-live" aria-labelledby="live-heading">
  <div class="sc-live-copy">
    <p class="sc-eyebrow">The radar behind the census</p>
    <h2 id="live-heading">Benchmark Radar, read live</h2>
    <p>Benchmarks' First Exam was built on Benchmark Radar, the open benchmark catalog this
    site runs. These figures load from the files the site publishes today.</p>
  </div>
  <dl class="sc-live-grid">
    <div><dt data-live="benchmarks">…</dt><dd>benchmarks in the catalog
      <a class="sc-src" href="/data/cli/manifest.json">manifest.json</a></dd></div>
    <div><dt data-live="artifacts">…</dt><dd>papers, repos and datasets discovered
      <a class="sc-src" href="/data/radar-bootstrap.json">radar-bootstrap.json</a></dd></div>
    <div><dt data-live="days">…</dt><dd>daily snapshots
      <a class="sc-src" href="/data/cli/manifest.json">manifest.json</a></dd></div>
  </dl>
  <p class="sc-asof">As of <span data-live="asof">loading</span></p>
</section>"""


def _mailto() -> str:
    return f"mailto:{CONTACT_EMAIL}?subject={CONTACT_SUBJECT.replace(' ', '%20')}"


def showcase_body() -> str:
    led = "".join(_led_card(i, work) for i, work in enumerate(LED, start=1))
    contributed = "".join(_contrib_row(work) for work in CONTRIBUTED)
    return f"""<div class="sc">
<header class="sc-hero">
  <div class="sc-hero-rings" aria-hidden="true"></div>
  <p class="sc-eyebrow">Benchmark creation · Koutian Wu</p>
  <h1>Benchmarks that check the physics, not just the code</h1>
  <p class="sc-lede">I design evaluation tasks from real scientific software: climate,
  hydrology and land surface models. Each task is graded by a test of whether the result is
  physically right, not just by whether it compiles.</p>
  <p class="sc-hero-cta"><a class="sc-button" href="{esc(_mailto())}">Email {esc(CONTACT_EMAIL)}</a>
  <a class="sc-hero-jump" href="#sample-task">See a real task</a></p>
  <ul class="sc-hero-strip">
    <li><strong>3</strong> benchmarks designed and led</li>
    <li><strong>60</strong> ESM-Bench tasks from 6 model codebases</li>
    <li><strong>33,735</strong> records placed on the BFE scale</li>
  </ul>
</header>

<section class="sc-tier" aria-labelledby="led-heading">
  <div class="sc-section-head">
    <p class="sc-eyebrow">Tier 1</p>
    <h2 id="led-heading">Designed and led</h2>
    <p class="sc-note">Koutian Wu defined the question, built the tasks and wrote the paper.</p>
  </div>
  <div class="sc-led">{led}</div>
</section>

{_sample()}

<section class="sc-tier sc-tier-contrib" aria-labelledby="contrib-heading">
  <div class="sc-section-head">
    <p class="sc-eyebrow">Tier 2</p>
    <h2 id="contrib-heading">Contributed to</h2>
    <p class="sc-note">Other teams' benchmarks. The scope line says exactly what his part was,
    in the words of the public record.</p>
  </div>
  <ul class="sc-contribs">{contributed}</ul>
</section>

{_live_band()}

<section class="sc-cta" aria-labelledby="cta-heading">
  <h2 id="cta-heading">Need a benchmark for your domain?</h2>
  <p>Tell me what your model should be able to do. I will reply with what a task set for it
  would look like.</p>
  <a class="sc-button" href="{esc(_mailto())}">Email {esc(CONTACT_EMAIL)}</a>
  <p class="sc-neutral">This page shows the maintainer's own work. It is not part of the
  catalog, and Benchmark Radar ranks no benchmark higher because of it.</p>
</section>
</div>"""


def showcase_page(dashboard_html: str, app_js: str) -> str:
    # No nav entry is marked: the page is reached by link, not from the menu.
    chrome = extract_site_chrome(dashboard_html, active_path=None)
    canonical = SITE_URL + SHOWCASE_PATH
    page = {
        "@context": "https://schema.org",
        "@type": "ProfilePage",
        "@id": canonical,
        "name": SHOWCASE_TITLE,
        "url": canonical,
        "description": SHOWCASE_DESCRIPTION,
        "inLanguage": ["en"],
        "isPartOf": website_reference(),
        "mainEntity": {"@type": "Person", "name": "Koutian Wu", "email": CONTACT_EMAIL},
    }
    return render_page(
        title=SHOWCASE_TITLE,
        description=SHOWCASE_DESCRIPTION,
        canonical=canonical,
        body=showcase_body(),
        chrome=chrome,
        chrome_i18n=chrome_i18n_table(chrome, app_js),
        schemas=(
            page,
            breadcrumb_schema(
                ("Benchmark Radar", f"{SITE_URL}/"),
                ("Showcase", canonical),
                canonical=canonical,
            ),
        ),
        extra_head=(
            '<link rel="stylesheet" href="/assets/showcase.css">\n'
            '<script src="/assets/showcase.js" defer></script>'
        ),
        view_class="sc-view",
    )


def write_showcase(
    site_dir: Path,
    *,
    dashboard_html: str | None = None,
    app_js: str | None = None,
) -> Path:
    """Write site/showcase/index.html. Not returned to the sitemap on purpose."""
    if dashboard_html is None:
        dashboard_html = (site_dir / "index.html").read_text(encoding="utf-8")
    if app_js is None:
        app_js = (site_dir / "assets" / "app.js").read_text(encoding="utf-8")
    output = site_dir / SHOWCASE_PATH.strip("/") / "index.html"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(showcase_page(dashboard_html, app_js), encoding="utf-8")
    return output
