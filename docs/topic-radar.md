# Setting up a topic radar

Benchmark Radar covers both **existing catalog benchmarks** and **daily Radar updates**. To follow a research area without repeating searches or maintaining a separate crawl pipeline, combine a Library direction with an RSS subscription or a saved CLI watch.

## Working example: cybersecurity benchmarks

### 1. Inspect existing cybersecurity benchmarks

- **Web:** open [/library/?dir=cybersecurity](https://benchmark-radar.org/library/?dir=cybersecurity) to browse catalog records filed under **Cybersecurity & CTF** (including the Agent Studies cybersecurity corpus and companion sources), filter by keyword, or click **Follow this direction**.
- **CLI:** narrow local catalog search to the direction:

```bash
benchmark-radar search "vulnerability" --direction cybersecurity
benchmark-radar search "reverse engineering" --direction cybersecurity --json
```

### 2. Subscribe to the cybersecurity RSS feed

Every Library direction publishes a deterministic RSS 2.0 feed at:

```text
https://benchmark-radar.org/feeds/directions/<direction-id>.xml
```

For cybersecurity, subscribe directly to:

```text
https://benchmark-radar.org/feeds/directions/cybersecurity.xml
```

A feed announces a Radar record once when Benchmark Radar first observes it, and once more for each update its source publishes. Observing the same unchanged record on a later day adds nothing.

You can also click **RSS feed** next to **Follow this direction** on [/library/?dir=cybersecurity](https://benchmark-radar.org/library/?dir=cybersecurity). Each feed item states its layer (`Catalog` or `Radar`), its freshness status, its publication date, and when Benchmark Radar added or first observed it.

### 3. Save and run a refined CLI topic radar

To narrow to specific cybersecurity subtopics (for example vulnerability detection/repair, exploitation, reverse engineering, and incident response) and rerun the same setup after every `benchmark-radar sync`:

```bash
# One-time setup: initialize local data and save a named radar
benchmark-radar init
benchmark-radar watch save cyber \
  --direction cybersecurity \
  --term vulnerability \
  --term exploitation \
  --term "reverse engineering" \
  --term "incident response" \
  --days 30

# Refresh local data and run the saved radar anytime
benchmark-radar sync
benchmark-radar watch run cyber

# Machine-readable JSON or local RSS 2.0 output
benchmark-radar watch run cyber --json
benchmark-radar watch run cyber --rss > cyber-radar.xml
```

Manage saved radars with `benchmark-radar watch list` and `benchmark-radar watch delete <name>`, or run an ad-hoc radar without saving:

```bash
benchmark-radar watch run --direction cybersecurity --term ctf --days 14
```

Each section lists 50 entries by default and prints how many more match. `--limit` has no upper bound, so passing the printed total lists every match.

The same read-only contract is exposed over local HTTP (`benchmark-radar serve`) at:

```text
GET /api/v1/topic-radar?direction=cybersecurity&term=vulnerability&term=exploitation&days=30
```

## How newly published benchmarks are distinguished from backfills and updates

Catalog records and daily Radar observations are reported in separate sections and never summed into one count. Every item carries an explicit `freshness` label derived from recorded dates (never guessed when a release date is absent):

| Section | `freshness` value | Meaning |
| --- | --- | --- |
| `catalog` | `newly_published` | Original `released` date is within the radar window. |
| `catalog` | `older_recently_collected` | Original `released` date is older than the window, while `collected_at` is inside the window. The record is either new to the catalog or its source was refreshed: `collected_at` is the date of the source's last collection, and the catalog records no first-added date. |
| `catalog` | `established` | Released before the window and not collected inside it, or with no collection date. |
| `catalog` | `release_date_unknown` | No verified `released` date is recorded. |
| `radar_updates` | `newly_published` | Release event whose verified publication date is within the window of `first_seen_date`. |
| `radar_updates` | `older_newly_added` | Older benchmark (`published_at` earlier than `first_seen_date - window`) newly discovered or backfilled into Radar. |
| `radar_updates` | `updated` | Recent update (`event_kind: updated`) to an existing resource. |
| `radar_updates` | `date_unverified` | No verified publication date (including deposit-creation-dated records without a source publication date). |
