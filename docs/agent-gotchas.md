# Agent gotchas

Known traps in this repo. Each entry states the trap and what to do.

## Local verification

- **Prefer GitHub Actions CI on public PRs.** GitHub Actions runs
  [`.github/workflows/ci.yml`](../.github/workflows/ci.yml) on a clean checkout
  for free on public repos. Run targeted checks locally; reserve full
  clean-worktree CI runs for fork PRs without CI runs or for reproducing a
  CI-only failure.
- **Stale artifacts lie both ways.** Gitignored files such as `site/data/radar.json`
  can make a working copy pass a test that CI fails. Stale files can also invent
  failures. Trust only a clean-worktree run of the steps in
  `.github/workflows/ci.yml`.
- **The clean worktree needs its own venv.** Run `python3 -m venv .venv`, then
  `.venv/bin/pip install -e ".[dev]"`, and put `.venv/bin` on `PATH`. The bare
  install omits pytest and Pillow. A global `pipx` install of `benchmark-radar`
  lags the repo and produces false generator failures. Confirm that
  `which benchmark-radar` points into the worktree.
- **A shared venv can import the wrong source.** `pyproject.toml` sets
  `pythonpath = ["src"]`, so run pytest from the worktree root. If the test
  count matches `main` after you added tests, you tested the wrong tree.
- **Tracked generated files need a rebuild.** A score for a new model identity
  changes `site/data/models.json` and `site/data/logo-registry.json`. Rebuild with
  `python scripts/build_logo_registry.py` and commit both files.
- **Local pipeline runs need a token.** Export `GITHUB_TOKEN="$(gh auth token)"`.
  Without it, GitHub search returns HTTP 429 and the run aborts before the
  boilerplate guard executes.

## GitHub and hosting

- **`main` uses a ruleset, not branch protection.** The `main-protect` ruleset
  requires one approval, which the sole maintainer cannot give. A merge shows
  `BLOCKED` with green CI and needs `gh pr merge --admin`. Merge only when the
  user asks.
- **Pages has a 100 GB/month bandwidth cap.** `radar.json` is about 58 MB
  gzipped (324 MB parsed), so it is not on Pages: it ships as `radar.json.gz`
  on the `radar-archive` Release (#1610). A default visit loads `radar-bootstrap.json` (about
  0.8 MB) instead, and the 30, 60 and 90 day Today windows load
  `radar-window-<n>d.json` (7 to 15 MB), which keeps each record once. Keep that
  lazy-load split in `app.js`. Put bulk artifacts on GitHub Releases.
- **Do not run `npx skills add` inside this repo.** It replaces the tracked
  `skills/benchmark-radar/` with a symlink. Test the consumer install from a
  scratch directory.

## Data and literature

- **The CLI cannot find older arXiv papers.** arXiv ingest reads the RSS feed of
  new submissions. An empty CLI result is no evidence that no prior work exists.
  Search arXiv directly for related work. Example: the benchmark plateau paper,
  [arXiv:2602.16763](https://arxiv.org/abs/2602.16763), is absent from the CLI.
- **The KW-Bench L0-L5 classifier is dormant.** Regex rules cannot do the
  semantic judgment the levels need. Issue #153 was closed as not planned.
  `docs/kw-bench-rubric.md` is the rubric source of truth. Do not propose the
  L0-L5 chart again unless a semantic extractor replaces `NullExtractor`.
- **A rate limit must not select content.** A token cap in `briefing.py` once
  dropped 296 of 306 evidence records without a report. If a budget trims
  content, count and publish the trim.

