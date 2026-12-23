# Setting up a topic radar

Benchmark Radar covers both **existing catalog benchmarks** and **daily Radar updates**. To follow a research area without repeating searches or maintaining a separate crawl pipeline, combine a Library direction with an RSS subscription or a saved CLI watch.

## Working example: cybersecurity benchmarks

### 1. Inspect existing cybersecurity benchmarks

- **Web:** open [/library/?dir=cybersecurity](https://benchmark-radar.org/library/?dir=cybersecurity) to browse catalog records filed under **Cybersecurity & CTF** (the Agent Studies cybersecurity corpus and companion sources, except SEVRA-Bench, which is filed under `agent-security` and `agentic-coding`), filter by keyword, or click **Follow this direction**.
- **CLI:** narrow local catalog search to the direction:

```bash
benchmark-radar search "vulnerability" --direction cybersecurity
benchmark-radar search "reverse engineering" --direction cybersecurity --json
```

`--direction` filters catalog records. As in the Library, `--direction unclassified` finds those without a direction. A direction the Library does not have is an error. Radar records have no direction, so `--scope radar` rejects it and `--scope all` returns catalog records only; use a topic radar (below) for Radar updates.

### 2. Subscribe to the cybersecurity RSS feed

Every Library direction publishes a deterministic RSS 2.0 feed at:

```text
https://benchmark-radar.org/feeds/directions/<direction-id>.xml
```

For cybersecurity, subscribe directly to:

```text
https://benchmark-radar.org/feeds/directions/cybersecurity.xml
```

A feed lists each Radar record once, at its latest event: the day Benchmark Radar first observed it, or its source's latest update. A new event appears as a new entry in your reader, and observing the same unchanged record on a later day adds nothing. The entry's GUID, `event_id` in the JSON output, names the source record that showed the event, so it stays the same when Radar learns later which Zenodo deposit that record belongs to. If a source updates a record twice between two daily builds, only the later update is listed. A feed holds the 50 latest Radar entries and 50 catalog entries, and says how many match in total.

You can also click **RSS feed** next to **Follow this direction** on [/library/?dir=cybersecurity](https://benchmark-radar.org/library/?dir=cybersecurity). Each feed item states its layer (`Catalog` or `Radar`), its freshness status and its publication date when one is known. A Radar item also gives the day Benchmark Radar first observed it. A catalog item gives the day its source was last collected if the catalog has that date. Many records, such as most of those from the Agent Studies list, have none, and their items then leave it out. The catalog records no first-added date.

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

The exported file keeps your terms and names no subscription address, because only the feeds of whole directions are published.

Manage saved radars with `benchmark-radar watch list` and `benchmark-radar watch delete <name>`, or run an ad-hoc radar without saving:

```bash
benchmark-radar watch run --direction cybersecurity --term ctf --days 14
```

`--days 30` covers 30 dates and ends on the latest date in the local data, usually that of the last daily snapshot. The direction trends in the Library end on the day its own source was last collected, which can be weeks earlier, so the two can count different releases for the same number of days. Each section lists 50 entries by default and prints how many more match. `--limit` and `--days` have no upper bound, so passing the printed total lists every match.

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
| Radar sections | `newly_published` | First seen within the window, with a publication date less than one window before that day. |
| Radar sections | `older_newly_added` | First seen within the window, but published earlier than that. |
| Radar sections | `updated` | The source shows a new version: it changed the record after Radar first saw it, or Radar first saw it as a new version of an older paper, Zenodo deposit or repository, or its DOI names a later version, such as `chemrxiv.15011165/v2`. `revised_at` is the time the source gives for that change. For a deposit version that only DataCite listed, it is the time its DOI was registered. |
| Radar sections | `date_unverified` | No verified publication date, so `published_at` is empty. This includes Zenodo records whose deposit is not verified yet, as they can be a later version, records whose source gives only the latest activity, deposits dated only by their creation, DataCite records whose only date is the DOI registration, and Kaggle datasets, whose listing gives only the last update. |

A Radar record is listed when its latest event falls inside the window: its first sighting, or its latest revision. Seeing the same version again is not an event, even if the source then labels it differently, if DataCite registers the DOI of a Zenodo version later than Zenodo listed it, if arXiv lists the paper again as "released" with the same title and abstract, or if a source that gives only a publication date, such as Crossref, OpenAlex or a blog's feed, moves that date. For those sources only a higher version number in the DOI is a revision, so Radar does not show that a journal article or a post was rewritten. `published_at` is the earliest publication date any sighting gave; the date of a new version is not one. Hugging Face Papers sometimes gives the date of a later version. Radar can tell that when arXiv or XBsleepy gave an earlier date for the paper, which it then shows, or when the date is later than the month of the arXiv identifier or than the day arXiv announced a higher number of that month. Without such a sign the date shown can be some days late: of 2,795 papers up to 2026-12-21 this left 51, at most 5 days late and mostly 1. When a source gives no usable date for an arXiv paper, as with a new version or a DataCite record of the paper, `published_at` is the month in its arXiv identifier, such as `2026-08`, and that month counts as its last day. A journal article that links an older arXiv preprint gets the preprint's month too, also when a source adds that link days later. The same holds when a source itself gives only a month, as Agent Studies does for some benchmarks. A paper record that links several arXiv papers, and is on the page of none, keeps the date its source gives.

The arXiv feed does not state a version. It labels most new versions, but it lists others as "released", like a new paper, and it does the same with an old paper that joins another category. Radar cannot tell these two apart, so it calls a "released" paper updated only when its title or abstract changed since the last sighting. Otherwise an older paper that Radar had not seen reads by its age, usually `older_newly_added`, and one it had seen is not listed again. Radar knows that a paper is older when its identifier is from an earlier month, or when arXiv announced a higher number of the same month more than four days before. This leaves two gaps. Radar misses real new versions: at least 425 up to 2026-12-21. And in July 2026, when its snapshots begin, there are no earlier numbers to compare with, so an older paper of that month can show the day of the listing as its publication date.

`published_basis` and `revised_basis` say what the two dates state. `arxiv_announcement` is the day arXiv announced that version, usually one to four days after its submission, because the arXiv feed gives no submission date. `arxiv_identifier_month` is the month described above, `source_month` is a month the source itself gives, `doi_registration` is when DataCite registered the DOI of a new version, which can be later than the change, and `source_date` is a date the source gives. The CLI and RSS name all but the last beside the date.

## What a subtopic term does

A term narrows the direction. It matches whole words, in any case, and a space, an underscore or any dash can join them. Chinese, Japanese, Thai, Lao, Burmese and Khmer put no space between words, and Korean joins particles to them, so a term in one of these is found anywhere in the text. A catalog benchmark must contain it, and a Radar update must contain it or belong to a benchmark that does. For a catalog benchmark, the name, aliases, description, categories and all its Library directions are searched; for a Radar record, the title and summary. The activity tags of the Agent Studies list are not, so a benchmark that uses your word in none of these fields is missed: add a second term for it.

Radar records have no direction of their own. `radar_updates` lists only the ones that share an exact paper, repository or dataset link with a benchmark in the direction, where a paper is known by its arXiv identifier or its DOI, or whose own page is one that such a benchmark links. For a Zenodo deposit, a link to any of its versions counts. A repository that was reviewed as an evaluation harness or a monorepo, such as `openai/simple-evals`, does not count, because its releases are not updates of the benchmarks it runs. For the benchmarks that were [reviewed against Agent Studies](../data/external/agent_studies_cybersecurity_tags.json), the study's own record and the paper, repository, dataset, website and report it gives count too, as the catalog can cite another page. Where it gives a folder of a repository, only that page counts, not the repository. With terms, `radar_term_matches` lists the other Radar records that contain a term, because a new benchmark appears there before the catalog files it. A common word such as "vulnerability" also brings in papers from other fields, so this section is kept apart and is labelled in the CLI and in `--rss` output. The published feeds use no terms and never include it.
