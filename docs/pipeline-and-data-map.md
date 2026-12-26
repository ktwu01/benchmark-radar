# Pipeline and data map

Do not reconstruct the system from a report, the deployed site, or whatever
generated files happen to be present in a long-lived checkout. Start with the
sources below, run the generators in order, and measure the rebuilt outputs.

## Source inputs and the shared catalog

1. **Daily discovery corpus.** `config.yml` defines the collection and scoring
   configuration; connectors live under `src/benchmark_radar/`. A daily
   `benchmark-radar` run writes its durable evidence to
   `data/snapshots/YYYY-MM-DD.json`. Those dated snapshots are the source of
   truth for cumulative observations, artifacts, source health, and history.
   The arXiv feed only announces new submissions, so a paper posted before
   collection began is added by hand to `data/arxiv_backfill.yml` (#585). The
   next run records it once as discovered, not released; a bad row is skipped
   with a warning on arXiv's health, never a failed run.
   After the run, `benchmark-radar share` adds a `share` block to that day's
   snapshot. The block holds the benchmarks the daily briefing covers (or the
   radar-score top 3 when the day has no model briefing) and who made them.
   `scripts/render_share_images.py` renders the day's images from that block
   only, and the daily workflow pushes them to `daily/YYYY-MM-DD/` on the
   `cards` branch of `ktwu01/benchmark-radar-cards`, which GitHub Pages serves
   at `https://cards.benchmark-radar.org/daily/YYYY-MM-DD/`. To change a card,
   fix the snapshot or the lookup, not the image.
2. **Benchmark registry snapshots.** `data/leaderboard_snapshots.yml` registers
   immutable crawl inputs under `data/leaderboard_snapshots/`. The
   arXiv/GitHub/HF index (`claire_radar_*`, a snapshot of
   `Claire1217/benchmark-radar`) is the one refreshed on a schedule: each week
   `.github/workflows/claire-radar-refresh.yml` runs
   `scripts/refresh_claire_radar_snapshot.py` on upstream's newest commit and
   opens a pull request. The refresh replaces the snapshot with a new dated one
   and keeps every record upstream no longer lists (#1661). The reviewed
   join rules are `data/catalog/identity.yml` and
   `data/catalog/llm_stats_identity_overrides.yml`, and reviewed publishers
   for OpenCompass hub records, which replace the scraped hub publisher only
   with a cited reason, live in `data/catalog/opencompass_overrides.yml`
   (#599). Cited release and first-score
   dates missing from the crawls live in `data/catalog/benchmark_dates.yml`,
   keyed by exact source record. Numeric first-score evidence only verifies a
   date; it does not supply a highest score or merge records. Benchmark authors
   live in `data/catalog/benchmark_authors.yml`, also keyed by exact source
   record. They are read from the arXiv metadata of the record's own
   introducing paper by `scripts/fetch_arxiv_authors.py`; rerun the script
   rather than editing names. Benchmark institutions live in
   `data/catalog/benchmark_institutions.yml`, keyed the same way. They are the
   institutions OpenAlex links to that paper's authorships, read by
   `scripts/fetch_openalex_institutions.py`, and never replace `publisher`.
   Independent audits live in `data/catalog/benchmark_audits.yml`, keyed by
   exact source record (`catalog_audits.py`, issue #1547). Each is a published,
   cited finding a maintainer reviewed, suggested through the "Submit an audit"
   issue form; it adds to the record's audits block and changes no score, date
   or identity. Model-report benchmarks may also keep audits in
   `data/model_cards.yml`.
   Every record takes one value on each of five axes: subject, skill, modality,
   interaction and goal (`benchmark_axes.py`, issue #1815). `normalize-catalog`
   reads them from the source's labels through `data/catalog/axis_lexicon.yml`,
   then from phrases in the description (`axis_patterns.py`), then from the
   entries in `data/catalog/axis_reviews.yml`. The index, the detail shards and
   the Hugging Face `catalog` rows carry the values. To correct a value, change
   the lexicon when a whole label is wrong and the review file when one record
   is wrong. The command prints the labels it could not map and the records that
   wait for a review; neither stops a source refresh.
   Immutable benchmark URL slugs live in `data/catalog/benchmark_slugs.yml`,
   keyed by exact source record (`catalog_slugs.py`, issue #1537). Once
   assigned from a record's normalized name and frozen by
   `scripts/sync_benchmark_slugs.py`, an entry is never recomputed and retired
   keys keep their slugs reserved.
   Other JSONL and
   validation files under `data/catalog/` are normalization products; do not hand-edit or
   treat them as a separate corpus, even when Git currently tracks a generated
   copy.
3. **Model reports.** `data/model_cards.yml` registers cited model reports
   and every benchmark they mention. `data/benchmark_scores.yml` is its matched,
   protocol-aware score archive, and every score must cite a registry document.
   Normalize these records, scores and citations into the same catalog contract
   as every other source. Document type and protocol describe the evidence;
   they do not establish a preferred corpus or a source ranking.

4. **Release signals.** The Latest releases ranking (`attention-affiliation-v2`)
   reads two committed files beyond the snapshots, both keyed by exact
   identifier and written only by `scripts/fetch_release_signals.py`. The
   `refresh-release-signals` job in `.github/workflows/daily-radar.yml` runs
   it after each daily snapshot and may change only these two files. Rerun
   the script rather than editing them by hand.
   - `data/release_institutions.yml`: institutions behind each arXiv paper in
     the widest release window, keyed by arXiv id. `basis` says where they
     came from: `openalex_linked_institutions` (normalized names, counted in
     the institution ranking), `arxiv_html_affiliations`, or
     `arxiv_pdf_affiliations` (the paper's own printed names from its HTML or
     PDF first page, shown "as written in the paper" and never counted). A
     paper is retried every three days until OpenAlex has it.
   - `data/release_repos.yml`: each GitHub repository the cohort is ranked
     on, keyed by `owner/name`: size, stars on the check date, archived flag,
     creation and last-push dates (search API, six per call), plus
     `placeholder` (README-only root, listed only for repositories up to
     2 MB; a README that links a dataset host such as Hugging Face datasets,
     Google Drive or Zenodo is not a placeholder, recorded as `data_link`) and `unavailable` (404 on the repository endpoint, which follows
     renames). A placeholder, archived or unavailable repository holds its
     release back: listed, unranked, with the reason. Stars and size never
     do. Placeholders and unknowns are rechecked daily, others weekly. A
     missing row or a null field means unknown, never a hold-back.
     `scripts/release_repo_findings.py` reproduces the cohort statistics from
     these files without the network; with `--disagreements` it also lists
     where Hugging Face paper upvotes and GitHub stars disagree most (#1134).

   `snapshots.rebuild_dashboard` reads both through
   `release_signals.load_release_signals`, then `affiliation_rank` counts
   institutions across these papers and `data/catalog/benchmark_institutions.yml`.

5. **Zenodo versions.** `data/zenodo_versions.yml` maps each Zenodo version
   record in the stored snapshots to its deposit's "all versions" (concept)
   record, as DataCite's `IsVersionOf` relation states it (#1367). It is
   written only by `scripts/fetch_zenodo_versions.py`: sorted, without check
   dates, so a rerun over the same evidence changes nothing; a failed lookup
   keeps its existing link and is reported as unresolved. The exact-identifier
   join reads a listed version as also carrying its concept DOI, and archive
   search shows one result per deposit, linking every version's DOI; each
   version keeps its own record page; a version that a same-day merge folded
   into another lists its source id in `absorbed_source_ids`, and its old page
   address redirects to the version that holds it. A change to the map alone
   triggers a Pages deploy. Records collected after the connector
   change carry the concept DOI themselves, and search follows that link
   without the map; snapshots are never rewritten. Nothing is matched by name.

Adding a document to either report file is one procedure, written up in
[`docs/sop-add-model-cards.md`](sop-add-model-cards.md).

## Generator order and outputs

Run these from the repository root, in this order:

1. `benchmark-radar normalize-catalog` reads the crawl registry, raw crawl
   files, model reports, score archives, and reviewed identity rules. It writes
   normalized intermediates under
   `data/catalog/`, then the generated search index
   `site/data/benchmark-index.json` and detail shards under
   `site/data/benchmarks/`. A source name in LaTeX (`M$^3$R-Bench`) is
   written out (`M³R-Bench`), and a slug takes the capitalized spelling its
   own description gives (`amo-bench-p` → `AMO-Bench-P`); the source string
   stays an alias (`catalog_names.py`, #1476).
2. `benchmark-radar classify` reads the dated snapshots plus the shared
   catalog shards and model-report YAML files. It regenerates
   `data/kw_bench_classifications.jsonl`, `site/data/radar.json`,
   `site/data/radar-bootstrap.json`, `site/data/radar-trends.json`,
   `site/data/radar-window-{30,60,90}d.json`,
   `site/data/models.json`, `site/feed.xml`, the daily brief blog under
   `site/blog/`, and `site/blog/feed.xml`. The classifier currently uses
   the deterministic null extractor in CI; it makes no external model call.
   `radar.json` and its split files come from `snapshots.rebuild_dashboard`,
   which also reads the release signals above. `benchmark-radar rebuild` runs
   that same step on its own when only `radar.json` needs refreshing.
   The same step writes archive-wide homepage search (`search_index.py`,
   issue #1183). It keeps the newest sighting of each source record, as
   `dashboard_search_index` selects them, in three parts: `site/data/radar-search.json`
   holds only the fields Today filters and sorts on; `site/data/search/<build>/g/`
   holds a positional trigram index over the searched text; and
   `site/data/search/<build>/r/` holds the complete rows, 32 per file. A query
   downloads only its trigram shards and the rows on screen, and still matches
   text anywhere. Shards are gzip files the page inflates itself, which keeps the
   Pages site under its 1 GB cap. The full history remains in `radar.json`.
3. `benchmark-radar build-data-release` validates the local corpus through
   `QueryService` and writes `site/data/cli/manifest.json` plus a checksummed,
   content-versioned archive under `site/data/cli/`. The manifest is published
   on Pages; the complete archive is uploaded to the rolling `cli-data` GitHub
   Release without replacing an earlier versioned asset.
   The build also compresses `radar.json` with `scripts/build_radar_archive.py`,
   and after the deploy `publish-radar-archive` uploads it to the rolling
   `radar-archive` Release as `radar.json.gz` with its `.sha256` (#1610). The
   asset keeps its name, so its download link is permanent. Neither step can
   hold back the deploy. Once the compressed copy is uploaded for publishing,
   the build removes `radar.json` from the Pages artifact, so Pages no longer
   serves it; on a day compression or that upload fails, it stays on Pages.
4. `benchmark-radar export` writes the full-catalog documentation ranking as JSON,
   CSV, Markdown, and badge files under `site/data/`. It does not write
   `radar.json`; after changing the release signals or the leaderboard code,
   rebuild with `classify` or `rebuild` before reading `radar.json`. Pages then runs
   `scripts/generate_og_image.py` and `scripts/build_logo_registry.py` before
   tests and deployment.
5. The Pages build then runs `scripts/render_share_images.py --catalog` on the
   validated `site/data/benchmark-index.json`, writing one `<slug>.png` per
   catalog benchmark to `site/cards/`. They deploy with the site at
   `https://benchmark-radar.org/cards/<slug>.png`, where each benchmark's
   Share button (`site/assets/share-card.js`) and its static page's `og:image`
   load them. The job `publish-benchmark-cards` archives the same files to the
   `cards` branch of `ktwu01/benchmark-radar-cards`. To change a card, fix the
   catalog record, not the image.

Most `site/data/` files and `data/kw_bench_classifications.jsonl` are derived
and gitignored. Their absence in a fresh checkout is normal. Never patch them
to fix a source-data problem; update the relevant snapshot, crawl input,
identity rule, or report/score YAML and regenerate. Never report counts from a stale
working tree: rebuild first and read the JSON that was just produced. A derived
file that is tracked, such as `site/data/models.json` or current normalization
outputs under `data/catalog/`, is still not an independent source of truth.

## Which artifact answers which question

- `site/data/radar.json`: cumulative daily-discovery corpus, source health,
  findings, and report-specific historical analyses. It is not a second
  population to append to the benchmark catalog. It is published as
  `radar.json.gz` on the `radar-archive` Release, not on Pages.
- `site/data/benchmark-index.json`: the complete benchmark catalog and common document
  registry, one row per source record across all sources; reviewed identities do not silently collapse the
  underlying evidence.
- `site/data/benchmark-search.json`: every catalog record, cut to the fields the
  homepage's registry search ranks and shows (`BENCHMARK_SEARCH_FIELDS` in
  `catalog.py`, issue #1305). Written beside the catalog by the same step, so a
  homepage query does not download the full catalog.
- `site/data/benchmarks/<slug>.json`: benchmark detail, provenance, identity,
  score series, observations and cited documents through one shared contract.
- `site/data/models.json`: one model registry assembled from the catalog, with
  named provenance sources for each model.
- `data/snapshots/*.json`: committed historical evidence used for local radar
  search and for rebuilding `radar.json`.
- `site/blog/`: daily brief blog pages and full archive built from committed
  snapshots, with an independent feed at `site/blog/feed.xml`.
- `site/data/cli/`: distributable copy of the index, shards, and snapshots for
  installed offline clients.

The web, CLI and exported catalog use the exact same benchmark IDs from the
freshly generated `benchmark-index.json`. Model-report records are already in
that index, including benchmarks with no scores or citations. Never add
`radar.json` score tracks to that total or fall back to a smaller report registry
when the catalog fails to load. Compute records and sources from rebuilt outputs;
3,000+ catalog records across 7 sources is the minimum scale to investigate against.

`normalize-catalog` is the current command. `normalize-external` remains an
alias for existing maintainer scripts. Implementation modules use `catalog_*`
and shared data lives under `data/catalog/`; original fields in immutable crawl
inputs retain their source spelling.

## Technical report and deposit files

The paper lives in the private repository `ktwu01/benchmark-radar-paper`. This
repository does not include it; CI and the site deploy never read it. To work
on the report, clone it to `docs/technical-report/latex` (Git ignores that
path) or anywhere else:
`git clone https://github.com/ktwu01/benchmark-radar-paper docs/technical-report/latex`.
Keep paper edits and PRs in the paper repository. Overleaf sync changes the
paper repository only.

- Report source: `main.tex` in the paper repository. This is the single
  source of truth for the report. Edit it directly. Nothing generates it from
  Python, Markdown, or the running site.
- Built PDF: `main.pdf` in the paper repository, tracked there. Rebuild and commit it with any change to
  `main.tex`.
- The four PDF figures have native TikZ sources under `figures/` in the paper repository.
  `make` builds them from the dated `figure-data.tex` export. Refresh that
  export only after auditing a clean corpus rebuild; review and commit the
  figure PDFs and manuscript PDF together. The exporter writes no report prose.
- Build instructions, data version, and audited inputs: `README.md` in the paper repository
- Canonical citation: <https://arxiv.org/abs/2609.11115>. see repo main/CITATION.cff.
  Cite only this. The repository keeps no copy of published PDFs.

Before changing report claims, run the clean-checkout steps in
`.github/workflows/ci.yml` and recompute claims from its outputs. Rebuild the PDF
with `make` in the paper repository, inspect the rendered PDF, and
commit that exact file. The PDF is a dated interpretation, not a data source.
