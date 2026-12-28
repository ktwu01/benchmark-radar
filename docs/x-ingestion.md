# Public X (`x.com`) Benchmark Attention Ingestion

Benchmark Radar collects public AI benchmark announcements, evaluation threads,
and benchmark critiques on X into the **public attention layer** (`attention.x`
in [`config.yml`](../config.yml)), alongside Hacker News.

## Architectural & Compliance Guardrails

1. **Attention layer, never scored primary evidence.** Per `config.yml` and
   [`src/benchmark_radar/rubric.py`](../src/benchmark_radar/rubric.py), social
   posts and mirrors carry `quality_scored: false` and stay separate from
   primary scientific/artifact evidence (`arXiv`, `GitHub`, `Hugging Face`,
   `OpenReview`, DOI agencies, and first-party lab feeds).
2. **No behind-login scraping.** The collector never logs into X with session
   cookies (`auth_token` / `ct0`), browser automation, or anonymous Nitter
   frontends. Every backend uses either free public search indexes + open
   single-status JSON hydration or a documented REST/RSS endpoint.
3. **Exact artifact linking & immutable clustering.** Unpacked external URLs are
   ranked so `doi.org`, `arxiv.org`, `openreview.net`, `github.com/<owner>/<repo>`,
   and `huggingface.co` links become `primary_artifact_url` (internal `x.com`,
   `twitter.com`, and `t.co` media links are excluded). Multiple X posts citing
   the exact same benchmark artifact cluster under the smallest immutable
   numeric status ID (or previously published primary ID), preserving all
   secondary posts in `supporting_observations`.

## Supported Backends (`attention.x.provider`)

With `provider: auto` (the default), `collect_x_posts` selects the highest-recall
credentialed backend available and falls back automatically to the zero-cost
`free_public` pipeline:

| Priority | `provider` | Required Env / Config | How It Works | Typical Cost |
| --- | --- | --- | --- | --- |
| 1 | `twitterapi_io` | `TWITTERAPI_IO_KEY` | `GET https://api.twitterapi.io/twitter/tweet/advanced_search` (full X search syntax: `from:`, `filter:links`, `-is:retweet`) | ~$0.15 / 1,000 posts |
| 2 | `socialdata` | `SOCIALDATA_API_KEY` | `GET https://api.socialdata.tools/twitter/search` (full X search syntax; empty queries are not billed) | ~$0.20 / 1,000 posts |
| 3 | `x_api_v2` | `X_BEARER_TOKEN` | Official `GET https://api.x.com/2/tweets/search/recent` (clamps `start_time` inside X's 7-day window; omits paid `expansions=author_id` unless `expand_authors: true`) | $5.00 / 1,000 posts |
| 4 | `rsshub` | `X_RSSHUB_BASE_URL` (optional `X_RSSHUB_KEY`) | Self-hosted RSSHub `/twitter/search/<query>` and `/twitter/user/<handle>` feeds (do not point at public `rsshub.app`, which rate-limits `/twitter/*`) | Self-hosted |
| 5 (default fallback) | `free_public` | None required (`GITHUB_TOKEN` and `BRAVE_API_KEY` enrich discovery when present) | Discovers public `x.com/<handle>/status/<id>` links across **HN Algolia** (stories + comments), **GitHub Search**, and **Brave Web Search** (`site:x.com`), then hydrates full text, X Articles, unpacked URLs, timestamps, and metrics via **`https://api.fxtwitter.com/<handle>/status/<id>`** | **$0.00** |

An explicit `provider: brave_fxtwitter` mode is also available when you want
`site:x.com` Brave Search discovery + FxTwitter hydration without HN/GitHub
link discovery.

### Cost & Request Volume Disclosure (`provider: auto`)

With `provider: auto` (the default in `config.yml`), adding any of the three
metered repository secrets (`TWITTERAPI_IO_KEY`, `SOCIALDATA_API_KEY`, or
`X_BEARER_TOKEN`) immediately switches the daily workflow off the zero-cost
`free_public` path and begins paid usage on every daily run:

- **Requests per daily run:** `len(attention.x.queries)` × pages fetched per
  query. With the default 4 queries in `config.yml` and `max_pages: 5` (default),
  each daily run makes **4 to 20 search requests** (typically 4–8 when a query
  fits in 1–2 pages; up to 20 if all 4 queries paginate to `max_pages`, in which
  case any remaining `next_cursor` / `next_token` is reported in source health
  rather than silently dropped).
- **Keeping zero-cost daily runs:** Leave those three secrets unset, or set
  `attention.x.provider: free_public` explicitly in `config.yml`.

## On-Demand Free Batch Collection

To pull a standalone batch (for example, 1,000 verified historical + recent AI
benchmark X posts into JSONL and CSV) without touching daily snapshots:

```bash
GITHUB_TOKEN="$(gh auth token)" python scripts/collect_x_benchmarks.py \
  --provider free_public \
  --limit 1000 \
  --lookback-hours 0 \
  --output-dir ~/Documents/agent-work/x-benchmark-batch
```
