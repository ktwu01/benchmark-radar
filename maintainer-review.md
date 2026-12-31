# Maintainer review

Answer these questions, in order, before you merge a contributor PR. Stop at the
first "no" and request changes. These checks add to the rules in
[`CONTRIBUTING.md`](CONTRIBUTING.md#1-what-we-merge). They do not replace them.

## Review depth

Read the before and after screenshots (or pasted text for CLI output) and the
issue table in the description before running CI. If you cannot say in one
sentence what a reader sees differently, request changes without running the
six CI steps.

## 1. Did the human contributor answer the two questions?

- The contributor answers the two questions in
  [`CONTRIBUTING.md`](CONTRIBUTING.md#before-you-start-a-pr) themselves.
  Answers written by their agent do not count, even on the contributor's
  instruction.
- For agent-assisted work, check for the `330226 <model-id>` comment.
- Maintainer-authored PRs are exempt. A maintainer may waive the questions for
  a fix the maintainer asked for, such as one that closes a maintainer-filed
  issue. State the waiver and its reason in the merge comment, so it does not
  become a precedent.

## 2. Is this the least resource-intensive way to get the outcome?

Each cost below recurs for every visitor, every CI run, or every day. Name the
cost in numbers. Then check whether an existing file, function, or workflow step
already does the job.

- **Visitor bytes.** Measure each new or changed page and data file, raw and
  gzipped. Prefer a page that reads a file the site already loads, such as
  `/data/benchmark-index.json`. A returning visitor then downloads nothing new
  while that file is unchanged. Pages has a 100 GB/month soft limit; see
  [`docs/agent-gotchas.md`](docs/agent-gotchas.md#github-and-hosting).
- **Stored data.** A new field in a daily snapshot is stored every day, forever.
  See [Technical burden without a real failure](CONTRIBUTING.md#2-what-we-dont-merge).
- **Code to maintain.** A second copy of existing logic, such as a browser copy
  of `QueryService` ranking, must be updated by hand. Reuse the existing code,
  or keep the simpler behavior.
- **CI and workflow steps.** A new CI step runs on every PR push. A new daily-job
  step runs every day. Put site build work in the Pages deploy, which already
  builds the catalog.

A heavier page or a longer menu slows both readers named in
[`AGENTS.md`](AGENTS.md): the newcomer and the benchmark expert.

## 3. If it is a bug fix, does it link a failure that already happened?

The failure must appear in a committed snapshot, a CI run, the live site, or a
user report. A review-bot comment or a possible case is not a failure.

## 4. Does it keep the full corpus?

Every benchmark-facing surface covers all records across all sources. Missing
measurements never remove a record. Benchmark Frontier and its linked score
ranking exclude records without a numeric reported score, and count them. See
[`principle.md`](principle.md).

## 5. Is the daily snapshot safe?

You can rerun a failed deploy. You cannot recover a missed snapshot. Reject a
change that adds a step that can fail before the daily job writes the snapshot.

## 6. Does the description disclose every behavior change?

Check the diff for changes to scores, rankings, counts, or output formats that
the description does not mention. Ask the contributor to state them, or state
them in the merge comment.

## 7. Was the SEO impact assessed, with no known crawlability or indexing regression?

For a website change, state whether its SEO effect is beneficial, neutral,
harmful, or uncertain, and cite the evidence. Check crawlable links, page titles
and headings, canonical URLs, robots directives, sitemap coverage, structured
data (JSON-LD), share-card metadata, `llms.txt`, and redirects when URLs move.

For each revision, use a clean worktree with its own venv. Run
`benchmark-radar normalize-catalog`, then `benchmark-radar classify`. Compare
the affected generated HTML heads and bodies before and after. Use
[`tests/test_site_seo.py`](tests/test_site_seo.py) to check titles, canonicals,
robots directives, the sitemap, structured data, and `llms.txt`. A visual
improvement alone does not establish a search-ranking benefit. Request changes
for a known crawlability or indexing regression. Mark changes outside the
website as not applicable.

## 8. Does the current head pass on current `main`?

A "verified head" in the description goes stale with each new commit. Merge the
current head onto the latest `main` in a clean worktree with its own venv. Run
the steps in [`.github/workflows/ci.yml`](.github/workflows/ci.yml). When the user asks you to
merge, run `gh pr merge --merge --admin --match-head-commit <sha>`. A push after
your check then cannot slip in. Never squash.

Right before that merge, fetch the head and the latest `main` and run
`python scripts/check_merge_result.py pr/<N>`. CI checked the PR against an
older `main`, and two PRs can each give the same slug or logo ID to a
different record without any line conflict, as #1706, #1871 and #1842 did
(#1911). The check takes seconds. If it reports anything, ask for the fix it
prints instead of merging: merge `main`, delete the PR's own entry for the
colliding value (both rebuild scripts keep existing assignments), and rerun the
rebuild it names.

## 9. Does it do what the linked issue asks, and is the result easier to read?

Open the issue and the PR description side by side. List each thing the issue
asks for. Mark each as done or not done in the diff, then check the before and
after screenshots at one viewport, or the before and after text for CLI output.

- Request changes when the PR does a small part of the issue but says `Closes`.
  It should say `Related to`, and the rest stays open.
- Request changes when the after screenshot or CLI output is harder to read than
  the before.
- A PR with no link to an existing issue is closed by automation. Do not review
  it. Only bot-authored PRs are exempt.

## 10. Does the fix cover every similar case, with a reasonable treatment?

A fix for one instance often leaves its siblings with the old behavior, and the
next report is the same bug in another place. In #1001, ranking stopped counting
a GitHub release's repository stars, while the gold card tint kept counting them.
In #994, downloads first earned the gold tint at the star threshold, although a
download records no human decision.

- List the siblings of what the fix touches: the other metrics, sources, record
  types, and surfaces (ranking, card tint, counts, search, exports) that use the
  same field or rule. For each, mark it covered in the diff, deliberately left
  out with a reason, or not affected.
- Give each sibling a treatment that fits its meaning, not a copied value. Where
  the repository already sets a relation, such as the metric saturation values in
  `src/benchmark_radar/rubric.py`, use it or state why not.
- Ask for the counts before and after on the full corpus, such as how many cards
  change tint or rank. A count that moves several times more than the issue
  suggests needs a reason in the description.

## 11. Can the contributor stand behind every line?

Reviewing costs far more than writing now that an agent writes 500 lines in a
minute. A contributor who cannot explain their change hands that cost to the
reviewer. These checks follow Datawhale's
[coding-ethics lesson](https://datawhalechina.github.io/zero-to-sglang/ch/part0/Part0-%E7%BC%96%E7%A0%81%E4%BC%A6%E7%90%86%E4%B8%8E%E5%BC%80%E6%BA%90%E7%B2%BE%E7%A5%9E.html)
for zero-to-sglang (#871).

- **Ask about one changed function.** Pick any function or rule the diff adds or
  changes and ask what breaks if it is removed. Request changes when the answer
  does not match the diff, or when only the agent can answer.
- **A speed claim needs numbers.** A PR that says it makes a build, a query or a
  page faster gives the time before and after, the command that measures it, and
  where the time went (a profile, or the step that dominates). "Faster" without
  these is not reviewed. Measure the part you change first: speeding up a step
  that takes 3% of the time saves at most 3%.
- **A reply answers with evidence, not length.** In review threads, ask for the
  number, the command, or the commit that settles the point. A long reply that
  restates the comment and thanks the reviewer, without them, gets the same
  question again. A good reply reads like "Tried it: with the cache on, the
  build drops from X s to Y s (`time benchmark-radar normalize-catalog`, before
  and after)."
- **A design change is agreed first.** A new dependency, a new abstraction, a
  changed default, or a new data source needs a maintainer's agreement on the
  issue before the PR. Without it, request changes and move the question to the
  issue.
