from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urljoin

import yaml

from .authors import contacts_csv
from .authors import survey as author_survey
from .briefing import current_day_snapshot, daily_report_run, generate_daily_briefing
from .daily_top import write_share_block
from .export import DEFAULT_TABLE_LIMIT, write_exports
from .findings import daily_findings
from .kw_bench_store import STORE_FILENAME as KW_BENCH_STORE_FILENAME
from .kw_bench_tracks import DEFAULT_BATCH_SIZE
from .kw_bench_tracks import backfill as backfill_classifications
from .pipeline import _failure_streak_key, run_pipeline, simulate_backfill
from .query_cli import QUERY_COMMANDS, run_query_cli
from .questions import QA_SCHEMA_VERSION, generate_daily_questions
from .report import render_markdown
from .snapshots import (
    load_snapshots,
    migrate_snapshot_history,
    rebuild_dashboard,
    rescore_snapshot_history,
    write_snapshot,
)
from .social import (
    build_insight_sentence,
    build_insight_sentence_zh,
    collect_git_changes,
    load_channels,
    load_post_sample,
    merge_checked,
    render_social_section,
    summarize_repo_changes,
)

DEFAULT_DASHBOARD_OUTPUT = Path("site/data/radar.json")
DEFAULT_FEED_OUTPUT = Path("site/feed.xml")


def _leaderboard_url(dashboard_url: str | None) -> str | None:
    if not dashboard_url:
        return None
    return urljoin(f"{dashboard_url.rstrip('/')}/", "leaderboard/")


def _emit_persistent_source_warnings(run, config: dict) -> None:
    """Raise visible Actions warnings for optional sources that keep failing."""
    if os.getenv("GITHUB_ACTIONS") != "true":
        return
    threshold = max(
        1,
        int(config.get("radar", {}).get("optional_source_failure_warning_runs", 3)),
    )
    required = {
        name
        for name, source_config in config.get("sources", {}).items()
        if source_config.get("enabled", True) and source_config.get("required", False)
    }
    streaks = run.discovery_state.get("source_failure_streaks") or {}

    def emit(health, *, layer: str, required_source: bool = False) -> None:
        streak_key = _failure_streak_key(layer, health)
        streak = int(streaks.get(streak_key, 0) or 0)
        if not health.ok and not required_source and streak >= threshold:
            source = health.source.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
            print(
                "::warning title=Persistent optional source failure::"
                f"{source} has failed for {streak} consecutive runs"
            )

    for health in run.health:
        emit(health, layer="evidence", required_source=health.source in required)
    for health in run.attention_ingest_health:
        emit(health, layer="attention")
    for health in run.producer_health:
        emit(health, layer="producer")


def load_config(path: Path) -> dict:
    with path.open(encoding="utf-8") as handle:
        config = yaml.safe_load(handle)
    # A relative backfill path names a file beside config.yml, wherever the
    # command runs from (#585).
    arxiv = ((config or {}).get("sources") or {}).get("arxiv") or {}
    backfill = arxiv.get("reviewed_backfill")
    if backfill and not Path(backfill).is_absolute():
        arxiv["reviewed_backfill"] = str(path.resolve().parent / backfill)
    return config


def _radar_day(payload: dict) -> str | None:
    # The radar day is the UTC date of the run, not the wall clock of a rerun
    # that crossed midnight.
    if not payload.get("generated_at"):
        return None
    value = str(payload["generated_at"]).replace("Z", "+00:00")
    return datetime.fromisoformat(value).astimezone(UTC).date().isoformat()


def _share_block_for(payload: dict, snapshot_dir: Path) -> dict | None:
    # A snapshot that cannot be read embeds no image rather than blocking the
    # checklist itself.
    day = _radar_day(payload)
    path = snapshot_dir / f"{day}.json"
    if not day or not path.exists():
        return None
    try:
        block = json.loads(path.read_text(encoding="utf-8")).get("share")
    except (OSError, json.JSONDecodeError):
        return None
    return block if block and block.get("cards") else None


def main() -> None:
    if len(sys.argv) > 1 and sys.argv[1] in QUERY_COMMANDS:
        raise SystemExit(run_query_cli(sys.argv[1:]))

    parser = argparse.ArgumentParser(description="Generate a daily AI benchmark and data radar.")
    parser.add_argument(
        "command",
        nargs="?",
        choices=(
            "run",
            "rebuild",
            "backfill",
            "migrate",
            "rescore",
            "simulate-history",
            "export",
            "export-tags",
            "classify",
            "authors",
            "social",
            "share",
            "normalize-catalog",
            "normalize-external",  # Compatibility with installed maintainer scripts.
            "build-data-release",
            "export-hf",
            *sorted(QUERY_COMMANDS),
        ),
        default="run",
        help=(
            "Collect a daily run, rebuild/backfill cumulative data from saved snapshots, "
            "migrate snapshot schemas, rescore stored taxonomy categories against the "
            "current config, simulate missing historical snapshots, export the "
            "Model Card Adoption Rank as standalone citable files, export full-corpus "
            "taxonomy tags, classify canonical "
            "benchmark tracks against the KW-Bench L0-L5 capability rubric, survey "
            "the public profiles of authors behind popular benchmark repositories, "
            "render the daily social post section from the day's evidence and git history, "
            "choose the day's benchmarks to share and record who made them, "
            "or normalize the committed source snapshots and model reports into the shared "
            "benchmark catalog, build the downloadable CLI dataset, or export "
            "the Hugging Face dataset release. Query commands search and inspect "
            "managed local artifacts through the same contract exposed by the local HTTP API."
        ),
    )
    parser.add_argument(
        "--hf-output-dir",
        type=Path,
        default=Path("site/data/hf_dataset"),
        help="Output directory for the Hugging Face dataset export.",
    )
    parser.add_argument(
        "--hf-radar-path",
        type=Path,
        default=None,
        help="Explicit path to radar.json for Hugging Face dataset export.",
    )
    parser.add_argument(
        "--author-output",
        type=Path,
        default=Path("out/benchmark-authors.json"),
        help="Where `authors` writes its shareable survey of public profiles.",
    )
    parser.add_argument(
        "--author-contacts",
        type=Path,
        default=Path("out/benchmark-author-contacts.csv"),
        help=(
            "Where `authors --author-emails` writes harvested commit emails. Kept "
            "out of the survey and untracked: publishing addresses people did not "
            "knowingly share invites spam regardless of intent."
        ),
    )
    parser.add_argument("--author-repo-limit", type=int, default=40)
    parser.add_argument("--author-contributors", type=int, default=20)
    parser.add_argument(
        "--author-emails",
        action="store_true",
        help="Also collect commit emails into the untracked contacts file (issue #156).",
    )
    parser.add_argument("--config", type=Path, default=Path("config.yml"))
    parser.add_argument("--output", type=Path, default=Path("out/report.md"))
    parser.add_argument("--json-output", type=Path, default=Path("out/items.json"))
    parser.add_argument(
        "--social-output",
        type=Path,
        default=Path("out/social.md"),
        help="social only: where the rendered social post section is written.",
    )
    parser.add_argument(
        "--skip-share-images",
        action="store_true",
        help="social only: omit the day's share images, which were not published.",
    )
    parser.add_argument(
        "--items",
        type=Path,
        default=Path("out/items.json"),
        help="social only: the day's evidence records (out/items.json).",
    )
    parser.add_argument(
        "--repo",
        type=Path,
        default=Path("."),
        help="social only: repository whose git history feeds the repo-change sentence.",
    )
    parser.add_argument(
        "--channels",
        type=Path,
        default=None,
        help=(
            "social only, required: the posting playbook YAML (channels and post "
            "sample). It is kept outside this public repository (#1415)."
        ),
    )
    parser.add_argument(
        "--existing-body",
        type=Path,
        default=None,
        help=(
            "social only: body of the already-created issue for this day, so "
            "channels already ticked stay ticked on re-renders."
        ),
    )
    parser.add_argument(
        "--since",
        type=str,
        default=None,
        help="social only: ISO start of the git window (defaults to 24 hours ago).",
    )
    parser.add_argument(
        "--until",
        type=str,
        default=None,
        help="social only: ISO end of the git window (defaults to now).",
    )
    parser.add_argument("--snapshot-dir", type=Path, default=Path("data/snapshots"))
    parser.add_argument("--dashboard-output", type=Path, default=DEFAULT_DASHBOARD_OUTPUT)
    parser.add_argument(
        "--feed-output",
        type=Path,
        default=None,
        help=(
            "Public RSS feed generated from the daily snapshot history. Defaults to "
            "site/feed.xml when the default dashboard output is used; custom dashboard "
            "builds publish no feed unless this option is passed."
        ),
    )
    parser.add_argument(
        "--model-cards",
        type=Path,
        default=Path("data/model_cards.yml"),
        help=(
            "Model report registry supplying catalog documents and citations "
            "(issue #83). Normalization requires a valid registry."
        ),
    )
    parser.add_argument(
        "--benchmark-scores",
        type=Path,
        default=None,
        help=(
            "Curated score observations powering the saturation reading (issue "
            "#91). Every row cites a document registered in the model-card "
            "registry; benchmark-owned sources must be added under its "
            "source_documents list rather than only inside the score file. This "
            "defaults to data/benchmark_scores.yml only when --model-cards is "
            "also the default. Pass it explicitly to pair scores with a custom "
            "registry; omit it there for an adoption-only rebuild."
        ),
    )
    parser.add_argument(
        "--export-dir",
        type=Path,
        default=Path("site/data"),
        help=(
            "export only: directory for the standalone leaderboard artifacts "
            "(issue #88). Defaults inside the published site so the JSON, CSV, "
            "Markdown table, and Shields badge endpoint are fetchable at a "
            "stable URL rather than only reachable from a release asset."
        ),
    )
    parser.add_argument(
        "--export-table-limit",
        type=int,
        default=DEFAULT_TABLE_LIMIT,
        help=(
            "export only: rows in the paste-ready Markdown table. 0 emits every "
            "tracked benchmark; the truncation is always stated in the output."
        ),
    )
    parser.add_argument(
        "--tags-output",
        type=Path,
        default=Path("site/data/benchmark-tags.json"),
        help="export-tags only: generated full-corpus taxonomy tag output.",
    )
    parser.add_argument(
        "--target-count",
        type=int,
        default=30,
        help=(
            "simulate-history only: total snapshot files to reach (issue #35's "
            "30-replay coverage), counting real snapshots already on disk."
        ),
    )
    parser.add_argument(
        "--kw-bench-store",
        type=Path,
        default=Path("data") / KW_BENCH_STORE_FILENAME,
        help=(
            "KW-Bench L0-L5 classification layer (issue #153). Append-only JSONL "
            "keyed by canonical artifact and track. Read by every rebuild to "
            "publish the shadow capability layer; written by `classify`."
        ),
    )
    parser.add_argument(
        "--kw-bench-batch-size",
        type=int,
        default=DEFAULT_BATCH_SIZE,
        help=(
            "classify only: tracks per committed batch. Work is durable per "
            "batch, so an interrupted run keeps everything already written."
        ),
    )
    parser.add_argument(
        "--kw-bench-limit",
        type=int,
        default=None,
        help=(
            "classify only: stop after this many tracks that still need work. "
            "Bounds a first backfill pass; the next run picks up where it "
            "stopped rather than re-selecting the same prefix."
        ),
    )
    parser.add_argument(
        "--kw-bench-refresh-after",
        default=None,
        help=(
            "classify only: re-extract tracks classified before this ISO "
            "timestamp. An upstream README edit that leaves a track's metadata "
            "unchanged is invisible to the cache by design, since detecting it "
            "means fetching the source; this is how those are picked up."
        ),
    )
    args = parser.parse_args()
    feed_output = args.feed_output
    if feed_output is None and args.dashboard_output == DEFAULT_DASHBOARD_OUTPUT:
        feed_output = DEFAULT_FEED_OUTPUT

    if args.command in {"normalize-catalog", "normalize-external"}:
        # Deliberately separate from `run` and `export`: the crawl snapshots are
        # immutable committed files, so regenerating the catalog does not need a
        # collection pass and a collection pass must not silently reshape it.
        from .benchmark_scores import DEFAULT_SCORES_PATH, load_scores
        from .catalog import (
            DEFAULT_OUTPUT_DIR,
            build_benchmark_index,
            normalize_snapshot,
            snapshot_source,
            write_benchmark_index,
            write_catalog,
        )
        from .catalog_audits import apply_benchmark_audits, load_benchmark_audits
        from .catalog_authors import apply_benchmark_authors, load_benchmark_authors
        from .catalog_dates import apply_benchmark_dates, load_benchmark_dates
        from .catalog_evidence import attach_evidence, document_registry
        from .catalog_institutions import (
            apply_benchmark_institutions,
            load_benchmark_institutions,
        )
        from .catalog_opencompass import normalize_opencompass
        from .catalog_reports import apply_radar_identity, normalize_reports
        from .leaderboard_snapshots import DEFAULT_SNAPSHOTS_PATH
        from .leaderboard_snapshots import load_snapshots as load_crawl_snapshots
        from .model_cards import load_registry

        # One loop over every registered crawl, one normalizer, one output
        # shape. Adding a source is a registry entry plus a line in SOURCES,
        # never a second module with its own record shape to keep in step.
        crawled = load_crawl_snapshots(DEFAULT_SNAPSHOTS_PATH)
        normalized = [
            normalize_snapshot(snapshot)
            for snapshot in crawled["snapshots"]
            if snapshot_source(snapshot["id"]) is not None
        ]
        normalized.append(
            normalize_reports(
                load_registry(args.model_cards),
                load_scores(args.benchmark_scores or DEFAULT_SCORES_PATH),
            )
        )

        opencompass_snapshot = next(
            (item for item in crawled["snapshots"] if item["id"] == "opencompass_hub_2026-08-17"),
            None,
        )
        if opencompass_snapshot is None:
            raise ValueError("OpenCompass catalog snapshot is missing from the registry")
        opencompass = normalize_opencompass(catalog_snapshot=opencompass_snapshot)

        # Records, series and observations from every crawl travel together but
        # never merge: keys are namespaced per source, and a shard files its
        # rows under the record's own source name.
        all_series = [item for result in normalized for item in result["score_series"]]
        all_observations = [item for result in normalized for item in result["score_observations"]]
        series_by_key = {row["key"]: row for row in all_series}
        raw_records = [
            item for result in normalized for item in result["source_records"]
        ] + opencompass["source_records"]
        date_facts = load_benchmark_dates(raw_records)
        author_facts = load_benchmark_authors(raw_records)
        institution_facts = load_benchmark_institutions(raw_records)
        audit_facts = load_benchmark_audits(raw_records)
        from .catalog_overrides import (
            apply_llm_stats_identity_overrides,
            apply_opencompass_overrides,
            load_llm_stats_identity_overrides,
            load_opencompass_overrides,
            overridden_validation,
        )
        from .catalog_slugs import (
            apply_benchmark_slugs,
            load_benchmark_slugs,
            load_legacy_benchmark_slugs,
            resolve_benchmark_slugs,
        )

        # llm-stats itself carries no benchmark provenance. Its raw records
        # above remain the input to candidate generation; separately reviewed
        # facts are applied before source records, the index, and shards are
        # written so the product actually receives them.
        overrides = load_llm_stats_identity_overrides(raw_records)
        # The hub card's publishOrg is who published the card; a reviewed row
        # can credit who made the benchmark instead (#599).
        opencompass["source_records"] = apply_opencompass_overrides(
            opencompass["source_records"], load_opencompass_overrides(raw_records)
        )
        opencompass["source_records"] = apply_benchmark_audits(
            apply_benchmark_dates(opencompass["source_records"], date_facts), audit_facts
        )
        enriched_normalized = []
        for result in normalized:
            enriched = dict(result)
            if result["validation"]["source"] == "llm_stats":
                enriched["source_records"] = apply_llm_stats_identity_overrides(
                    result["source_records"], overrides
                )
                enriched["validation"] = overridden_validation(
                    result["validation"], enriched["source_records"], overrides
                )
            enriched["source_records"] = apply_benchmark_dates(
                enriched["source_records"], date_facts
            )
            enriched["source_records"] = apply_benchmark_authors(
                enriched["source_records"], author_facts
            )
            enriched["source_records"] = apply_benchmark_institutions(
                enriched["source_records"], institution_facts
            )
            enriched["source_records"] = apply_benchmark_audits(
                enriched["source_records"], audit_facts
            )
            if result["validation"]["source"] == "model_reports":
                enriched["source_records"] = apply_radar_identity(enriched["source_records"])
            enriched_normalized.append(enriched)

        # Assign immutable SEO slugs across the combined enriched population
        # before evidence attachment and disk writes so every artifact shares
        # the exact same frozen slug (#1537).
        persisted_slugs = load_benchmark_slugs(allow_missing=True)
        legacy_slugs = load_legacy_benchmark_slugs()
        slug_map = resolve_benchmark_slugs(
            [item for result in enriched_normalized for item in result["source_records"]]
            + opencompass["source_records"],
            persisted_slugs,
            legacy_slugs.values(),
        )
        opencompass["source_records"] = attach_evidence(
            apply_benchmark_slugs(opencompass["source_records"], slug_map, legacy_slugs), [], []
        )
        DEFAULT_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        (DEFAULT_OUTPUT_DIR / "opencompass_source_records.jsonl").write_text(
            "".join(
                json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n"
                for row in opencompass["source_records"]
            ),
            encoding="utf-8",
        )
        for enriched in enriched_normalized:
            enriched["source_records"] = attach_evidence(
                apply_benchmark_slugs(enriched["source_records"], slug_map, legacy_slugs),
                enriched["score_series"],
                enriched["score_observations"],
            )
        normalized = enriched_normalized
        for result in normalized:
            write_catalog(result)
        all_records = [
            item for result in normalized for item in result["source_records"]
        ] + opencompass["source_records"]

        from .catalog_identity import (
            DEFAULT_CANDIDATES_PATH,
            apply_inherited_identity,
            build_identity_candidates,
            load_identity,
            write_identity_candidates,
        )
        from .catalog_shards import write_shards

        # Regenerate the review candidates every run so a recrawl surfaces new
        # collisions, but never touch identity.yml: that file is promoted by
        # hand, and the candidates only feed that review. Candidates are built
        # from the raw records, before inheritance, so a borrowed anchor never
        # manufactures a machine candidate.
        candidates = build_identity_candidates(raw_records)
        write_identity_candidates(candidates, DEFAULT_CANDIDATES_PATH)

        # Resolve the reviewed join, then let a record in an `equivalent` group
        # show its donor's identity. The index and shards render the resolved
        # records; the raw records above stay the honest source-level state.
        identity = load_identity(all_records)
        resolved_records = apply_inherited_identity(all_records, identity)
        resolved_records = attach_evidence(resolved_records, all_series, all_observations)
        from .benchmark_axes import (
            assign_benchmark_axes,
            attach_benchmark_axes,
            load_axis_lexicon,
            load_axis_reviews,
        )

        # Read from each source's own record, so borrowed identity never moves
        # a benchmark on the axes (#1815).
        axes, axes_report = assign_benchmark_axes(
            all_records, load_axis_lexicon(), load_axis_reviews(all_records)
        )
        resolved_records = attach_benchmark_axes(resolved_records, axes)
        inherited_count = sum(1 for row in resolved_records if "identity_inheritance" in row)

        # One index over every source, one row per source record. Two sources
        # describing the same benchmark stay two rows until identity.yml says
        # otherwise under human review.
        from .library_directions import (
            assign_library_directions,
            library_taxonomy,
            load_direction_reviews,
            load_library_directions,
        )

        # Directions join on the raw records: an artifact a record only borrows
        # through identity inheritance must not become its own join anchor.
        library_document = load_library_directions()
        directions = assign_library_directions(
            all_records, library_document, identity.equivalent_groups, load_direction_reviews()
        )
        from .library_signals import assign_library_signals, load_library_signals

        signals = assign_library_signals(all_records, load_library_signals())
        from .paper_citations import (
            assign_paper_citations,
            load_paper_citations,
            paper_citations_source,
        )

        # Raw records, as for the signals: a paper a record only borrows through
        # identity inheritance is not its own paper.
        citations_document = load_paper_citations()
        citations = assign_paper_citations(all_records, citations_document)
        index = build_benchmark_index(
            resolved_records,
            series_by_key,
            all_observations,
            directions_by_key=directions,
            signals_by_key=signals,
            citations_by_key=citations,
        )
        index_path = write_benchmark_index(
            index,
            Path("site/data/benchmark-index.json"),
            documents=document_registry(resolved_records),
            library_taxonomy=library_taxonomy(library_document),
            paper_citations_source=paper_citations_source(citations_document),
        )

        shard_report = write_shards(
            resolved_records,
            identity=identity,
            series=all_series,
            observations=all_observations,
        )

        from .site_pages import DEFAULT_SHARD_DIR, write_benchmark_pages

        pages_report = write_benchmark_pages(DEFAULT_SHARD_DIR, card_site_dir=Path("site"))

        oc_report = opencompass["validation"]
        for result in normalized:
            report = result["validation"]
            print(
                f"{report['source']}: {report['source_record_count']} benchmarks, "
                f"{report['score_observation_count']} score observations"
            )
        print(
            f"opencompass: {oc_report['source_record_count']} benchmarks, "
            f"openness {oc_report['openness_status_counts']}\n"
            f"index: {len(index)} searchable records -> {index_path}\n"
            f"shards: {shard_report['shard_count']} files, "
            f"{shard_report['total_bytes'] / 1024:.0f} KiB -> {shard_report['output_dir']}\n"
            f"benchmark pages: {pages_report['page_count']} files "
            f"({pages_report['noindex_count']} noindex, not in the sitemap) "
            f"-> {pages_report['output_dir']}\n"
            f"card lookup: {pages_report['card']['key_count']} links, "
            f"{pages_report['card']['benchmark_count']} benchmarks -> "
            f"{pages_report['card']['lookup_path']}\n"
            f"identity candidates: {candidates['equivalent_candidate_count']} anchor-backed, "
            f"{candidates['name_only_count']} name-only, "
            f"{candidates['same_source_name_only_count']} same-source name-only "
            f"-> {DEFAULT_CANDIDATES_PATH}\n"
            f"benchmark axes: {axes_report['basis']}\n"
            f"axes waiting for a review: {len(axes_report['unlabelled'])} records without labels, "
            f"{len(axes_report['agent_candidates'])} that mention agents or name only a topic, "
            f"{len(axes_report['input_candidates'])} that name generated media, "
            f"unmapped labels {axes_report['unmapped_labels']}\n"
            f"identity inherited: {inherited_count} records show a reviewed donor's identity\n"
            f"llm-stats identity overrides: {overrides.validation['override_count']} reviewed "
            f"records, {overrides.validation['resolution_status_counts']['resolved']} resolved\n"
            f"catalog written to {DEFAULT_OUTPUT_DIR}"
        )
        return

    if args.command == "build-data-release":
        from .data_release import build_data_release
        from .query import QueryPaths

        manifest = build_data_release(paths=QueryPaths())
        print(
            f"CLI data release: {manifest['data_version']} "
            f"({manifest['benchmark_count']} benchmarks, "
            f"{manifest['snapshot_count']} snapshots)"
        )
        return

    if args.command == "export-hf":
        from .hf_dataset import export_hf_dataset
        from .query import QueryPaths

        res = export_hf_dataset(
            output_dir=args.hf_output_dir,
            paths=QueryPaths(),
            radar_path=args.hf_radar_path,
        )
        print(
            f"Hugging Face dataset exported to {res.export_dir}:\n"
            f"  - catalog: {res.catalog_count} benchmarks\n"
            f"  - scores: {res.scores_count} score observations\n"
            f"  - radar_artifacts: {res.artifacts_count} artifacts\n"
            f"  - radar_observations: {res.observations_count} observations"
        )
        return

    if args.command == "export-tags":
        from .benchmark_tags import write_tags

        result = write_tags(args.snapshot_dir, args.tags_output)
        print(
            f"Benchmark tags: {result['record_count']} deduplicated records -> {args.tags_output}"
        )
        return

    if args.command == "authors":
        result = author_survey(
            load_snapshots(args.snapshot_dir),
            repo_limit=args.author_repo_limit,
            per_repo=args.author_contributors,
            include_emails=args.author_emails,
        )
        report = result["report"]
        args.author_output.parent.mkdir(parents=True, exist_ok=True)
        args.author_output.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(
            f"Surveyed {report['repository_count']} popular repositories and "
            f"{report['author_count']} contributors"
        )
        print(f"  {report['data_author_count']} describe data work in their own profile")
        print(f"  report: {args.author_output}")
        if result["contacts"]:
            # Untracked by design: a committed list of harvested addresses is a
            # spam vector no matter why it was gathered.
            args.author_contacts.parent.mkdir(parents=True, exist_ok=True)
            args.author_contacts.write_text(contacts_csv(result["contacts"]), encoding="utf-8")
            print(f"  contacts: {args.author_contacts} (gitignored, {len(result['contacts'])})")
        for failure in report["failures"][:5]:
            print(f"  ::warning:: {failure}")
        return

    if args.command == "classify":
        summary = backfill_classifications(
            load_snapshots(args.snapshot_dir),
            store_path=args.kw_bench_store,
            classified_at=datetime.now(UTC).isoformat(),
            batch_size=args.kw_bench_batch_size,
            limit=args.kw_bench_limit,
            refresh_before=args.kw_bench_refresh_after,
        )
        dashboard = rebuild_dashboard(
            args.snapshot_dir,
            args.dashboard_output,
            feed_output=feed_output,
            registry_path=args.model_cards,
            scores_path=args.benchmark_scores,
            kw_bench_store_path=args.kw_bench_store,
        )
        # One record per model from the shared catalog, with every reporting
        # source attached. Consumers never need to join source registries.
        from .catalog_shards import DEFAULT_SHARD_DIR
        from .models_registry import DEFAULT_REGISTRY_OUTPUT, write_model_registry

        registry_report = write_model_registry(
            args.dashboard_output, DEFAULT_SHARD_DIR, DEFAULT_REGISTRY_OUTPUT
        )
        print(
            f"models: {registry_report['model_count']} "
            f"from {len(registry_report['source_counts'])} sources -> {DEFAULT_REGISTRY_OUTPUT}"
        )
        # The Models matrix: each registry model's best reported score per
        # record, from the same shards.
        from .model_scores import DEFAULT_SCORES_OUTPUT, write_model_scores

        scores_report = write_model_scores(DEFAULT_SHARD_DIR, DEFAULT_SCORES_OUTPUT)
        print(
            f"model scores: {scores_report['models']} models on "
            f"{scores_report['benchmarks']} records -> {DEFAULT_SCORES_OUTPUT}"
        )

        report = dashboard["kw_bench"]["coverage"]
        print(
            f"Derived {summary['tracks_derived']} canonical tracks against KW-Bench "
            f"{summary['kw_bench_version']} (extractor: {summary['extractor']})"
        )
        print(
            f"  classified {summary['classified']}, reused {summary['reused_from_cache']} "
            f"from cache, {summary['superseded']} superseded"
        )
        for level, count in report["level_counts"].items():
            print(f"  {level:14s} {count}")
        rate = report["classified_rate"]
        print(
            "  coverage      "
            + (f"{rate:.1%} of tracks carry a level" if rate is not None else "no tracks yet")
        )
        if report["awaiting_human_review"]:
            print(
                f"  {report['awaiting_human_review']} record(s) await human review "
                "and are withheld from published counts"
            )
        return

    if args.command in {"rebuild", "backfill"}:
        data = rebuild_dashboard(
            args.snapshot_dir,
            args.dashboard_output,
            feed_output=feed_output,
            registry_path=args.model_cards,
            scores_path=args.benchmark_scores,
            kw_bench_store_path=args.kw_bench_store,
        )
        action = "Backfilled" if args.command == "backfill" else "Rebuilt"
        print(f"{action} {args.dashboard_output} from {data['snapshot_count']} daily snapshots")
        return

    if args.command == "share":
        # Runs in its own job after the snapshot is persisted, so a slow lookup
        # can never cost the day its evidence. The cards' choice and creators
        # are committed into that snapshot, and every render reads them
        # instead of the network.
        payload = json.loads(args.items.read_text(encoding="utf-8"))
        day = _radar_day(payload)
        block = write_share_block(args.snapshot_dir, day) if day else None
        if block:
            print(f"Recorded {len(block['cards'])} share cards for {day} ({block['basis']})")
        else:
            print(f"No share cards for {day or 'an undated run'}")
        return

    if args.command == "social":
        # Config-independent: dispatched before load_config so the command
        # works against explicit --items/--repo/--channels paths outside the
        # repository without needing an unrelated radar config.yml.
        if args.channels is None:
            parser.error("social needs --channels <playbook.yml>")
        items: list[dict] = []
        share_block = None
        if args.items.exists():
            payload = json.loads(args.items.read_text(encoding="utf-8"))
            items = payload.get("evidence_items") or []
            if not args.skip_share_images:
                share_block = _share_block_for(payload, args.snapshot_dir)
        now = datetime.now(UTC)
        until = args.until or now.isoformat()
        since = args.since or (now - timedelta(hours=24)).isoformat()
        changes = collect_git_changes(args.repo, since, until)
        repo_sentence, commit_subjects = summarize_repo_changes(changes)
        section = render_social_section(
            build_insight_sentence(items),
            repo_sentence,
            commit_subjects,
            load_channels(args.channels, daily_only=False),
            post_sample=load_post_sample(args.channels),
            today=now.date(),
            share=share_block,
            insight_zh=build_insight_sentence_zh(items),
        )
        if args.existing_body and args.existing_body.exists():
            section = merge_checked(section, args.existing_body.read_text(encoding="utf-8"))
        args.social_output.parent.mkdir(parents=True, exist_ok=True)
        args.social_output.write_text(section + "\n", encoding="utf-8")
        print(
            f"Wrote {args.social_output} from {len(items)} evidence items "
            f"and {len(changes)} commits"
        )
        return

    config = load_config(args.config)

    if args.command == "export":
        dashboard_url = config.get("publish", {}).get("dashboard_url")
        # The leaderboard page rather than the dashboard root: a reader
        # arriving from a cited CSV is looking for the ranking, and the root
        # opens on the daily Today list instead.
        source_url = _leaderboard_url(dashboard_url)
        written = write_exports(
            args.export_dir,
            # 0 means "no limit" on a command line, where passing None is not
            # expressible. Negative values collapse to the same intent rather
            # than silently producing an empty table through a slice.
            table_limit=(None if args.export_table_limit <= 0 else args.export_table_limit),
            source_url=source_url,
        )
        for name in sorted(written):
            print(f"Wrote {written[name]}")
        return

    if args.command == "simulate-history":
        existing = load_snapshots(args.snapshot_dir)
        existing_dates = {snapshot["date"] for snapshot in existing}
        missing = max(0, args.target_count - len(existing))
        earliest = (
            datetime.fromisoformat(min(existing_dates)).replace(tzinfo=UTC)
            if existing_dates
            else datetime.now(UTC)
        )
        dates = []
        for day_offset in range(missing, 0, -1):
            candidate = earliest - timedelta(days=day_offset)
            if candidate.date().isoformat() not in existing_dates:
                dates.append(candidate)
        if not dates:
            print(f"Already have {len(existing)} snapshots, target is {args.target_count}")
            return
        runs = simulate_backfill(
            config,
            dates,
            previous_snapshot=existing[0] if existing else None,
        )
        # Every connector here is recency-sorted with no per-day cursor
        # (GitHub's search API, HF Hub's `sort=lastModified`), so one broad
        # fetch structurally favors the days nearest today and thins out fast
        # going further back. A day with nothing after that thinning point is
        # not "confirmed empty," it is "not reached" -- publishing it as a
        # zero-item snapshot would misrepresent history rather than admit the
        # gap, so it is skipped and reported rather than written.
        written = [run for run in runs if run.items]
        skipped = len(runs) - len(written)
        for run in written:
            write_snapshot(run, args.snapshot_dir)
        dashboard = rebuild_dashboard(
            args.snapshot_dir,
            args.dashboard_output,
            feed_output=feed_output,
            registry_path=args.model_cards,
            scores_path=args.benchmark_scores,
            kw_bench_store_path=args.kw_bench_store,
        )
        print(
            f"Simulated {len(written)} historical snapshots with coverage "
            f"({skipped} of {len(runs)} candidate days had no reachable records and were "
            "skipped rather than published empty; arXiv excluded from simulation, see issue "
            f"#35 known limitations); {dashboard['snapshot_count']} total daily snapshots"
        )
        return
    if args.command == "rescore":
        summary = rescore_snapshot_history(config, args.snapshot_dir)
        dashboard = rebuild_dashboard(
            args.snapshot_dir,
            args.dashboard_output,
            feed_output=feed_output,
            registry_path=args.model_cards,
            scores_path=args.benchmark_scores,
            kw_bench_store_path=args.kw_bench_store,
        )
        print(
            f"Rescored {summary['snapshots']} snapshots against taxonomy "
            f"{summary['taxonomy_version']}; "
            f"{summary['records_changed']} records changed category"
        )
        for category in sorted({*summary["before"], *summary["after"]}):
            was = summary["before"].get(category, 0)
            now_count = summary["after"].get(category, 0)
            marker = "" if was == now_count else f"  <- was {was}"
            print(f"  {category:14s} {now_count}{marker}")
        if summary["schema_migrated"]:
            print(
                f"Note: {len(summary['schema_migrated'])} snapshot(s) were also upgraded "
                f"from an older schema: {', '.join(summary['schema_migrated'])}"
            )
        print(f"Rebuilt {args.dashboard_output} from {dashboard['snapshot_count']} snapshots")
        return
    if args.command == "migrate":
        snapshots = migrate_snapshot_history(config, args.snapshot_dir)
        dashboard = rebuild_dashboard(
            args.snapshot_dir,
            args.dashboard_output,
            feed_output=feed_output,
            registry_path=args.model_cards,
            scores_path=args.benchmark_scores,
            kw_bench_store_path=args.kw_bench_store,
        )
        print(
            f"Migrated {len(snapshots)} snapshots to schema {dashboard['schema_version']} "
            f"and rebuilt {args.dashboard_output}"
        )
        return

    snapshots = load_snapshots(args.snapshot_dir)
    run = run_pipeline(
        config,
        previous_snapshot=snapshots[-1] if snapshots else None,
        snapshots=snapshots,
    )
    _emit_persistent_source_warnings(run, config)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.json_output.parent.mkdir(parents=True, exist_ok=True)
    dashboard_url = config.get("publish", {}).get("dashboard_url")
    issue_item_limit = config.get("radar", {}).get("issue_item_limit")
    daily_snapshot = current_day_snapshot(snapshots, run)
    report_run = daily_report_run(daily_snapshot, run)
    today = run.generated_at.astimezone(UTC).date().isoformat()
    history = [*(s for s in snapshots if s["date"] != today), daily_snapshot]
    try:
        deterministic_findings = daily_findings(history, config)
    except Exception as error:  # a briefing input must never cost the snapshot
        print(f"::warning title=Deterministic findings skipped::{type(error).__name__}: {error}")
        deterministic_findings = []
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    briefing_required = os.getenv("OPENAI_BRIEFING_REQUIRED", "").lower() in {
        "1",
        "true",
        "yes",
    }
    # Issue #231: optional Simplified Chinese rendering of the day's GPT prose,
    # one extra call each. Each flag is independent of its generation flag, so
    # a run can translate the briefing without translating the Q&A and vice
    # versa. A failed translation never fails the run: the zh fields are absent
    # and the dashboard shows English.
    briefing_zh = os.getenv("OPENAI_BRIEFING_ZH", "").lower() in {"1", "true", "yes"}
    questions_zh = os.getenv("OPENAI_QUESTIONS_ZH", "").lower() in {"1", "true", "yes"}
    daily_briefing = deterministic_findings
    briefing_metadata: dict = {
        "generator": "deterministic-fallback",
        "reason": "OPENAI_API_KEY is not configured",
    }
    if api_key:
        try:
            generated = generate_daily_briefing(
                history,
                daily_snapshot,
                deterministic_findings,
                api_key,
                model=os.getenv("OPENAI_BRIEFING_MODEL", "").strip() or "gpt-5.6",
                translate_zh=briefing_zh,
            )
            daily_briefing = generated.bullets
            briefing_metadata = generated.metadata
        except Exception as error:  # enrichment must never cost the snapshot
            if briefing_required:
                raise RuntimeError(f"required OpenAI briefing failed: {error}") from error
            briefing_metadata["reason"] = f"{type(error).__name__}: {error}"
            print(f"::warning title=GPT briefing fell back::{error}")
    elif briefing_required:
        raise RuntimeError("OPENAI_BRIEFING_REQUIRED is true but OPENAI_API_KEY is missing")
    # merge_snapshots keeps an earlier pass's GPT briefing over a fallback, so
    # the report and items.json must show that same briefing for the day.
    stored_briefing = next(
        (s.get("briefing") or {} for s in snapshots if s.get("date") == today), {}
    )
    if briefing_metadata.get("generator") == "deterministic-fallback" and stored_briefing.get(
        "generator"
    ) not in (None, "deterministic-fallback"):
        daily_briefing = list(stored_briefing.get("bullets") or [])
        briefing_metadata = {
            key: value for key, value in stored_briefing.items() if key not in {"date", "bullets"}
        }

    # The daily Q&A is opt-in: it costs one API call per question group. By
    # default a failure here must never cost the run its briefing or its
    # snapshot, but OPENAI_QUESTIONS_REQUIRED lets production demand it the
    # same way OPENAI_BRIEFING_REQUIRED demands the briefing.
    questions_enabled = os.getenv("OPENAI_QUESTIONS", "").lower() in {"1", "true", "yes"}
    questions_required = os.getenv("OPENAI_QUESTIONS_REQUIRED", "").lower() in {
        "1",
        "true",
        "yes",
    }
    daily_questions: dict | None = None
    if questions_enabled and api_key:
        try:
            daily_questions = generate_daily_questions(
                history,
                daily_snapshot,
                deterministic_findings,
                api_key,
                model=os.getenv("OPENAI_BRIEFING_MODEL", "").strip() or "gpt-5.6",
                config=config,
                translate_zh=questions_zh,
            )
        except Exception as error:  # enrichment must never cost the snapshot
            if questions_required:
                raise RuntimeError(f"required daily questions failed: {error}") from error
            print(f"::warning title=Daily questions skipped::{error}")
            daily_questions = {
                "schema_version": QA_SCHEMA_VERSION,
                "date": today,
                "status": "error",
                "reason": f"{type(error).__name__}: {error}",
            }
    elif questions_required:
        raise RuntimeError(
            "OPENAI_QUESTIONS_REQUIRED is true but OPENAI_QUESTIONS is not enabled "
            "or OPENAI_API_KEY is missing"
        )
    elif not questions_enabled:
        daily_questions = {
            "schema_version": QA_SCHEMA_VERSION,
            "date": today,
            "status": "disabled",
            "reason": "OPENAI_QUESTIONS is not enabled",
        }
    elif not api_key:
        # Enrichment was asked for but the key is gone: production must not
        # pass green day after day on fallbacks without saying so.
        print(
            "::warning title=OpenAI key missing::OPENAI_QUESTIONS is enabled but "
            "OPENAI_API_KEY is empty; the briefing fell back and Q&A was skipped"
        )
        daily_questions = {
            "schema_version": QA_SCHEMA_VERSION,
            "date": today,
            "status": "disabled",
            "reason": "OPENAI_API_KEY is not configured",
        }

    # Attach before writing so the snapshot, the dashboard payload, and the
    # Markdown report all describe the same briefing.
    run.daily_briefing = daily_briefing
    run.daily_briefing_metadata = briefing_metadata
    run.daily_questions = daily_questions
    snapshot_path = write_snapshot(run, args.snapshot_dir)
    # An optional failure must merge as nongenerated, not as stale pre-read answers.
    # Render the Q&A that the writer actually preserved from an intervening pass.
    committed_snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
    report_run = daily_report_run(committed_snapshot, run)
    daily_questions = committed_snapshot.get("questions")
    args.output.write_text(
        render_markdown(
            report_run,
            dashboard_url=dashboard_url,
            issue_item_limit=int(issue_item_limit) if issue_item_limit else None,
            daily_briefing=daily_briefing,
            daily_briefing_metadata=briefing_metadata,
            daily_questions=daily_questions,
        ),
        encoding="utf-8",
    )
    args.json_output.write_text(
        json.dumps(
            {
                # The report and snapshot describe the merged UTC-day union, not
                # the latest pass alone: a same-day rerun must not replace the
                # day's evidence with a subset (issue #88 social insight reads
                # this file).
                "generated_at": report_run.generated_at.isoformat(),
                "since": report_run.since.isoformat(),
                "evidence_items": [item.to_dict() for item in report_run.items],
                "attention": {
                    "observations": [item.to_dict() for item in report_run.attention],
                },
                "ingest_health": [
                    health.to_dict() for health in [*run.health, *run.attention_ingest_health]
                ],
                "producer_health": [health.to_dict() for health in run.producer_health],
                "selection": report_run.selection,
                **(
                    {"benchmark_attention": report_run.benchmark_attention}
                    if report_run.benchmark_attention
                    else {}
                ),
                # Day-scoped like the evidence above: the briefing describes the
                # whole UTC day and is shared by every pass over it. Omitted
                # when the day has none.
                **(
                    {
                        "briefing": {
                            "date": today,
                            "bullets": daily_briefing,
                            **briefing_metadata,
                        }
                    }
                    if daily_briefing
                    else {}
                ),
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    # The snapshot above is the day's record; Deploy Dashboard rebuilds the
    # site from snapshots on its own, so a failure here must not lose it.
    try:
        dashboard = rebuild_dashboard(
            args.snapshot_dir,
            args.dashboard_output,
            feed_output=feed_output,
            registry_path=args.model_cards,
            scores_path=args.benchmark_scores,
            kw_bench_store_path=args.kw_bench_store,
        )
    except Exception as error:
        print(f"::warning title=Dashboard rebuild skipped::{type(error).__name__}: {error}")
        print(f"Wrote {len(run.items)} items and snapshot {snapshot_path}")
        return
    print(
        f"Wrote {len(run.items)} items, snapshot {snapshot_path}, and dashboard data "
        f"for {dashboard['snapshot_count']} days"
    )


if __name__ == "__main__":
    main()
