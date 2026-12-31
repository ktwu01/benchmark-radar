"""CLI commands for local Benchmark Radar discovery."""

from __future__ import annotations

import argparse
import codecs
import io
import json
import logging
import os
import stat
import sys
import tempfile
import uuid
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from .citation import cite_reminder
from .data_store import DEFAULT_MANIFEST_URL, DataStore, default_data_home
from .query import (
    SEARCH_AXES,
    SEARCH_SCOPES,
    SEARCH_SORTS,
    SEARCH_VIEWS,
    QueryError,
    QueryPaths,
    QueryService,
    error_payload,
    validate_search_query,
)
from .query_http import serve_query_api
from .related_work import ManuscriptContext, append_missing_bibtex
from .topic_radar import (
    DEFAULT_LIMIT as TOPIC_RADAR_DEFAULT_LIMIT,
)
from .topic_radar import (
    DEFAULT_WINDOW_DAYS as TOPIC_RADAR_DEFAULT_DAYS,
)
from .topic_radar import (
    SavedRadarStore,
    radar_date_text,
    render_topic_radar_rss,
)

QUERY_COMMANDS = frozenset(
    {
        "init",
        "sync",
        "search",
        "show",
        "trace",
        "recent",
        "watch",
        "status",
        "serve",
        "mcp",
        "related-work",
    }
)
RELATED_WORK_FORMATS = ("latex", "bibtex", "markdown", "review")


def _data_parent() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--data-dir", type=Path, default=None)
    parser.add_argument("--index", type=Path, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--shards", type=Path, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--snapshots", type=Path, default=None, help=argparse.SUPPRESS)
    return parser


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="benchmark-radar",
        description="Search the local Benchmark Radar catalog and daily Radar history.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    data_parent = _data_parent()

    init = subparsers.add_parser("init", help="Download and verify the current dataset.")
    init.add_argument("--data-dir", type=Path, default=None)
    init.add_argument("--manifest-url", default=DEFAULT_MANIFEST_URL)
    init.add_argument("--json", action="store_true")

    sync = subparsers.add_parser("sync", help="Update an initialized local dataset.")
    sync.add_argument("--data-dir", type=Path, default=None)
    sync.add_argument("--json", action="store_true")

    search = subparsers.add_parser(
        "search", parents=[data_parent], help="Search benchmark catalog and Radar records."
    )
    # Issue #421: the request shows the query as `--query "..."`. Accept that
    # form alongside the positional one; giving both with different values is
    # an error, not a silent pick.
    search.add_argument("query", nargs="?", default=None)
    search.add_argument("--query", dest="query_flag", default=None)
    search.add_argument("--scope", choices=SEARCH_SCOPES, default="catalog")
    search.add_argument("--limit", type=int, default=20)
    search.add_argument(
        "--sort",
        choices=SEARCH_SORTS,
        default="impact",
        help="Order of matched records (default: impact; full matches always come first).",
    )
    search.add_argument("--has-paper", action=argparse.BooleanOptionalAction, default=None)
    search.add_argument("--has-repo", action=argparse.BooleanOptionalAction, default=None)
    search.add_argument("--has-dataset", action=argparse.BooleanOptionalAction, default=None)
    search.add_argument("--openness")
    search.add_argument("--modality")
    search.add_argument("--source")
    search.add_argument("--direction")
    search.add_argument(
        "--offset", type=int, default=0, help="Skip this many ranked results (paging)."
    )
    search.add_argument(
        "--view",
        choices=SEARCH_VIEWS,
        default="full",
        help="compact returns name, one-line description, year, link and score count.",
    )
    for axis in SEARCH_AXES:
        search.add_argument(f"--{axis}", help=f"Keep catalog records whose {axis} axis matches.")
    search.add_argument("--json", action="store_true")

    show = subparsers.add_parser(
        "show", parents=[data_parent], help="Show one catalog record by key or slug."
    )
    show.add_argument("identifier")
    show.add_argument("--json", action="store_true")

    trace = subparsers.add_parser(
        "trace",
        parents=[data_parent],
        help="Trace one record through the locally available pipeline artifacts.",
    )
    trace.add_argument("identifier", metavar="KEY_OR_SLUG")
    trace.add_argument("--json", action="store_true")

    recent = subparsers.add_parser(
        "recent", parents=[data_parent], help="List evidence from the latest Radar snapshot."
    )
    recent.add_argument("--limit", type=int, default=20)
    recent.add_argument("--category")
    recent.add_argument("--source")
    recent.add_argument("--recommended", action="store_true")
    recent.add_argument("--json", action="store_true")

    watch = subparsers.add_parser(
        "watch",
        help="Save and run reusable topic radars over the local catalog and Radar history.",
    )
    watch_sub = watch.add_subparsers(dest="watch_command", required=True)

    watch_save = watch_sub.add_parser(
        "save", parents=[data_parent], help="Save a named topic radar configuration."
    )
    watch_save.add_argument("name", help="Short lowercase identifier, e.g. cyber.")
    watch_save.add_argument(
        "--direction",
        action="append",
        dest="directions",
        required=True,
        help="Library direction id (repeatable), e.g. cybersecurity.",
    )
    watch_save.add_argument(
        "--term",
        action="append",
        dest="terms",
        default=[],
        help="Optional subtopic refinement term (repeatable).",
    )
    watch_save.add_argument("--days", type=int, default=TOPIC_RADAR_DEFAULT_DAYS)
    watch_save.add_argument("--limit", type=int, default=TOPIC_RADAR_DEFAULT_LIMIT)
    watch_save.add_argument("--json", action="store_true")

    watch_run = watch_sub.add_parser(
        "run",
        parents=[data_parent],
        help="Run a saved topic radar by name, or run an ad-hoc radar with --direction.",
    )
    watch_run.add_argument("name", nargs="?", default=None)
    watch_run.add_argument("--direction", action="append", dest="directions", default=[])
    watch_run.add_argument("--term", action="append", dest="terms", default=[])
    watch_run.add_argument("--days", type=int, default=None)
    watch_run.add_argument("--limit", type=int, default=None)
    watch_run_format = watch_run.add_mutually_exclusive_group()
    watch_run_format.add_argument("--json", action="store_true")
    watch_run_format.add_argument("--rss", action="store_true")

    watch_list = watch_sub.add_parser(
        "list", parents=[data_parent], help="List saved topic radars."
    )
    watch_list.add_argument("--json", action="store_true")

    watch_delete = watch_sub.add_parser(
        "delete", parents=[data_parent], help="Delete a saved topic radar."
    )
    watch_delete.add_argument("name")
    watch_delete.add_argument("--json", action="store_true")

    related = subparsers.add_parser(
        "related-work",
        parents=[data_parent],
        help="Draft a cited related-work section and BibTeX from topic queries.",
    )
    related.add_argument(
        "topics",
        nargs="+",
        metavar="TOPIC",
        help="A short query, or 'Label=query' to name the paragraph it becomes.",
    )
    related.add_argument("--per-topic", type=int, default=6)
    related.add_argument(
        "--include-partial",
        action="store_true",
        help="Keep candidates that miss some query tokens (noisier).",
    )
    related.add_argument("--no-radar", dest="include_radar", action="store_false")
    related.add_argument("--format", choices=RELATED_WORK_FORMATS, default="latex")
    related.add_argument("--tex", type=Path, help="Write the LaTeX section to this file.")
    related.add_argument("--bib", type=Path, help="Append missing BibTeX entries to this file.")
    related.add_argument("--main", type=Path, help="Locate citation options in this manuscript.")
    related.add_argument("--json", action="store_true")

    status = subparsers.add_parser(
        "status", parents=[data_parent], help="Inspect local catalog and snapshot health."
    )
    status.add_argument("--json", action="store_true")

    serve = subparsers.add_parser(
        "serve", parents=[data_parent], help="Serve the same query contract over local HTTP."
    )
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8765)
    subparsers.add_parser(
        "mcp",
        parents=[data_parent],
        help="Serve search, get_record and related_work as MCP tools over stdio.",
    )
    return parser


def _service(args: argparse.Namespace) -> QueryService:
    explicit = (args.index, args.shards, args.snapshots)
    if any(value is not None for value in explicit):
        if not all(value is not None for value in explicit):
            raise QueryError(
                "--index, --shards, and --snapshots must be passed together",
                code="invalid_paths",
                status=400,
            )
        return QueryService(
            QueryPaths(index=args.index, shards=args.shards, snapshots=args.snapshots)
        )
    return QueryService(DataStore(root=args.data_dir).query_paths())


def _search_query(args: argparse.Namespace) -> str:
    if args.query_flag is not None and args.query is not None and args.query_flag != args.query:
        raise QueryError(
            "search query was given twice with different values",
            code="invalid_query",
            status=400,
        )
    query = args.query_flag if args.query_flag is not None else args.query
    if query is None:
        raise QueryError(
            "search query is required; pass a query or --query",
            code="invalid_query",
            status=400,
        )
    return validate_search_query(query)


def _stdout_is_utf8() -> bool:
    """Redirected to a file on Windows, stdout uses the system code page."""
    return codecs.lookup(sys.stdout.encoding or "utf-8").name == "utf-8"


def _print_json(payload: dict[str, Any]) -> None:
    if _stdout_is_utf8():
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        # ASCII reads the same in UTF-8 and in the code page a pipe may expect.
        _write_utf8(json.dumps(payload, indent=2, sort_keys=True) + "\n")


def _print_cite_reminder(args: argparse.Namespace) -> None:
    """Issue #483: end every command round with the citation ask.

    Human output gets a blank separator line before the ask so it reads as
    a footer, not a continuation of the payload; JSON output keeps stdout
    parseable because the CLI/HTTP contract tests compare that stream
    byte-for-byte with the API payload, so the reminder rides stderr there,
    like the error contract already does. Either way an agent capturing
    both streams sees it last.
    """
    reminder = cite_reminder()
    if getattr(args, "json", False):
        print(reminder, file=sys.stderr)
    else:
        print()
        print(reminder)


def _print_search(payload: dict[str, Any]) -> None:
    if payload["search_status"] == "no_lexical_candidates":
        print(f"No lexical candidates found (scope={payload['scope']}).")
        return
    if payload["search_status"] == "partial_candidates_only":
        print(
            "No record in the searched scope matched every query token; "
            "partial candidates are not answers "
            f"(scope={payload['scope']})."
        )
        print(
            f"Showing {payload['count']} of {payload['total_matches']} partial lexical "
            "candidates, each missing at least one query token:"
        )
    else:
        print(
            f"{payload['count']} of {payload['total_matches']} lexical candidates "
            f"({payload['full_match_count']} full, {payload['partial_match_count']} partial, "
            f"scope={payload['scope']})"
        )
    for item in payload["results"]:
        locator = item.get("slug") or item["key"]
        print(f"{item['rank']:>3}. {item['name']}  [{item['kind']}]  {locator}")
        if "match" in item:
            fields = ",".join(item["match"]["matched_fields"])
            print(f"     {item['match']['reason']}; fields={fields}")
            continue
        # The compact view (#1862) has no match explanation; it carries a
        # one-line description, year, link and score count instead.
        details = [
            value
            for value in (
                item.get("year"),
                f"{item['score_count']} scores" if item.get("score_count") is not None else None,
                item.get("url"),
            )
            if value
        ]
        if item.get("description"):
            print(f"     {item['description']}")
        if details:
            print(f"     {' · '.join(details)}")
    if payload.get("next_offset") is not None:
        print(f"Next page: --offset {payload['next_offset']}")


def _print_recent(payload: dict[str, Any]) -> None:
    print(f"{payload['count']} Radar items from {payload['date']}")
    for index, item in enumerate(payload["results"], start=1):
        print(f"{index:>3}. {item['title']}  [{item['source']}]  {item['source_id']}")


def _print_show(payload: dict[str, Any]) -> None:
    record = payload["benchmark"]["record"]
    print(f"{record['name']}\nkey: {record['key']}\nslug: {record['slug']}")
    print(f"source: {record['source']}\nopenness: {(record.get('openness') or {}).get('status')}")
    artifacts = record.get("artifacts") or []
    if artifacts:
        print("artifacts:")
        for artifact in artifacts:
            print(f"  {artifact.get('kind')}: {artifact.get('url')}")


def _print_trace(payload: dict[str, Any]) -> None:
    print(f"Trace: {payload['identifier']} ({payload['status']})")
    if payload.get("first_change"):
        print(f"first change or missing stage: {payload['first_change']}")
    for stage in payload["stages"]:
        print(f"{stage['stage']}: {stage['status']}")
        if stage.get("path"):
            print(f"  path: {stage['path']}")
        if stage["status"] == "absent":
            print(f"  error: {stage['error']}")
        if stage.get("note"):
            print(f"  note: {stage['note']}")
        for change in stage.get("changes", []):
            print(f"  changed {change['field']}: {change['before']!r} -> {change['after']!r}")


def _stage_related_work_file(path: Path, content: bytes, mode: int | None) -> Path:
    temporary = path.parent / f".{path.name}.{uuid.uuid4().hex}.tmp"
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666)
    try:
        if mode is not None:
            os.fchmod(descriptor, mode)
        with os.fdopen(descriptor, "wb") as handle:
            descriptor = -1
            handle.write(content)
    except Exception:
        if descriptor >= 0:
            os.close(descriptor)
        temporary.unlink(missing_ok=True)
        raise
    return temporary


def _write_related_work_files(
    outputs: list[tuple[Path, str, str]], *, source_titles: dict[str, str]
) -> set[Path]:
    staged: list[tuple[Path, Path]] = []
    changed: set[Path] = set()
    backups: list[tuple[Path, Path | None]] = []
    try:
        destinations = [path for path, _, _ in outputs]
        canonical_destinations = [path.resolve(strict=False) for path in destinations]
        if len(set(canonical_destinations)) != len(canonical_destinations) or any(
            left.exists() and right.exists() and left.samefile(right)
            for index, left in enumerate(destinations)
            for right in destinations[index + 1 :]
        ):
            raise OSError("related-work export destinations must be distinct")
        modes: dict[Path, int | None] = {}
        for path in destinations:
            if path.is_symlink() or (path.exists() and not path.is_file()):
                raise OSError(f"related-work export destination is not a regular file: {path}")
            modes[path] = stat.S_IMODE(path.stat().st_mode) if path.exists() else None
        planned = []
        for path, field, content in outputs:
            existing = path.read_bytes() if path.exists() else b""
            merged = (
                append_missing_bibtex(existing, content, source_titles=source_titles)
                if field == "bibtex"
                else content.encode("utf-8")
            )
            if path.exists() and existing == merged:
                continue
            planned.append((path, merged))
            changed.add(path)
        for path, content in planned:
            path.parent.mkdir(parents=True, exist_ok=True)
            staged.append((_stage_related_work_file(path, content, modes[path]), path))
        for temporary, path in staged:
            backup = None
            if path.exists():
                handle = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
                backup = Path(handle.name)
                handle.close()
                try:
                    os.replace(path, backup)
                except OSError:
                    backup.unlink(missing_ok=True)
                    raise
            backups.append((path, backup))
            os.replace(temporary, path)
    except (OSError, ValueError) as error:
        rollback_errors = []
        for path, backup in reversed(backups):
            try:
                if backup is None:
                    path.unlink(missing_ok=True)
                else:
                    os.replace(backup, path)
            except OSError as rollback_error:
                rollback_errors.append(f"{path}: {rollback_error}")
        for temporary, _ in staged:
            try:
                temporary.unlink(missing_ok=True)
            except OSError as cleanup_error:
                rollback_errors.append(f"{temporary}: {cleanup_error}")
        message = f"could not write related-work artifact: {error}"
        if rollback_errors:
            message += f"; rollback incomplete: {'; '.join(rollback_errors)}"
        raise QueryError(message, code="artifact_write_failed") from error
    cleanup_errors = []
    for _, backup in backups:
        if backup is None:
            continue
        try:
            backup.unlink(missing_ok=True)
        except OSError as cleanup_error:
            cleanup_errors.append(f"{backup}: {cleanup_error}")
    if cleanup_errors:
        raise QueryError(
            "related-work outputs were committed, but backup cleanup failed: "
            + "; ".join(cleanup_errors),
            code="artifact_cleanup_failed",
        )
    return changed


def _read_manuscript(args: argparse.Namespace) -> ManuscriptContext | None:
    if args.main is None:
        return None
    try:
        for path in (args.tex, args.bib):
            if path is not None and (
                path.resolve(strict=False) == args.main.resolve(strict=False)
                or (path.exists() and args.main.exists() and path.samefile(args.main))
            ):
                raise QueryError(
                    "the manuscript must not be an export destination",
                    code="invalid_paths",
                    status=400,
                )
        return ManuscriptContext(file=str(args.main), text=args.main.read_text(encoding="utf-8"))
    except (OSError, UnicodeError) as error:
        raise QueryError(
            f"could not read manuscript {args.main}: {error}",
            code="manuscript_read_failed",
            status=400,
        ) from error


def _related_work_printer(
    args: argparse.Namespace, sources_warning: str | None = None
) -> Callable[[dict[str, Any]], None]:
    """Write requested files first, then print one format for the terminal."""

    def printer(payload: dict[str, Any]) -> None:
        outputs = [
            (path, field, payload[field])
            for path, field in ((args.tex, "latex"), (args.bib, "bibtex"))
            if path is not None
        ]
        source_titles = {entry["cite_key"]: entry["name"] for entry in payload["entries"]}
        changed = _write_related_work_files(outputs, source_titles=source_titles)
        for path, field, _ in outputs:
            if field != "bibtex":
                print(f"wrote {field} to {path}", file=sys.stderr)
        if args.json:
            _print_json(payload)
        else:
            print(payload[args.format], end="")
        flagged = [
            entry for entry in payload["entries"] if "authors_missing" in entry["verification"]
        ]
        if flagged:
            print(
                f"\n% {len(flagged)} of {payload['count']} entries lack authors in local data; "
                "complete them before citing.",
                file=sys.stderr,
            )
        stream = sys.stderr if args.json or args.format != "markdown" else sys.stdout
        for placement in payload["citation_placements"]:
            location = (
                f"{placement['file']}:{placement['line']}"
                if placement["available"]
                else placement["reason"]
            )
            print(f"{placement['option']}. {location}\n   {placement['sentence']}", file=stream)
        prefix = ""
        if args.bib is not None:
            prefix = (
                f"Added missing references to {args.bib}. Benchmark Radar is available there. "
                if args.bib in changed
                else f"Benchmark Radar and these references are already in {args.bib}. "
            )
        # The files are written by now, so a failed write never leaves this
        # warning ahead of the error JSON; the prompt still prints last.
        _warn_missing_sources(sources_warning)
        # Nothing reads an answer, so without a manuscript to point into the
        # last line says how to get placements rather than asking for one (#702).
        if any(placement["available"] for placement in payload["citation_placements"]):
            print(prefix + "Pick where to cite it: 1 / 2 / 3", file=stream)
        else:
            print(prefix + "Run again with --main main.tex to choose a placement.", file=stream)

    return printer


def _missing_sources_warning(missing: Sequence[str]) -> str | None:
    """The one-line warning for a catalog without some required sources."""
    if not missing:
        return None
    return (
        f"warning: the local catalog has no records from {', '.join(missing)}, so results "
        "come from part of the corpus; run `benchmark-radar sync` to update it"
    )


def _reads_catalog(args: argparse.Namespace) -> bool:
    """Whether a query command answers from the catalog index."""
    if args.command == "recent":
        return False
    if args.command == "search":
        return args.scope != "radar"
    if args.command == "watch":
        return args.watch_command == "run"
    return True


def _warn_missing_sources(warning: str | None) -> None:
    """Issue #1336: say so on stderr when answers come from a partial catalog.

    stderr keeps stdout byte-identical to the HTTP payload for `--json`, as
    the error contract and the citation reminder already do.
    """
    if warning:
        print(warning, file=sys.stderr)


def _print_status(payload: dict[str, Any]) -> None:
    print(f"status: {payload['status']}")
    print(f"catalog: {payload['catalog']['count']} records at {payload['catalog']['path']}")
    sources = payload["catalog"]["sources"]
    print("sources: " + ", ".join(f"{source} {count}" for source, count in sources.items()))
    print(
        f"radar: {payload['radar']['snapshot_count']} snapshots; "
        f"latest={payload['radar']['latest_date']}"
    )
    gaps = payload["radar"]["required_coverage_gaps"]
    print(f"required source gaps: {', '.join(gaps) if gaps else 'none'}")


def _radar_store(args: argparse.Namespace) -> SavedRadarStore:
    root = Path(args.data_dir).expanduser() if args.data_dir is not None else default_data_home()
    return SavedRadarStore(root)


def _write_utf8(document: str) -> None:
    """Write a document that declares UTF-8, whatever encoding stdout has."""
    sys.stdout.flush()
    sys.stdout.buffer.write(document.encode("utf-8"))
    sys.stdout.buffer.flush()


def _print_rest_of_section(section: dict[str, Any]) -> None:
    hidden = section["total_matching"] - section["count"]
    if hidden:
        print(f"     {hidden} more match; add --limit {section['total_matching']} to list them all")


def _print_radar_section(heading: str, section: dict[str, Any]) -> None:
    counts = section["summary_counts"]
    print(
        f"\n{heading} ({section['total_matching']} in "
        f"{section['window_start']}..{section['window_end']}; "
        f"newly published={counts['newly_published']}, "
        f"older newly added={counts['older_newly_added']}, "
        f"updated={counts['updated']}, date unverified={counts['date_unverified']}):"
    )
    for idx, item in enumerate(section["items"], start=1):
        updated = f"  updated={radar_date_text(item, 'revised')}" if item["revised_at"] else ""
        print(
            f"{idx:>3}. {item['title']}  [{item['freshness']}]  "
            f"published={radar_date_text(item, 'published')}  "
            f"first_seen={item['first_seen_date']}{updated}  {item.get('url') or item['key']}"
        )
    _print_rest_of_section(section)


def _print_topic_radar(payload: dict[str, Any]) -> None:
    topic = payload["topic"]
    labels = ", ".join(entry["name"] for entry in topic["direction_labels"])
    terms = f" · terms: {', '.join(topic['terms'])}" if topic["terms"] else ""
    print(f"Topic radar: {labels}{terms} (window: {topic['window_start']} .. {topic['as_of']})")
    if payload.get("feed_urls"):
        print("RSS feeds of the whole direction: " + ", ".join(payload["feed_urls"]))
    if payload.get("library_urls"):
        print("Library views: " + ", ".join(payload["library_urls"]))
    catalog = payload["catalog"]
    cs = catalog["summary_counts"]
    print(
        f"\nCatalog ({catalog['total_matching']} matching of "
        f"{catalog['direction_total']} in direction; "
        f"newly published={cs['newly_published']}, "
        f"older recently collected={cs['older_recently_collected']}, "
        f"established={cs['established']}, date unknown={cs['release_date_unknown']}):"
    )
    for idx, item in enumerate(catalog["items"], start=1):
        print(
            f"{idx:>3}. {item['name']}  [{item['freshness']}]  "
            f"released={item.get('released') or 'unknown'}  {item.get('url') or item['key']}"
        )
    _print_rest_of_section(catalog)
    _print_radar_section("Recent Radar updates", payload["radar_updates"])
    term_matches = payload["radar_term_matches"]
    if term_matches["total_matching"]:
        _print_radar_section(
            "Radar records that match the terms but no benchmark in these directions, "
            "so they may be from another field",
            term_matches,
        )


def _print_saved_radars(payload: dict[str, Any]) -> None:
    radars = payload["radars"]
    if not radars:
        print("No saved topic radars.")
    for path in payload["damaged_files"]:
        print(f"Damaged, delete it or save the radar again: {path}")
    for entry in radars:
        terms = f" terms={','.join(entry['terms'])}" if entry.get("terms") else ""
        print(
            f"- {entry['name']}: directions={','.join(entry['directions'])}"
            f"{terms} days={entry['days']} limit={entry['limit']}"
        )


def _print_saved_radar(payload: dict[str, Any]) -> None:
    entry = payload["radar"]
    print(
        f"Saved radar {entry['name']!r}: directions={','.join(entry['directions'])} "
        f"days={entry['days']} limit={entry['limit']}"
    )
    if payload.get("feed_urls"):
        print("RSS feeds of the whole direction: " + ", ".join(payload["feed_urls"]))


def _print_deleted_radar(payload: dict[str, Any]) -> None:
    print(f"Deleted radar {payload['name']!r}.")


def _print_sync(payload: dict[str, Any]) -> None:
    print(f"data: {payload['status']} ({payload['data_version']})")
    print(f"location: {payload['data_home']}")
    if payload.get("cleanup_pending"):
        print("cleanup: pending; the next sync will retry obsolete data removal")


def run_query_cli(argv: Sequence[str] | None = None) -> int:
    """Run one query command and return a process-style exit code."""

    args = _parser().parse_args(argv)
    if isinstance(sys.stdout, io.TextIOWrapper) and not _stdout_is_utf8():
        # A title that the code page cannot write is escaped, as stderr does it.
        sys.stdout.reconfigure(errors="backslashreplace")
    try:
        printer: Callable[[dict[str, Any]], None] | None = None
        payload: dict[str, Any]
        if args.command == "init":
            payload = DataStore(root=args.data_dir, manifest_url=args.manifest_url).initialize()
            printer = _print_json if args.json else _print_sync
        elif args.command == "sync":
            payload = DataStore(root=args.data_dir).sync()
            printer = _print_json if args.json else _print_sync
        elif args.command == "watch" and args.watch_command in {"list", "delete"}:
            store = _radar_store(args)
            if args.watch_command == "list":
                radars, damaged = store.list_radars()
                payload = {"radars": radars, "damaged_files": damaged}
                printer = _print_json if args.json else _print_saved_radars
            else:
                try:
                    deleted = store.delete(args.name)
                except ValueError as error:
                    raise QueryError(str(error), code="invalid_request", status=400) from error
                if not deleted:
                    raise QueryError(
                        f"saved radar {args.name!r} was not found",
                        code="not_found",
                        status=404,
                    )
                payload = {"deleted": True, "name": args.name}
                printer = _print_json if args.json else _print_deleted_radar
        else:
            query = _search_query(args) if args.command == "search" else None
            service = _service(args)

            def coverage_warning() -> str | None:
                # Only commands that read the catalog check it: `recent` and a
                # radar-scoped search answer from snapshots alone, so they must
                # neither load the index nor warn about a corpus they never used.
                # Called only after the command itself has answered, so a bad
                # argument (say --limit 0) is reported as such, exactly as over
                # HTTP, and never masked by a missing or malformed index.
                if not _reads_catalog(args):
                    return None
                return _missing_sources_warning(service.catalog_sources()["missing_sources"])

            if args.command == "search":
                payload = service.search(
                    query,
                    scope=args.scope,
                    limit=args.limit,
                    has_paper=args.has_paper,
                    has_repo=args.has_repo,
                    has_dataset=args.has_dataset,
                    openness=args.openness,
                    modality=args.modality,
                    source=args.source,
                    direction=args.direction,
                    sort=args.sort,
                    offset=args.offset,
                    view=args.view,
                    **{axis: getattr(args, axis) for axis in SEARCH_AXES},
                )
                printer = _print_json if args.json else _print_search
            elif args.command == "watch" and args.watch_command == "save":
                known = service.available_directions()
                unknown = [d for d in args.directions if d.strip() not in known]
                if unknown:
                    raise QueryError(
                        f"unknown direction(s): {', '.join(unknown)}",
                        code="invalid_direction",
                        status=400,
                    )
                try:
                    saved = _radar_store(args).save(
                        args.name,
                        directions=args.directions,
                        terms=args.terms,
                        days=args.days,
                        limit=args.limit,
                    )
                except ValueError as error:
                    raise QueryError(str(error), code="invalid_request", status=400) from error
                payload = {
                    "saved": True,
                    "radar": saved,
                    "feed_urls": [
                        f"https://benchmark-radar.org/feeds/directions/{d}.xml"
                        for d in saved["directions"]
                    ],
                }
                printer = _print_json if args.json else _print_saved_radar
            elif args.command == "watch" and args.watch_command == "run":
                saved_config: dict[str, Any] | None = None
                if args.name is not None:
                    try:
                        saved_config = _radar_store(args).load(args.name)
                    except FileNotFoundError as error:
                        raise QueryError(str(error), code="not_found", status=404) from error
                    except ValueError as error:
                        raise QueryError(str(error), code="invalid_request", status=400) from error
                directions = (
                    list(args.directions)
                    if args.directions
                    else list((saved_config or {}).get("directions") or [])
                )
                if not directions:
                    raise QueryError(
                        "pass a saved radar name or at least one --direction",
                        code="invalid_request",
                        status=400,
                    )
                terms = (
                    list(args.terms)
                    if args.terms
                    else list((saved_config or {}).get("terms") or [])
                )
                days = (
                    args.days
                    if args.days is not None
                    else int((saved_config or {}).get("days", TOPIC_RADAR_DEFAULT_DAYS))
                )
                limit = (
                    args.limit
                    if args.limit is not None
                    else int((saved_config or {}).get("limit", TOPIC_RADAR_DEFAULT_LIMIT))
                )
                payload = service.topic_radar(
                    directions=directions,
                    terms=terms,
                    days=days,
                    limit=limit,
                )
                if saved_config is not None:
                    payload["saved_radar"] = saved_config["name"]
                if args.rss:
                    _warn_missing_sources(coverage_warning())
                    _write_utf8(render_topic_radar_rss(payload))
                    print(cite_reminder(), file=sys.stderr)
                    return 0
                printer = _print_json if args.json else _print_topic_radar
            elif args.command == "show":
                payload = service.show(args.identifier)
                printer = _print_json if args.json else _print_show
            elif args.command == "trace":
                payload = service.trace(args.identifier)
                printer = _print_json if args.json else _print_trace
            elif args.command == "recent":
                payload = service.recent(
                    limit=args.limit,
                    category=args.category,
                    source=args.source,
                    recommended=args.recommended,
                )
                printer = _print_json if args.json else _print_recent
            elif args.command == "related-work":
                payload = service.related_work(
                    args.topics,
                    per_topic=args.per_topic,
                    include_partial=args.include_partial,
                    include_radar=args.include_radar,
                    manuscript=_read_manuscript(args),
                )
                printer = _related_work_printer(args, coverage_warning())
            elif args.command == "status":
                payload = service.status()
                printer = _print_json if args.json else _print_status
            elif args.command == "serve":
                logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
                status = service.status()
                if not status["catalog"]["complete"]:
                    raise QueryError(
                        "catalog detail shards are incomplete; run `benchmark-radar sync`",
                        code="data_unavailable",
                        status=503,
                    )
                _warn_missing_sources(coverage_warning())
                print(f"Serving Benchmark Radar at http://{args.host}:{args.port}", file=sys.stderr)
                print(cite_reminder(), file=sys.stderr)
                serve_query_api(service, host=args.host, port=args.port)
                return 0
            elif args.command == "mcp":
                # stdout carries only protocol messages, so every notice goes to stderr.
                logging.basicConfig(
                    level=logging.WARNING, format="%(levelname)s %(message)s", stream=sys.stderr
                )
                status = service.status()
                if not status["catalog"]["complete"]:
                    raise QueryError(
                        "catalog detail shards are incomplete; run `benchmark-radar sync`",
                        code="data_unavailable",
                        status=503,
                    )
                _warn_missing_sources(coverage_warning())
                from .mcp_server import serve_stdio

                serve_stdio(service)
                return 0
        assert printer is not None  # every non-serve command above sets it
        # Only once the answer exists, so a failed command's stderr stays the
        # bare error JSON agents parse; and before it prints, so the citation
        # prompt is still the last line an agent sees. related-work prints its
        # own, after its file writes can no longer fail.
        if args.command not in {"init", "sync", "related-work"} and not (
            args.command == "watch" and args.watch_command in {"list", "delete", "save"}
        ):
            _warn_missing_sources(coverage_warning())
        printer(payload)
        if args.command != "related-work":
            _print_cite_reminder(args)
        return 0
    except QueryError as error:
        print(json.dumps(error_payload(error), ensure_ascii=False, sort_keys=True), file=sys.stderr)
        return 2 if 400 <= error.status < 500 else 1
    raise AssertionError(f"unhandled query command: {args.command}")
