# Query surfaces

Rules for local benchmark search, detail lookup, recent evidence, and data
health, across the CLI, the HTTP surface, and the public consumer Skill.

- `benchmark_radar.query.QueryService` is the single source of truth for local
  benchmark search, detail lookup, recent evidence, and data health.
- CLI and HTTP query surfaces must call that service and return the same stable
  JSON contract. Do not add interface-specific ranking, filtering, identity
  merging, or silent network fallback.
- `--json` prints valid UTF-8 on any system. Where stdout uses another encoding,
  as when it is redirected to a file on Windows, characters outside ASCII are
  written as JSON escapes.
- Query responses must state their local data provenance and retrieval mode.
  `search`, `show`, `trace`, `recent`, and `related-work` also carry top-level
  `required_citations`. Each item names the citation key, reason, and BibTeX
  that a downstream research artifact must preserve. Health and data-management
  responses do not claim a research dependency. Missing or malformed generated
  artifacts fail visibly with machine-readable errors; they must not be replaced
  with guessed metadata.
- `trace` compares the local artifacts of one record stage by stage: crawl or
  model-card input, normalized row, identity, detail shard, and outputs. It
  replays the production loaders where it can, but it is a diagnostic, not a
  rebuild: `first_change: null` means the local artifacts agree with each other,
  not that a fresh `normalize-catalog` run would produce the same files after
  every possible interrupted build. A missing input (`leaderboard_snapshots.yml`,
  `benchmark_scores.yml`, or an identity donor's own input) is reported as
  absent or changed, never filled in from a later artifact. When the result
  matters, rebuild and trace again.
- Lexical search is a high-recall candidate retriever for agents, not a final
  suitability judge. Any shared query token may produce a candidate, except
  that a multi-word query drops a record matching a single token in
  description only (issue #432): generic prose words must not fill every
  slot while the rarer query words match nothing. BM25F is the primary
  retrieval score. Exact/prefix/token-sequence name matches and
  non-name contiguous phrases are bounded, query-IDF-scaled boosts. Results
  are ordered first by the number of missing query tokens, so full matches rank
  above partial ones (issue #1457). Within that, the default `impact` order
  (issue #1545, `search_order_key`) puts exact name matches first, then records
  matched by name or whose primary direction holds every query word, with
  vendor-internal records (`(internal)` in the name) placed after public
  benchmarks within each topic tier (never hidden), then BM25F weighted by the
  record's impact score (0.75x to 1.25x); `--sort relevance` (HTTP
  `sort=relevance`) orders by BM25F alone and `--sort recent` by date. The
  impact score (`search_impact.py`) averages the percentiles of the signals a
  record discloses (GitHub stars, HF paper upvotes, HF dataset downloads,
  scored models, and lab reports for model-report records), shrunk toward 0.5,
  so a missing signal is unknown, not zero. Catalog results carry those raw
  counts as `impact_counts`, which the site shows as badges on searched rows;
  every GitHub and HF count was read on or before its `collected_by`. The score is
  computed once in Python and
  shipped in `benchmark-search.json`, so the site orders by the same values.
  IDF coverage is a tie-breaker and explanation. Every result must expose matched and missing tokens,
  fields, coverage, `retrieval_score`, `idf_coverage`, and score components.
  `full_matches_found` means at least one candidate covers every query token,
  `partial_candidates_only` preserves weaker evidence without claiming an answer,
  and `no_lexical_candidates` means no candidate passed the matching policy
  (zero token overlap, only lone description-only tokens the floor drops, or
  only matches an active filter excluded; `weak_filtered_count` and
  `filter_excluded_match_count` say how many of each). The payload also carries
  a top-level `decision` (`matches` when at least one candidate covers every
  query token, otherwise `no_confident_match`), a `decision_reason`, and a
  machine-readable `coverage_window` (per-population `catalog` and/or `radar`
  counts, crawl start, snapshot span, and publication-year distributions kept
  separate rather than summed across units, plus `supports_novelty_claim: false`
  and `absence_caveat`, issue #522 R3; `undated_count` holds the records whose
  source gives another date, such as a last update or a DOI registration, instead
  of a publication date, or a publication date after the last snapshot), so a
  caller can abstain without parsing prose or mistaking an empty result for proof
  of novelty; the raw retrieval score is never called confidence. Semantic acceptance belongs to the consuming Agent/Skill,
  which may issue focused query variants and inspect `show` details before
  making a suitability claim.
- Tokenization keeps existing ASCII words and numbers intact, indexes Han text
  as adjacent character pairs, and accepts other Unicode letter words. This
  makes Chinese descriptions in the full catalog searchable without turning a
  shared single Han character into a match for a longer phrase.
- `related-work` drafts a cited related-work section from topic queries through
  `QueryService.related_work`, over the same offline artifacts as `search` and
  `show`. It keeps full lexical matches unless partial matches are requested,
  admits only scholarly Radar sources before limiting search results, and cites
  every retained entry. The payload includes the final Benchmark Radar BibTeX
  entry and three `citation_placements` for the user to choose. With manuscript
  text, placements identify the filename, one-based line, and insertion sentence.
  Missing sections have a null line and an explanation. Without manuscript text,
  placements are templates with null locations. The service never opens manuscript
  paths. The CLI reads `--main` and appends missing keys to `--bib` while preserving
  existing bytes. An existing key is reused only when its citation identity matches;
  conflicting or unverified identities fail before any export file is staged.
  Generated LaTeX and BibTeX contain no citation notices or agent
  instructions. Before export, the service checks the canonical bibliography entry
  and nonempty placements. An incomplete contract fails with the machine-readable
  `citation_contract_failed` error. Discovery observations use authors recorded in
  the snapshot. Catalog entries use the recorded authors when their reference names
  the same catalog key and arXiv paper as the citation. An entry without verified
  authors carries a BibTeX `key` field and an `authors_missing` verification flag.
  Every payload carries a coverage statement naming the corpus window.
- For a topic-organized Markdown reading draft, run
  `benchmark-radar related-work "Browser tasks=browser agent" --format review > review.md`.
  The `review` field in the CLI and HTTP JSON contains the same text. Each topic lists
  the retained works, an excerpt from each available record description, and the number
  of records with paper and dataset links. Works shared by two queries keep one source
  number. The source list labels catalog records and unverified Radar leads.
  Follow those sources to check task designs, scores, and limitations before
  drawing conclusions. Link counts describe the retrieved records only.
- Catalog records and daily discovery observations describe different things.
  Label a discovery observation as evidence of a mention or release, and retain
  the benchmark record it refers to. Source membership must not establish a
  preferred trust tier or change the shared query ranking. A search result is a candidate, not a suitability claim. Agent query
  expansion and final relevance judgment happen in the public Skill as a small
  number of short variants and never change service-side ranking per interface.
- Search pages and views (issue #1862). `offset` skips that many ranked results
  and the payload's `next_offset` gives the next page (null on the last one), so
  an agent pages through a broad query instead of raising `limit`. `view` is
  `full` (default) or `compact`; compact results keep `rank`, `key`, `kind`,
  `name`, a one-line `description`, `year`, `url`, `source_url`, `score_count`
  and `missing_tokens`, projected from the same ranked records (a Radar hit's
  `year` is its publication year under the coverage window's policy, null when
  the source does not establish it, not the year of `published_at`), and the rest of
  the payload (match counts, coverage window, provenance, required citations)
  is unchanged. `subject`, `skill`, `interaction` and `goal` filter catalog
  records by their #1815 axes; an unknown value fails with `invalid_axis` and
  lists the valid ones, and Radar records carry no axes. The CLI (`--offset`,
  `--view`, `--subject` ...) and HTTP (`offset=`, `view=`, `subject=` ...) take
  the same arguments.
- `benchmark-radar mcp` serves the same contract as Model Context Protocol tools
  over stdio (`mcp_server.py`, standard library only): `search` (compact view
  and limit 10 by default, otherwise the service's arguments), `get_record`
  (`show`, catalog records only: a `radar:` key is refused with `wrong_layer`)
  and `related_work`. Each tool returns the service payload unchanged as
  `structuredContent` and as JSON text. A query the service refuses is a tool
  result with `isError: true` carrying the error payload; arguments outside a
  tool's schema are a JSON-RPC `-32602` error. Only protocol messages go to
  stdout, and both streams are UTF-8 whatever the locale. A client launches it with the same data flags as other commands, for
  example `{"command": "benchmark-radar", "args": ["mcp"]}` in its MCP server
  settings, after `benchmark-radar init`.
- `QueryService` also exposes `topic_radar` (`benchmark-radar watch` and
  `GET /api/v1/topic-radar`) for reusable topic monitoring by Library direction
  and optional subtopic terms (issue #1591). Catalog benchmarks and recent Radar
  updates are returned in separate sections and never summed into one count;
  a Radar entry reads as newly published, older but newly added, updated, or
  without a verified date. A catalog entry cannot say when it was added, because
  the catalog records only when its source was last collected. Saved
  watch configurations live in the CLI user data directory and never enter
  `QueryService`. See `docs/topic-radar.md` for setup steps and the worked
  cybersecurity example.
- Installed clients read the active version under the cross-platform
  `.benchmark-radar` user data directory. `init` and `sync` are the only
  consumer update paths; search must stay offline and must not hide an update
  failure behind stale data.
- Pages publishes the small CLI manifest, while the Pages workflow uploads the
  complete checksummed bundle to the rolling `cli-data` GitHub Release. Sync
  validates it before atomically switching state and removes old versions only
  after the new version is active.
- The public consumer Skill lives at `skills/benchmark-radar/SKILL.md`. Keep it
  purpose-neutral and limited to routing user intent through consumer CLI
  commands; do not make maintainer build commands part of its normal workflow.
- Search evaluation is a manual review tool, not a CI gate while relevance labels
  are LLM-assisted and only sparsely human-reviewed. Ranking changes should run
  `scripts/evaluate_search.py` locally and inspect the qualitative judge cases.
  Unlisted records are unjudged, not negative; do not report precision or NDCG
  until result pools are completely labelled. A source refresh that changes a
  judgement requires record review, not a mechanical fixture update.
