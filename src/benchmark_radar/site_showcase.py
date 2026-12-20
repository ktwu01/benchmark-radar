"""The /showcase/ page: verifiable agent environments for scientific code (#1513, #1523).

A buyer who hears "we build benchmarks" asks three questions: so what, why
buy from you, and why is this related to me. The page answers them in that
order: the buyer's bottleneck and the strongest proof first, then the offer and
its task package spec, then one real task to inspect, then the domains and the
track record behind them. Contributor credits sit in fine print at the bottom.

It is written the way /about/ and /talks/ are: the masthead and footer come
from ``site/index.html`` through the shared chrome extractor, so a nav change
reaches it. The body layout is its own (``site/assets/showcase.css``).

Rules that shape the content, each with a named harm:

* Every figure carries a source link. A figure nobody can trace is a claim a
  buyer can check and find unsupported.
* The page names no client and no collaboration it does not have. An invented
  logo or partnership is false, and one false line discredits the rest.
* The readers strip says what the README says: researchers at these
  institutions viewed or used Benchmark Radar. Calling them clients, partners
  or the team is a claim nobody here can back.
* The page is not listed in the nav, the sitemap, or the catalog search. It is
  about the maintainer's own work, and the catalog ranks nothing by it.

The Radar figures are fetched live in the browser (``site/assets/showcase.js``)
from the same files the dashboard publishes, so they are never typed in here.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import NamedTuple
from urllib.parse import quote

from .blog_shell import chrome_i18n_table, extract_site_chrome, render_page
from .citation import cite_box
from .feed import SITE_URL
from .site_shell import breadcrumb_schema, esc

SHOWCASE_PATH = "/showcase/"
HERO_EYEBROW = "For AI labs building coding agents"
HERO_TITLE = "Private agent tasks for scientific code"
HERO_LEDE = (
    "107 non-public ESM-Bench tasks from real Earth system model commits, licensed as a "
    "private eval. Or commission tasks built from your codebase, each graded by a "
    "deterministic physics verifier."
)
# The byline under the hero: who builds it, with the strongest outside proof.
# Affiliation as printed on the ESM-Bench paper (arXiv:2611.28477).
HERO_BYLINE_NAME = "Built by Koutian Wu, The University of Texas at Austin."
# Benchmark Radar's paper (arXiv:2609.11115) was the most upvoted paper on
# Hugging Face's daily papers page for Sep 14, 2026 (README badge).
HF_POTD_DAY = "https://huggingface.co/papers/date/2026-09-14"
HF_POTD_PAPER = "https://huggingface.co/papers/2609.11115"
SHOWCASE_TITLE = f"{HERO_TITLE} · Benchmark Radar"
SHOWCASE_DESCRIPTION = HERO_LEDE
CONTACT_EMAIL = "k@benchmark-radar.org"


class Fact(NamedTuple):
    figure: str
    label: str
    source: str
    as_of: str


class Record(NamedTuple):
    """One benchmark in the track record strip: what it is and its proof."""

    name: str
    line: str
    fact: Fact
    # (label, href) in display order.
    links: tuple[tuple[str, str], ...]


class Work(NamedTuple):
    """One fine-print credit on another team's benchmark."""

    name: str
    role: str
    scope: str
    # (label, href) in display order.
    links: tuple[tuple[str, str], ...]


class Mail(NamedTuple):
    label: str
    subject: str
    body: str


ESM_PAPER = "https://arxiv.org/abs/2611.28477"
BFE_PAPER = "https://arxiv.org/abs/2612.02337"
NOAHMP_RECORD = "https://zenodo.org/records/24884493"
TBS = "https://github.com/harbor-framework/terminal-bench-science"
TBS_TASKS: tuple[tuple[str, str], ...] = (
    ("#296 Noah-MP state restart", f"{TBS}/pull/296"),
    ("#384 SUMMA runoff accounting", f"{TBS}/pull/384"),
    ("#385 VIC canopy-snow", f"{TBS}/pull/385"),
)
SCIENCEIDE_TASK = "https://github.com/aitofound/ScienceIDE_Env/pull/802"
# Live task packages on the author's fork, each pinned to the commit that was
# submitted to Terminal-Bench Science. Featured areas link here; the upstream
# PR links stay in the fine-print credits.
TASK_FORK = "https://github.com/ktwu01/terminal-bench-science"
VIC_TASK = (
    f"{TASK_FORK}/tree/7886747a5df72b116a6e82dd4e7e10d0a9e33326"
    "/tasks/earth-sciences/geosciences/vic-snow-albedo"
)
NOAH_TASK = (
    f"{TASK_FORK}/tree/db409c5f0283c557f7a09fd52d8840b3bd266d31"
    "/tasks/earth-sciences/atmospheric-sciences/noah-urban-init"
)
SUMMA_TASK = (
    f"{TASK_FORK}/tree/6f2bed88f333551575b7b41fb4569a6a113833e7"
    "/tasks/earth-sciences/geosciences/summa-runoff"
)

LICENSE_MAIL = Mail(
    label="License ESM-Bench",
    subject="ESM-Bench license inquiry",
    body=(
        "Hi Koutian,\n\n"
        "We would like to run the ESM-Bench task suite as a private evaluation.\n\n"
        "Organization / team:\n"
        "Agents or models to evaluate:\n"
        "Use (held-out eval, RL post-training, or both):\n"
        "Timeline:\n\n"
        "Thanks,\n"
    ),
)
PILOT_MAIL = Mail(
    label="Commission tasks",
    subject="Custom task pilot inquiry",
    body=(
        "Hi Koutian,\n\n"
        "We would like to scope a 5-task pilot in our domain.\n\n"
        "Organization / team:\n"
        "Domain and codebase (repo link if public):\n"
        "Failure you want the tasks to catch:\n"
        "Target timeline:\n\n"
        "Thanks,\n"
    ),
)

# (figure, label, source href, source label) under the hero.
PROOF_STRIP: tuple[tuple[str, str, str, str], ...] = (
    (
        "107",
        "non-public ESM-Bench tasks (the paper's first version documented 60)",
        ESM_PAPER,
        "arXiv",
    ),
    (
        "13",
        "seeded scientific defects the sample task's verifier rejects",
        "#grader-qa",
        "See the grader QA",
    ),
    (
        "33",
        "hidden physics tests in the sample task's verifier",
        "#sample-task",
        "See the tests",
    ),
)

# Benchmark Radar's four headline numbers, always shown together. Records and
# stars are refreshed in the browser by showcase.js (records from
# /data/records-badge.json, the README badge's own endpoint; stars from the
# GitHub API, as the masthead does); the values here are the build-time
# fallbacks, so a failed fetch shows a true, slightly older figure, never "n/a".
# Sources is the README's count (17 direct connectors + 24 first-party feeds);
# users is the founder's stated figure.
RADAR_RECORDS_FALLBACK = "74,000+"
RADAR_SOURCES = "41"
RADAR_STARS_FALLBACK = "461"
RADAR_USERS = "400+"
RADAR_ASOF_FALLBACK = "Dec 20, 2026"

# (heading, body) for the three reasons public benchmarks fail a buyer.
PROBLEMS: tuple[tuple[str, str], ...] = (
    (
        "Saturated",
        "Most benchmarks test what is already known. Frontier scores bunch at the top, "
        "and the benchmark stops telling one agent from the next.",
    ),
    (
        "Leaked",
        "A public task is one crawl away from training data. Once it is there, a high "
        "score measures recall, and you can no longer tell recall from skill.",
    ),
    (
        "Graded on syntax",
        "Most coding checks ask whether the code builds and the unit tests pass. A model "
        "can do both and still create water or energy out of nothing. In scientific code, "
        "that answer is wrong.",
    ),
)

# (title, body) of the two ways to buy, each with its mail template.
TRACKS: tuple[tuple[str, str, str, Mail], ...] = (
    (
        "Off the shelf",
        "License ESM-Bench task records",
        "107 task records from real developer commits in Earth system models, including "
        "Noah-MP, CLM5 and MOM6. Each record has a scientific objective, the parent-commit "
        "source, a reference diff and prompt variants. The task records are not publicly "
        "distributed; the license is non-exclusive.",
        LICENSE_MAIL,
    ),
    (
        "Built for you",
        "Commission tasks in your domain",
        "Point at your scientific or engineering codebase and the failure you care about. "
        "You get tasks built from your code, with verifiers that check the domain result, "
        "delivered privately.",
        PILOT_MAIL,
    ),
)

# (part, heading, body) of the task package spec.
SPEC: tuple[tuple[str, str, str], ...] = (
    (
        "Format",
        "Dockerized, Harbor-compatible",
        "Each commissioned task pins a repository commit, ships an instruction.md, and "
        "runs a deterministic pytest verifier that returns a binary or continuous reward. "
        "Use it as an eval or as an RL environment.",
    ),
    (
        "Difficulty",
        "Target: 20-50% pass@1",
        "We aim each commissioned task at 20-50% pass@1 for current frontier agents and "
        "compare against human expert baselines, so the tasks separate agents instead of "
        "failing all of them.",
    ),
    (
        "Contamination and IP",
        "Private and yours",
        "Commissioned tasks are built on fresh commits or held-out regimes, delivered "
        "privately, with full IP transfer under NDA.",
    ),
    (
        "Pilot",
        "5 tasks in 2 weeks",
        "Start with 5 custom tasks delivered in 2 weeks. Scale to a 30-60 task suite once "
        "they meet the bar.",
    ),
)

# (domain, codebases, proof links). Every domain links to a task or paper.
DOMAINS: tuple[tuple[str, str, tuple[tuple[str, str], ...]], ...] = (
    (
        "Land surface and snow physics",
        "Noah-MP, VIC",
        (
            ("Noah-MP-bench", NOAHMP_RECORD),
            ("VIC canopy-snow sample task", VIC_TASK),
            ("Noah-MP restart task", NOAH_TASK),
        ),
    ),
    (
        "Hydrology and runoff",
        "SUMMA, ParFlow",
        (("ESM-Bench paper", ESM_PAPER), ("SUMMA runoff task", SUMMA_TASK)),
    ),
    (
        "Climate and ocean models",
        "CLM5, MOM6",
        (("ESM-Bench paper", ESM_PAPER),),
    ),
    (
        "Benchmark auditing",
        "Saturation, contamination, frontier difficulty",
        (("Benchmarks' First Exam", BFE_PAPER), ("Benchmark Radar", "/")),
    ),
)

TRACK_RECORD: tuple[Record, ...] = (
    Record(
        name="ESM-Bench",
        line="Can an agent change an Earth system model without breaking its physics?",
        fact=Fact(
            "107",
            "developer-commit task records",
            ESM_PAPER,
            "arXiv, Nov 2026",
        ),
        links=(("Paper", ESM_PAPER),),
    ),
    Record(
        name="Benchmarks' First Exam",
        line="Which public benchmarks are still hard for frontier models, and which are "
        "already solved?",
        fact=Fact("33,735", "benchmark records sorted by difficulty", BFE_PAPER, "arXiv, Dec 2026"),
        links=(
            ("Paper", BFE_PAPER),
            ("Interactive site", "https://benchmarkfirstexam.com/"),
        ),
    ),
    Record(
        name="Noah-MP-bench",
        line="Land surface model changes scored by controlled numerical experiments.",
        fact=Fact("7", "physics-scored tasks", NOAHMP_RECORD, "Zenodo, Dec 2026"),
        links=(("Report", NOAHMP_RECORD),),
    ),
)

# A footnote to the track record. It names the workshop, never the main track.
PEER_REVIEW_LABEL = "Peer-reviewed"
PEER_REVIEW_TEXT = (
    "Presented at NeurIPS 2026, AI-Native Academia Workshop: What Git Does Not Record."
)

# Where Benchmark Radar's readers work: the README's institutions whose
# researchers viewed or used the catalog (README.md, assets/researchers.svg).
# It is a readership claim, so the label says exactly that and nothing about
# clients or the team. (logo file, name) in the strip order of
# scripts/build_researchers_svg.py. write_showcase publishes the logos from
# assets/researchers-logos/ next to the page.
READERS_LABEL = "Viewed or used by researchers from"
READERS_LOGO_DIR = Path(__file__).resolve().parents[2] / "assets" / "researchers-logos"
# Showcase-only crops of an official logo, published in place of the original.
# hunyuan.svg keeps the Hunyuan icon and the 混元 glyphs and drops 腾讯, so the
# wall features Hunyuan without naming its parent company. The README strip
# keeps the full official wordmark.
SHOWCASE_LOGO_DIR = READERS_LOGO_DIR.parent / "showcase-logos"
SHOWCASE_LOGO_CROPS: frozenset[str] = frozenset({"hunyuan.svg"})
READERS: tuple[tuple[str, str], ...] = (
    ("openai.svg", "OpenAI"),
    ("anthropic.svg", "Anthropic"),
    ("google.svg", "Google"),
    ("microsoft.svg", "Microsoft"),
    ("meta.svg", "Meta"),
    ("amazon.svg", "Amazon"),
    ("ibm.svg", "IBM"),
    ("tesla.svg", "Tesla"),
    ("nvidia.svg", "NVIDIA"),
    ("fda.svg", "U.S. FDA"),
    ("boeing.svg", "Boeing"),
    ("cohere-labs.svg", "Cohere Labs"),
    ("llamaindex.svg", "LlamaIndex"),
    ("naver.svg", "NAVER Cloud"),
    ("cmu.svg", "Carnegie Mellon"),
    ("harvard.svg", "Harvard"),
    ("mit.svg", "MIT"),
    ("yale.svg", "Yale"),
    ("berkeley.svg", "UC Berkeley"),
    ("ucla.svg", "UCLA"),
    ("ucsd.svg", "UC San Diego"),
    ("nyu.svg", "NYU"),
    ("umich.svg", "University of Michigan"),
    ("gatech.svg", "Georgia Tech"),
    ("uw.svg", "University of Washington"),
    ("usc.svg", "USC"),
    ("imperial.svg", "Imperial College London"),
    ("kit.svg", "KIT"),
    ("mittwald.svg", "mittwald"),
    ("hebrew-university.svg", "Hebrew University of Jerusalem"),
    ("rise.svg", "RISE"),
    ("york.svg", "York"),
    ("mbzuai.png", "MBZUAI"),
    ("nus.svg", "NUS"),
    ("ntu.svg", "NTU Singapore"),
    ("utokyo.svg", "University of Tokyo"),
    ("auckland.svg", "Auckland"),
    ("xtracta.svg", "Xtracta"),
    ("unitree.svg", "Unitree"),
    ("snu.svg", "Seoul National University"),
    ("kaist.svg", "KAIST"),
    ("postech.svg", "POSTECH"),
    ("chungnam.png", "Chungnam National University"),
    ("alibaba.svg", "Alibaba"),
    ("hunyuan.svg", "Hunyuan"),
    ("bytedance.svg", "ByteDance"),
    ("antgroup.png", "Ant Group"),
    ("zai.svg", "Z.ai"),
    ("moonshot.svg", "Moonshot AI"),
    ("pjlab.png", "Shanghai AI Laboratory"),
    ("stepfun.png", "StepFun"),
    ("kuaishou.png", "Kuaishou"),
    ("zhihu.svg", "Zhihu"),
    ("tsinghua.svg", "Tsinghua"),
    ("pku.svg", "Peking University"),
    ("sjtu.png", "SJTU"),
    ("fudan.svg", "Fudan"),
    ("ustc.svg", "USTC"),
    ("hkust.png", "HKUST"),
)
READERS_URL = SHOWCASE_PATH + "logos/"
# One logo per institution: a product or cloud brand folds into its parent.
# (merged logo, merged name, kept parent name)
READERS_MERGED: tuple[tuple[str, str, str], ...] = (
    ("aws.svg", "AWS", "Amazon"),
    ("tencent.svg", "Tencent", "Hunyuan"),
    ("qwen.svg", "Qwen", "Alibaba"),
)
# Wall names that the README strip spells out in full. The showcase features
# Hunyuan without naming its parent company.
READERS_README_NAMES: dict[str, str] = {"Hunyuan": "Tencent Hunyuan"}

# The grader QA spec for the sample task: what the verifier is checked
# against before anyone trusts its reward. Each line is from the task's
# verification_explanation (task.toml) or the benchmark CI's validation and
# trial analysis on the submission. The randomized contract sweep is left out:
# it resamples the cell configuration every step, so it is not offered as
# evidence here.
GRADER_QA: tuple[tuple[str, str], ...] = (
    (
        "Deterministic and all or nothing",
        "Two deliverables: 46 constants read from the pinned VIC source, checked exactly, "
        "and the submitted C file, compiled and run unprivileged against 33 hidden tests. "
        "One failing test scores 0.",
    ),
    (
        "Reference passes, empty submission fails",
        "The reference solution passes every test, and submitting nothing fails.",
    ),
    (
        "Correct alternatives pass",
        "Two independently written canopy-memory closures pass every test, so the "
        "grader rewards correct physics, not one way of writing it.",
    ),
    (
        "Seeded defects fail",
        "Thirteen targeted scientific defects are rejected, from a dropped refreeze to "
        "averaging independent per-site fits.",
    ),
    (
        "Physics ledgers, not string matching",
        "Water and energy ledgers are rebuilt independently from the reported "
        "diagnostics, to absolute tolerances as tight as 2e-9.",
    ),
    (
        "Hard to game",
        "Compilation and execution run unprivileged, which closes a route where "
        "adversarial C could embed hidden test files with the assembler's .incbin "
        "directive. Reward-hacking review of agent trials: pass.",
    ),
)
GRADER_QA_LINKS: tuple[tuple[str, str], ...] = (
    ("verification_explanation (task.toml)", "TASK_TOML"),
    ("13 seeded defects", "MUTANTS"),
    ("Accepted alternatives", "VARIANTS"),
)

# Evaluation experience behind the offer. The buyer-side line names Hunyuan,
# not its parent company.
EXPERIENCE: tuple[tuple[str, str, str], ...] = (
    (
        "Buyer side",
        "Offered a Hunyuan AI for Science data and evaluation internship through "
        "Qingyun Talent. As an independent collaborator with the Hunyuan team, I "
        "checked vendor data samples against STEM quality requirements and built a "
        "reusable pipeline for those evaluations.",
        "",
    ),
    (
        "Agent evaluation",
        "As an AI intern at 19Pine.AI, built an agent evaluation prototype with "
        "rule-based and LLM-as-judge rubrics, and later merged a 7,000+ line evaluation "
        "suite with a deterministic validation harness into its ikp repository.",
        "https://github.com/19PINE-AI/ikp/pull/4",
    ),
)

FINE_PRINT: tuple[Work, ...] = (
    Work(
        name="ESM-Bench, Benchmarks' First Exam, Noah-MP-bench",
        role="Authorship",
        scope=(
            "First and corresponding author of ESM-Bench, first author of Benchmarks' "
            "First Exam, sole author of Noah-MP-bench."
        ),
        links=(("ESM-Bench", ESM_PAPER), ("BFE", BFE_PAPER), ("Noah-MP-bench", NOAHMP_RECORD)),
    ),
    Work(
        name="Terminal-Bench Science",
        role="Task author",
        scope=(
            "Authored for Terminal-Bench Science: three geoscience tasks in Harbor's task "
            "format (Noah-MP state restart, SUMMA runoff accounting, VIC canopy-snow)."
        ),
        links=TBS_TASKS,
    ),
    Work(
        name="ScienceIDE",
        role="Co-author",
        scope="Fifth of 63 authors. Wrote the merged CaMa-Flood routing task (PR #802).",
        links=(
            ("Paper", "https://arxiv.org/abs/2609.19134"),
            ("PR #802", SCIENCEIDE_TASK),
        ),
    ),
    Work(
        name="Harbor",
        role="Design proposal",
        scope="Opened a design discussion on provenance-aware decision events for ATIF.",
        links=(("Issue #2343", "https://github.com/harbor-framework/harbor/issues/2343"),),
    ),
    Work(
        name="ASI-Bench",
        role="Contributor",
        scope="Listed as a contributor, a task contributor and a human reviewer (Appendix B).",
        links=(("Paper", "https://arxiv.org/abs/2608.17271"),),
    ),
    Work(
        name="ResearchClawBench",
        role="Contributor",
        scope="Listed as a contributor (Appendix A).",
        links=(("Paper", "https://arxiv.org/abs/2606.07591"),),
    ),
    Work(
        name="MatrAIx",
        role="Contributor",
        scope="11th listed author of 93, in the contributor group.",
        links=(("Paper", "https://arxiv.org/abs/2608.04205"),),
    ),
)

# The sample task. ESM-Bench's tasks stay private. The closest public task
# Koutian Wu wrote is the VIC canopy-snow task authored for Terminal-Bench
# Science, which has all four parts in the open: statement, deliverable,
# verifier, and agent trials. Every quote is from the pinned commit below, on
# the author's fork where the package stays live.
SAMPLE_SHA = "7886747a5df72b116a6e82dd4e7e10d0a9e33326"
SAMPLE_DIR = VIC_TASK.replace("/tree/", "/blob/")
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
        assert _number(row, "water_residual") == _absolute_approx(0.0, abs=ABS_TOL)

    assert _number(observed_rows[1], "intercepted_snow") > 0.0
    assert _number(observed_rows[5], "unloaded_snow") > 0.0
    assert any(_number(row, "intercepted_rain") > ABS_TOL
               for row in observed_rows)"""
SAMPLE_ENERGY_ASSERTION = """\
def test_surface_energy_ledger_and_prognostic_temperatures_close(observed_rows):
    for _, _, previous, row in _prior_rows(observed_rows):
        error = _surface_energy_ledger(previous, row)
        assert error == _absolute_approx(0.0, abs=2.0e-7)
        assert _number(row, "energy_residual") == _absolute_approx(
            error, abs=2.0e-7
        )
        for store, cold, temperature in (
            ("ground_ice", "cold_content", "ground_surface_temp"),
            ("canopy_ice", "canopy_cold_content", "canopy_surface_temp"),
        ):
            ice = _number(row, store)
            expected = 0.0 if ice <= ABS_TOL else _number(row, cold) / (2.1 * ice)
            assert _number(row, temperature) == _absolute_approx(
                expected, abs=2.0e-7
            )"""
# The 33 test names in tests/test_snow_energy.py at SAMPLE_SHA, in file order.
SAMPLE_TESTS: tuple[str, ...] = (
    "test_regionalized_inverse_calibration_transfers_to_unobserved_cell",
    "test_submitted_source_compiles_strictly",
    "test_initializer_produces_the_valid_empty_state",
    "test_public_step_rejects_invalid_categories_atomically",
    "test_restart_v2_round_trip_and_rejection_are_atomic",
    "test_finite_derived_overflow_is_rejected_atomically",
    "test_driver_rejects_non_boolean_categories_before_cast",
    "test_water_ledger_and_canopy_transfers_close",
    "test_transfer_subledgers_reject_inconsistent_diagnostics",
    "test_surface_energy_ledger_and_prognostic_temperatures_close",
    "test_reported_net_energy_reconstructs_from_meteorology",
    "test_warm_humid_radiative_forcing_increases_energy_and_melt",
    "test_retained_ground_liquid_refreezes_under_cold_dry_forcing",
    "test_radiation_ledger_preserves_each_channel_and_canopy_exposure",
    "test_shortwave_uses_pre_phase_snow_exposure",
    "test_canopy_memory_is_behavioral_bounded_and_restart_continuous",
    "test_permuting_cell_execution_only_permutes_complete_outputs",
    "test_duplicate_cells_match_separate_and_interleaved_execution",
    "test_zero_vegetation_is_a_ground_only_limit",
    "test_more_canopy_snow_changes_exposure_and_below_canopy_radiation",
    "test_mild_subfreezing_canopy_intercepts_more_than_very_cold",
    "test_static_optical_configuration_has_directional_effects",
    "test_canopy_storage_and_unloading_parameters_have_directional_effects",
    "test_elapsed_age_refresh_and_timestep_subdivision",
    "test_contract_invariants_hold_across_a_randomised_input_sweep",
    "test_trace_band_refreshes_age_but_leaves_the_regime_set",
    "test_fresh_sky_snow_brightens_relative_to_an_aged_pack",
    "test_interception_refreshes_canopy_memory_not_ground_age",
    "test_wind_threshold_controls_unloading_and_destination_store",
    "test_melting_is_seasonal_persistent_state_not_instantaneous_melt",
    "test_melting_clear_uses_strict_vic_trace_threshold",
    "test_outputs_are_finite_bounded_and_nonnegative",
    "test_pinned_vic_provenance_is_reported_exactly",
)


def _ext(href: str) -> str:
    return "" if href.startswith(("/", "#")) else ' rel="noopener"'


def _a(label: str, href: str, cls: str = "") -> str:
    klass = f' class="{cls}"' if cls else ""
    return f'<a{klass} href="{esc(href)}"{_ext(href)}>{esc(label)}</a>'


def _code_inline(text: str) -> str:
    """Escape text and turn `backtick` spans into <code>."""
    parts = esc(text).split("`")
    return "".join(f"<code>{part}</code>" if i % 2 else part for i, part in enumerate(parts))


def mailto(mail: Mail) -> str:
    """A mailto link with the subject and body percent-encoded (RFC 6068)."""
    subject = quote(mail.subject, safe="")
    body = quote(mail.body, safe="")
    return f"mailto:{CONTACT_EMAIL}?subject={subject}&body={body}"


def _mail_button(mail: Mail, cls: str = "sc-button") -> str:
    return _a(mail.label, mailto(mail), cls)


def _mail_pair() -> str:
    """Both offers side by side: license as the primary button, pilot as the ghost."""
    return _mail_button(LICENSE_MAIL) + _mail_button(PILOT_MAIL, "sc-button sc-button-ghost")


def _hero() -> str:
    strip = "".join(
        f"<li><strong>{esc(figure)}</strong>{esc(label)}{_a(source_label, href, 'sc-src')}</li>"
        for figure, label, href, source_label in PROOF_STRIP
    )
    return f"""<header class="sc-hero" data-hero>
  <div class="sc-hero-rings" aria-hidden="true"></div>
  <p class="sc-eyebrow">{esc(HERO_EYEBROW)}</p>
  <h1>{esc(HERO_TITLE)}</h1>
  <p class="sc-lede">{esc(HERO_LEDE)}</p>
  <p class="sc-byline">{esc(HERO_BYLINE_NAME)} Author of the
  {_a("Benchmark Radar paper", HF_POTD_PAPER)}, #1 Paper of the Day on
  {_a("Hugging Face", HF_POTD_DAY)} (Sep 14, 2026).</p>
  <p class="sc-hero-cta">{_mail_pair()}
  <a class="sc-hero-jump" href="#sample-task">Inspect a real task</a></p>
  <ul class="sc-hero-strip">{strip}</ul>
</header>"""


def _radar_band() -> str:
    """Benchmark Radar's four headline numbers, shown once, right under the logos.

    showcase.js refreshes records, stars and the date; the build-time values are
    true fallbacks.
    """
    return f"""<section class="sc-radar" aria-label="Benchmark Radar in numbers">
  <p class="sc-radar-lead"><a href="/">Benchmark Radar</a>, the public benchmark index
  I maintain:</p>
  <dl class="sc-radar-nums">
    <div><dt data-live="records-round">{RADAR_RECORDS_FALLBACK}</dt><dd>records collected</dd></div>
    <div><dt>{RADAR_SOURCES}</dt><dd>sources</dd></div>
    <div><dt data-live="stars">{RADAR_STARS_FALLBACK}</dt><dd>GitHub stars</dd></div>
    <div><dt>{RADAR_USERS}</dt><dd>users</dd></div>
  </dl>
  <p class="sc-radar-asof">as of <span data-live="asof-date">{RADAR_ASOF_FALLBACK}</span></p>
</section>"""


def _problem() -> str:
    cards = "".join(
        f'<li class="sc-problem"><h3>{esc(head)}</h3><p>{esc(body)}</p></li>'
        for head, body in PROBLEMS
    )
    return f"""<section class="sc-why" aria-labelledby="why-heading">
  <div class="sc-section-head">
    <p class="sc-eyebrow">The problem</p>
    <h2 id="why-heading">Why public benchmarks fail you</h2>
    <p class="sc-note">Benchmark Radar indexes 4,000+ AI benchmarks. Almost all of them are
    saturated, leaked, or grade syntax instead of domain truth. Few check domain truth,
    such as whether water and energy are conserved.</p>
  </div>
  <ul class="sc-problems">{cards}</ul>
</section>"""


def _offer() -> str:
    tracks = "".join(
        f"""<article class="sc-track">
    <p class="sc-track-kicker">{esc(kicker)}</p>
    <h3>{esc(title)}</h3>
    <p>{esc(body)}</p>
    {_mail_button(mail)}
  </article>"""
        for kicker, title, body, mail in TRACKS
    )
    spec = "".join(
        f'<div class="sc-spec-part"><dt><span>{esc(part)}</span>{esc(head)}</dt>'
        f"<dd>{esc(body)}</dd></div>"
        for part, head, body in SPEC
    )
    return f"""<section class="sc-offer" id="offer" aria-labelledby="offer-heading">
  <div class="sc-section-head">
    <p class="sc-eyebrow">The offer</p>
    <h2 id="offer-heading">Two ways to get private agent tasks</h2>
  </div>
  <div class="sc-tracks">{tracks}</div>
  <h3 class="sc-spec-title">What every commissioned task package contains</h3>
  <dl class="sc-spec">{spec}</dl>
</section>"""


def _sample() -> str:
    duties = "".join(f"<li>{esc(duty)}</li>" for duty in SAMPLE_DUTIES)
    tests = "".join(f"<li><code>{esc(name)}</code></li>" for name in SAMPLE_TESTS)
    return f"""<section class="sc-sample" id="sample-task" aria-labelledby="sample-heading">
  <div class="sc-section-head">
    <p class="sc-eyebrow">Inspect one task, end to end</p>
    <h2 id="sample-heading">The VIC canopy-snow task</h2>
    <p class="sc-note">This public sample task shows how a task package is built. It runs
    on the VIC land-surface model, uses the same task format as commissioned tasks, and
    was authored for Terminal-Bench Science. Every excerpt is quoted from
    <a href="{esc(VIC_TASK)}" rel="noopener">the task package at commit {SAMPLE_SHA[:7]}</a>,
    which you can open and run.</p>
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
      <p class="sc-step-label"><span>3</span>The physics check: 33 hidden tests</p>
      <p>The verifier compiles only the submitted file and runs it on new sites, new weather
      and new restart points. It checks that water and energy are conserved at every step.
      The reward is all or nothing: one failing test scores 0.</p>
      <pre><code>{esc(SAMPLE_CHECK)}</code></pre>
      <p>One of the 33 tests, which checks that no water is created or lost:</p>
      <pre><code>{esc(SAMPLE_ASSERTION)}</code></pre>
      <details class="sc-details">
        <summary>The energy check, verbatim</summary>
        <pre><code>{esc(SAMPLE_ENERGY_ASSERTION)}</code></pre>
      </details>
      <details class="sc-details">
        <summary>All 33 test names</summary>
        <ol class="sc-test-names">{tests}</ol>
      </details>
      <p class="sc-step-foot">
      <a href="{esc(SAMPLE_DIR)}/tests/test.sh" rel="noopener">tests/test.sh</a> ·
      <a href="{esc(SAMPLE_DIR)}/tests/test_snow_energy.py"
      rel="noopener">tests/test_snow_energy.py</a></p>
    </li>
    <li class="sc-step">
      <p class="sc-step-label"><span>4</span>The verifier, tested</p>
      <p>The verifier itself was tested: the reference passes, an empty submission fails,
      two different correct closures pass, and 13 seeded scientific defects are rejected.
      <a href="#grader-qa">See the grader QA</a>.</p>
    </li>
  </ol>
</section>"""


def _grader_qa() -> str:
    links = {
        "TASK_TOML": f"{SAMPLE_DIR}/task.toml",
        "MUTANTS": f"{VIC_TASK}/tests/mutants",
        "VARIANTS": f"{VIC_TASK}/tests/variants",
    }
    items = "".join(
        f'<div class="sc-spec-part"><dt>{esc(head)}</dt><dd>{esc(body)}</dd></div>'
        for head, body in GRADER_QA
    )
    evidence = " · ".join(_a(label, links[key]) for label, key in GRADER_QA_LINKS)
    return f"""<section class="sc-grader" id="grader-qa" aria-labelledby="grader-heading">
  <div class="sc-section-head">
    <p class="sc-eyebrow">Grader QA</p>
    <h2 id="grader-heading">Do you have a grader that can back it up?</h2>
    <p class="sc-note">A reward is only worth paying for if the grader is right, so the grader
    is tested too. The public sample task's verifier was tested against the checks below,
    and every commissioned task gets the same kind of QA.</p>
  </div>
  <dl class="sc-spec sc-grader-spec">{items}</dl>
  <p class="sc-step-foot">Evidence: {evidence}</p>
</section>"""


def _experience() -> str:
    items = "".join(
        f'<li><span class="sc-footnote-label">{esc(label)}</span> {esc(text)}'
        f"{' ' + _a('Merged PR', href) if href else ''}</li>"
        for label, text, href in EXPERIENCE
    )
    return f"""<div class="sc-experience">
    <h3>Who builds it</h3>
    <p>{esc(HERO_BYLINE_NAME)}</p>
    <ul>{items}</ul>
  </div>"""


def _domains() -> str:
    rows = "".join(
        f'<li class="sc-domain"><h3>{esc(domain)}</h3><p>{esc(codebases)}</p>'
        f'<p class="sc-links">{"".join(_a(label, href) for label, href in proof)}</p></li>'
        for domain, codebases, proof in DOMAINS
    )
    return f"""<section class="sc-domains-wrap" aria-labelledby="domains-heading">
  <div class="sc-section-head">
    <p class="sc-eyebrow">Domains and proof</p>
    <h2 id="domains-heading">Where tasks already exist</h2>
    <p class="sc-note">Each domain links to a task or paper you can open. Other scientific
    and engineering codebases are scoped on request, wherever correctness can be checked
    by a deterministic numerical test.</p>
  </div>
  <ul class="sc-domains">{rows}</ul>
</section>"""


def _track_record() -> str:
    items = "".join(
        f"""<li class="sc-record">
    <p class="sc-record-figure"><strong>{esc(rec.fact.figure)}</strong> {esc(rec.fact.label)}</p>
    <h3>{esc(rec.name)}</h3>
    <p>{esc(rec.line)}</p>
    <p class="sc-links">{"".join(_a(label, href) for label, href in rec.links)}</p>
  </li>"""
        for rec in TRACK_RECORD
    )
    return f"""<section class="sc-records-wrap" aria-labelledby="record-heading">
  <div class="sc-section-head">
    <p class="sc-eyebrow">Track record</p>
    <h2 id="record-heading">Benchmarks already shipped</h2>
  </div>
  <ul class="sc-records">{items}</ul>
  <p class="sc-footnote"><span class="sc-footnote-label">{esc(PEER_REVIEW_LABEL)}</span>
  {esc(PEER_REVIEW_TEXT)}</p>
  {_experience()}
</section>"""


def _readers() -> str:
    """A continuous logo marquee, after the CredentialsSection pattern.

    Screen readers read the first copy once (each logo's alt is its name); the
    second copy, which only closes the loop, is aria-hidden. Reduced motion
    drops the copy and wraps the logos in place, and a button pauses the motion
    (WCAG 2.2.2). showcase.js wires the button.
    """

    def logos(*, named: bool) -> str:
        return "".join(
            f'<li><img src="{esc(READERS_URL + file)}" alt="{esc(name) if named else ""}" '
            'height="28" decoding="async"></li>'
            for file, name in READERS
        )

    lists = (
        f'<ul class="sc-readers-list" aria-label="{esc(READERS_LABEL)}">'
        f"{logos(named=True)}</ul>"
        f'<ul class="sc-readers-list" aria-hidden="true">{logos(named=False)}</ul>'
    )
    return f"""<section class="sc-readers" data-readers aria-label="{esc(READERS_LABEL)}">
    <p class="sc-readers-head"><span class="sc-footnote-label">{esc(READERS_LABEL)}</span>
    <button type="button" class="sc-readers-toggle" data-readers-toggle
      aria-pressed="false">Pause</button></p>
    <div class="sc-readers-window"><div class="sc-readers-track">{lists}</div></div>
</section>"""


# What a buyer gets, next to the two asks. Only facts shown elsewhere on the page.
CTA_PROOF: tuple[str, ...] = (
    "107 non-public ESM-Bench task records from real Earth system model commits",
    "Every commissioned task graded by a deterministic pytest verifier",
    "A public sample task you can open, with a 33-test check that water and energy are "
    "conserved and a verifier tested against 13 seeded defects",
    "Built by Koutian Wu, creator of Benchmark Radar, which has 400+ users",
)


def _cta() -> str:
    proof = "".join(f"<li>{esc(item)}</li>" for item in CTA_PROOF)
    return f"""<section class="sc-cta" aria-labelledby="cta-heading" data-cta>
  <div class="sc-cta-copy">
    <h2 id="cta-heading">Find out where your agents break</h2>
    <p>Send a line about your agents and your domain. You will get back either an ESM-Bench
    license proposal or a 5-task pilot plan.</p>
    <p class="sc-cta-buttons">{_mail_pair()}</p>
    <p class="sc-cta-mail">Or write to <a href="mailto:{CONTACT_EMAIL}">{CONTACT_EMAIL}</a></p>
  </div>
  <div class="sc-cta-proof">
    <h3>What you get</h3>
    <ul>{proof}</ul>
  </div>
</section>"""


ABOUT_INTRO = (
    "Koutian Wu builds benchmarks that test AI agents on real scientific work. He spent "
    "two years on the PhD track in Geological Sciences at UT Austin before switching to "
    "the M.A. (finishing December 2026; B.S. in Space Physics, USTC) to take his research "
    "into industry. He is seeking an evaluation-focused research engineering role "
    "starting February 2027."
)
ABOUT_POINTS = (
    "Core author of ScienceIDE, an RL environment for post-training scientific agents. "
    "Submitted nine tasks to Terminal-Bench Science, and co-author of ASI-Bench with three "
    "contributed tasks, both open benchmarks. He also builds private scientific-code agent "
    "tasks in the same distribution, the kind of data labs buy for training and held-out "
    "evaluation.",
    "Co-author of MatrAIx, covered by Forbes and under review at Nature.",
    "Leads Benchmark Radar (benchmark-radar.org), 74,000+ AI benchmark records from 41 "
    "sources, 461 GitHub stars, 400+ users, viewed or used by researchers at OpenAI, "
    "Anthropic, Google, and NVIDIA; Hugging Face #1 Paper of the Day.",
    "ESM-Bench: 60 private agent tasks built from real developer commits across 6 "
    "earth-system model codebases, growing out of his M.A. thesis research on "
    "earth-system modeling.",
)
ABOUT_CONTACT = "ktwu@utexas.edu"


def _about() -> str:
    items = "".join(f"<li>{esc(point)}</li>" for point in ABOUT_POINTS)
    return f"""<section class="sc-about" id="about" aria-labelledby="about-heading">
  <h2 id="about-heading">About Koutian Wu</h2>
  <p>{esc(ABOUT_INTRO)}</p>
  <ul>{items}</ul>
  <p class="sc-about-contact">Contact: <a href="mailto:{ABOUT_CONTACT}">{ABOUT_CONTACT}</a></p>
</section>"""


def _fine_print() -> str:
    rows = "".join(
        f"<li><strong>{esc(work.name)}</strong> · {esc(work.role)}. {esc(work.scope)} "
        f"{' · '.join(_a(label, href) for label, href in work.links)}</li>"
        for work in FINE_PRINT
    )
    return f"""<section class="sc-fine" aria-labelledby="fine-heading">
  <h2 id="fine-heading">Credits</h2>
  <ul>{rows}</ul>
  <p class="sc-neutral">This page shows the maintainer's own work. It is not part of the
  catalog, and Benchmark Radar ranks no benchmark higher because of it.</p>
</section>"""


def _buy_bar() -> str:
    """A compact buy bar, shown by showcase.js once the hero is out of view.

    It is showcase-only (the shared header is untouched), starts hidden so it
    never shows without the script, hides again while the closing CTA is on
    screen, and the page reserves its height at the bottom so it covers nothing.
    """
    return f"""<nav class="sc-buybar" data-buybar hidden aria-label="Buy">
  {_mail_button(LICENSE_MAIL, "sc-button sc-button-small")}
  {_mail_button(PILOT_MAIL, "sc-button sc-button-ghost sc-button-small")}
</nav>"""


SHOWCASE_CITE_LEAD = (
    "Free to quote. If you use a number from this page, cite Benchmark Radar "
    "so readers can check it against the live data."
)


def _cite_box() -> str:
    """The cite box under the hero (#1548).

    The snapshot is the same live slot the numbers band uses, so showcase.js
    moves both dates together.
    """
    return cite_box(
        SHOWCASE_CITE_LEAD,
        RADAR_ASOF_FALLBACK,
        snapshot_html=f'<span data-live="asof-date">{esc(RADAR_ASOF_FALLBACK)}</span>',
    )


def showcase_body() -> str:
    return f"""<div class="sc">
<div class="sc-first">
<div class="sc-top">
{_readers()}
{_radar_band()}
</div>
{_hero()}
{_cite_box()}
</div>

{_offer()}

{_sample()}

{_grader_qa()}

{_problem()}

{_domains()}

{_track_record()}

{_cta()}

{_about()}

{_fine_print()}
{_buy_bar()}
</div>"""


def showcase_page(dashboard_html: str, app_js: str) -> str:
    # No nav entry is marked: the page is reached by link, not from the menu.
    chrome = extract_site_chrome(dashboard_html, active_path=None)
    canonical = SITE_URL + SHOWCASE_PATH
    service = {
        "@context": "https://schema.org",
        "@type": "Service",
        "@id": canonical,
        "name": SHOWCASE_TITLE,
        "url": canonical,
        "description": SHOWCASE_DESCRIPTION,
        "serviceType": "AI agent evaluation and RL environments for scientific code",
        "provider": {"@type": "Person", "name": "Koutian Wu", "email": CONTACT_EMAIL},
        "offers": [
            {"@type": "Offer", "name": "ESM-Bench private evaluation license"},
            {"@type": "Offer", "name": "Custom scientific-code task pilot (5 tasks)"},
        ],
    }
    return render_page(
        title=SHOWCASE_TITLE,
        description=SHOWCASE_DESCRIPTION,
        canonical=canonical,
        body=showcase_body(),
        chrome=chrome,
        chrome_i18n=chrome_i18n_table(chrome, app_js),
        schemas=(
            service,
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
    logos = output.parent / "logos"
    logos.mkdir(exist_ok=True)
    for file, _ in READERS:
        source = SHOWCASE_LOGO_DIR if file in SHOWCASE_LOGO_CROPS else READERS_LOGO_DIR
        shutil.copyfile(source / file, logos / file)
    return output
