"""Attach benchmark-radar.com research directions to catalog records.

The Library groups benchmarks into taxonomy-v5 research directions that
Claire Radar assigned by model or keyword review. Those assignments are a
classification, not source text, so they never enter `categories` (which search
ranks on) and every attached direction names its upstream basis and the exact
join that carried it.

A direction reaches a record only through exact identity, tried in order:

1. the Claire Radar record id embedded in a claire_radar source record;
2. the LLM Stats source id that the .com record lists for an llm_stats record;
3. an exact artifact identifier (arXiv, GitHub, Hugging Face) shared with
   .com records that all agree on one primary direction;
4. a reviewed `equivalent` group in identity.yml whose other members carry one
   agreed direction;
5. a hand-reviewed entry in library_direction_reviews.yml, for curated records
   no exact join reaches. It only fills gaps and never overrides 1-4.

A name is never a join key, and a record whose candidates disagree stays
without a direction rather than receiving a guess. Records without a direction
remain in the corpus; the Library lists them as not yet classified.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from .catalog import artifact_identifier

DEFAULT_LIBRARY_DIRECTIONS_PATH = Path("data/catalog/claire_library_categories.json")
DEFAULT_DIRECTION_REVIEWS_PATH = Path("data/catalog/library_direction_reviews.yml")


class LibraryDirectionError(ValueError):
    """The exported direction file is malformed."""


def load_library_directions(path: Path = DEFAULT_LIBRARY_DIRECTIONS_PATH) -> dict[str, Any] | None:
    if not path.exists():
        return None
    document = json.loads(path.read_text(encoding="utf-8"))
    if document.get("schema_version") != 1:
        raise LibraryDirectionError(f"{path}: unsupported schema_version")
    categories = {category["id"] for category in document["taxonomy"]["categories"]}
    for record_id, assignment in document["records"].items():
        if (
            assignment["primary"] not in categories
            or not set(assignment["categories"]) <= categories
        ):
            raise LibraryDirectionError(
                f"{path}: {record_id} names a direction outside the taxonomy"
            )
    return document


def load_direction_reviews(path: Path = DEFAULT_DIRECTION_REVIEWS_PATH) -> dict[str, Any] | None:
    if not path.exists():
        return None
    document = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if document.get("schema_version") != 1:
        raise LibraryDirectionError(f"{path}: unsupported schema_version")
    if not document.get("reviewed_by") or not document.get("reviewed_at"):
        raise LibraryDirectionError(f"{path}: reviewed_by and reviewed_at are required")
    return document


def _direction(assignment: dict[str, Any], record_id: str, join: str) -> dict[str, Any]:
    return {
        "primary": assignment["primary"],
        "categories": list(assignment["categories"]),
        "basis": assignment["basis"],
        "join": join,
        "source_record": record_id,
    }


def _agreed(record_ids: set[str], assignments: dict[str, Any]) -> dict[str, Any] | None:
    """What every candidate agrees on, or None when their primaries differ.

    Candidates sharing a primary can still list different secondary
    directions (arxiv:2409.02813 maps to two .com rows for MMMU-Pro). Copying
    one row's list would assert a secondary the other row does not, so only the
    directions every candidate lists are kept, primary first.
    """
    rows = [assignments[record_id] for record_id in sorted(record_ids)]
    primaries = {row["primary"] for row in rows}
    if len(primaries) != 1:
        return None
    shared = set.intersection(*(set(row["categories"]) for row in rows))
    first = rows[0]
    return {
        **first,
        "categories": [first["primary"], *sorted(shared - {first["primary"]})],
        "id": sorted(record_ids)[0],
    }


# Link fields that point at a .com record's own paper, code or data.
LIBRARY_ARTIFACT_LINKS = ("report", "paper", "pdf", "hfPaper", "code", "data")


def library_record_anchors(record: dict[str, Any]) -> dict[str, list[str]]:
    """A benchmark-radar.com Library record's exact identity anchors.

    The record's own links, plus the paper or page each catalog source it was
    collected from points at, as exact artifact identifiers; and the LLM Stats
    source ids it names. Every join from .com data to the catalog uses these.
    """
    urls = [str((record.get("links") or {}).get(field) or "") for field in LIBRARY_ARTIFACT_LINKS]
    for source in record.get("catalogSources") or []:
        urls.extend(str(source.get(field) or "") for field in ("paperUrl", "url"))
    return {
        "artifacts": sorted(
            {identifier for url in urls if (identifier := artifact_identifier(url))}
        ),
        "llm_stats_ids": sorted(
            {
                str(source["sourceId"])
                for source in record.get("catalogSources") or []
                if source.get("catalog") == "llm-stats" and source.get("sourceId")
            }
        ),
    }


def candidate_stages(
    records: list[dict[str, Any]], anchors: dict[str, dict[str, Any]]
) -> Iterator[tuple[dict[str, Any], list[tuple[str, set[str]]]]]:
    """For each catalog record, its .com candidates by exact identity, in order.

    Stages, strongest first: the Claire Radar record id; the LLM Stats source id
    a .com record names; exact artifact identifiers. A caller takes the first
    stage it can accept. A name is never a join key.
    """
    by_llm_stats: dict[str, set[str]] = {}
    by_artifact: dict[str, set[str]] = {}
    for record_id, anchor in anchors.items():
        for source_id in anchor.get("llm_stats_ids") or []:
            by_llm_stats.setdefault(source_id, set()).add(record_id)
        for artifact in anchor.get("artifacts") or []:
            by_artifact.setdefault(artifact, set()).add(record_id)
    for record in records:
        stages: list[tuple[str, set[str]]] = []
        claire_id = ((record.get("source_metadata") or {}).get("claire_radar") or {}).get("id")
        if record.get("source") == "claire_radar" and claire_id in anchors:
            stages.append(("claire_record_id", {claire_id}))
        if record.get("source") == "llm_stats":
            hits = by_llm_stats.get(record["key"].split(":", 1)[1], set())
            if hits:
                stages.append(("llm_stats_id", set(hits)))
        matched: set[str] = set()
        identifiers: list[str] = []
        for artifact in record.get("artifacts") or []:
            # Canonicalize like the export does: a source can keep repository
            # casing in its stored id (OpenCompass gh:OSU-NLP-Group/...), and the
            # exported anchors are artifact_identifier's lowercase form.
            identifier = (
                artifact_identifier(str(artifact.get("url") or ""))
                or str(artifact.get("id") or "").lower()
            )
            hits = by_artifact.get(identifier or "")
            if hits:
                matched |= hits
                identifiers.append(identifier)
        if matched:
            stages.append((f"artifact:{min(identifiers)}", matched))
        yield record, stages


def assign_library_directions(
    records: list[dict[str, Any]],
    document: dict[str, Any] | None,
    equivalent_groups: list[dict[str, Any]] | None = None,
    reviews: dict[str, Any] | None = None,
) -> dict[str, dict[str, Any]]:
    """Map catalog record keys to their research direction, by exact identity only."""
    if not document:
        return {}
    assignments: dict[str, Any] = document["records"]
    directions: dict[str, dict[str, Any]] = {}
    for record, stages in candidate_stages(records, assignments):
        for join, candidates in stages:
            if join == "claire_record_id":
                [claire_id] = candidates
                directions[record["key"]] = _direction(assignments[claire_id], claire_id, join)
                break
            chosen = _agreed(candidates, assignments)
            if chosen:
                directions[record["key"]] = _direction(chosen, chosen["id"], join)
                break

    # A reviewed equivalent group says its members are one benchmark, so a
    # member without a direction may show the one its siblings agree on.
    for group in equivalent_groups or []:
        members = group.get("members") or []
        found = {
            directions[key]["primary"]: directions[key] for key in members if key in directions
        }
        if len(found) != 1:
            continue
        [donor] = found.values()
        for key in members:
            if key not in directions:
                directions[key] = {**donor, "join": f"identity_group:{group['group_id']}"}

    if reviews:
        # A stale key or a direction outside the taxonomy is an error: a silent
        # skip would leave a reviewed record unclassified with no signal.
        known = {record["key"] for record in records}
        categories = {category["id"] for category in document["taxonomy"]["categories"]}
        for key, entry in (reviews.get("directions") or {}).items():
            # An entry that names its own reviewer is credited to that person;
            # crediting it to the file-level reviewer would publish a review
            # they never did.
            if isinstance(entry, dict):
                primary = entry.get("primary")
                reviewed_by = entry.get("reviewed_by")
                reviewed_at = entry.get("reviewed_at")
                if not reviewed_by or not reviewed_at:
                    raise LibraryDirectionError(
                        f"direction review for {key!r} needs reviewed_by and reviewed_at"
                    )
            else:
                primary = entry
                reviewed_by, reviewed_at = reviews["reviewed_by"], reviews["reviewed_at"]
            if key not in known:
                raise LibraryDirectionError(f"direction review names unknown record {key!r}")
            if primary not in categories:
                raise LibraryDirectionError(f"direction review for {key!r} names {primary!r}")
            directions.setdefault(
                key,
                {
                    "primary": primary,
                    "categories": [primary],
                    "basis": "reviewer_asserted",
                    "join": f"review:{reviewed_by}:{reviewed_at}",
                    "source_record": None,
                },
            )
    return directions


def library_taxonomy(document: dict[str, Any] | None) -> dict[str, Any] | None:
    """The direction vocabulary the site renders, with the upstream it came from."""
    if not document:
        return None
    return {**document["taxonomy"], "source": document["source"]}


DIRECTION_TREND_WINDOWS = (30, 60, 90)
DIRECTION_TREND_WEEKS = 16
# The source whose daily discovery stream supplies nearly every recent record.
# Its first release date bounds what a window comparison can claim.
DISCOVERY_SOURCE = "claire_radar"


def _day_number(value: str) -> int:
    return date.fromisoformat(value).toordinal()


def _day_span(value: str) -> tuple[int, int]:
    """The first and last day a release date can mean, as day numbers.

    A month-precision date ("2026-08") spans its whole month; placing it on
    one day would invent a release day the source never gave."""
    if len(value) != 7:
        day = _day_number(value)
        return day, day
    year, month = (int(part) for part in value.split("-"))
    first = date(year, month, 1)
    following = date(year + month // 12, month % 12 + 1, 1)
    return first.toordinal(), following.toordinal() - 1


def discovery_since(records: list[dict[str, Any]]) -> str | None:
    """The earliest release date in the discovery stream, or None without one."""
    dates = [
        record["released"]
        for record in records
        if record.get("source") == DISCOVERY_SOURCE and record.get("released")
    ]
    return min(dates) if dates else None


def discovery_anchor(records: list[dict[str, Any]]) -> str | None:
    """The day the catalog's discovery stream was last collected.

    Windows end here rather than at the daily radar's latest day: the radar
    advances every day while the catalog stays pinned to its crawl, and windows
    sliding over an unchanged catalog would publish declines that never happened.
    """
    dates = [
        str(record["collected_at"])[:10]
        for record in records
        if record.get("source") == DISCOVERY_SOURCE and record.get("collected_at")
    ]
    return max(dates) if dates else None


def signal_identity(signals: dict[str, Any]) -> str:
    """What one stars observation is: its repository, else its .com record.

    Mirrors signalIdentity in app.js."""
    return signals.get("repository") or f"record:{signals.get('source_record')}"


def direction_trend_rows(
    records: list[dict[str, Any]],
    taxonomy: dict[str, Any],
    anchor: str,
    window_days: int,
) -> dict[str, Any]:
    """New benchmark records per research direction, by their own release date.

    `current` counts records released in the `window_days` ending at `anchor`
    (inclusive), `previous` the equal window before it, and `weekly` the
    sixteen seven-day weeks ending at `anchor`, oldest first. A record counts in
    every direction it is filed under, as the Library's counts do, and records
    without a direction form their own row so the totals stay honest.

    Nearly every recent record comes from Claire Radar's discovery stream, which
    starts at `discovery_since`. A window or week that begins before that date
    would undercount and fake growth, so `previous` is None and such weeks are
    None rather than zero. A record dated only to a month counts in a window
    only when the window holds its whole month, and in no weekly bar, since a
    month is longer than a week; `month_only` counts such records whose month
    overlaps the windows or weeks shown. directionTrendRows in app.js computes
    the same rows; a test holds them equal.
    """
    end = _day_number(anchor)
    since = discovery_since(records)
    since_day = _day_number(since) if since else None

    def covered(first_day: int) -> bool:
        return since_day is not None and first_day >= since_day

    comparable = covered(end - 2 * window_days + 1)
    week_covered = [
        covered(end - 7 * (DIRECTION_TREND_WEEKS - index) + 1)
        for index in range(DIRECTION_TREND_WEEKS)
    ]

    def empty(category_id: str, name: str, group: str | None) -> dict[str, Any]:
        return {
            "id": category_id,
            "name": name,
            "group": group,
            "current": 0,
            "previous": 0 if comparable else None,
            "weekly": [0 if ok else None for ok in week_covered],
            "undated": 0,
            # .com's "attention growth": GitHub stars gained in the 30 days to
            # the observation date, summed over the direction's observed
            # repositories, each once (a repository reached through two
            # sources, or shared by two benchmarks, is one observation), with
            # how many repositories that is.
            "stars_30d": 0,
            "stars_tracked": 0,
            "_observed": set(),
        }

    rows = {
        category["id"]: empty(category["id"], category["name"], category["group"])
        for category in taxonomy["categories"]
    }
    rows["unclassified"] = empty("unclassified", "Not yet classified", None)
    shown_from = end - max(2 * window_days, 7 * DIRECTION_TREND_WEEKS) + 1
    month_only = 0
    for record in records:
        direction = record.get("library_direction") or {}
        categories = direction.get("categories") or ["unclassified"]
        signals = record.get("attention_signals") or {}
        gain = signals.get("github_stars_30d")
        if gain is not None:
            identity = signal_identity(signals)
            for category_id in categories:
                row = rows.get(category_id)
                if row is not None and identity not in row["_observed"]:
                    row["_observed"].add(identity)
                    row["stars_30d"] += gain
                    row["stars_tracked"] += 1
        released = record.get("released")
        if not released:
            # Counted, not dropped: a reader must be able to tell "no new
            # records" from "records that could not be dated".
            for category_id in categories:
                if category_id in rows:
                    rows[category_id]["undated"] += 1
            continue
        first_day, last_day = _day_span(released)
        if first_day > end:
            continue
        exact = first_day == last_day
        if not exact and last_day >= shown_from:
            month_only += 1
        # Ages of the latest and earliest day the release can be.
        young, old = end - last_day, end - first_day
        for category_id in categories:
            row = rows.get(category_id)
            if row is None:
                continue
            if young >= 0 and old < window_days:
                row["current"] += 1
            elif young >= window_days and old < 2 * window_days and comparable:
                row["previous"] += 1
            week = DIRECTION_TREND_WEEKS - 1 - old // 7
            if exact and 0 <= week and row["weekly"][week] is not None:
                row["weekly"][week] += 1
    ordered = sorted(
        (row for key, row in rows.items() if key != "unclassified"),
        key=lambda row: (-row["current"], row["name"]),
    )
    return {
        "anchor": anchor,
        "window_days": window_days,
        "discovery_since": since,
        "comparable": comparable,
        "month_only": month_only,
        "rows": [
            {key: value for key, value in row.items() if key != "_observed"}
            for row in [*ordered, rows["unclassified"]]
        ],
    }


# The group menu's value for every direction as one ranked list; "" (the
# default) shows them under their taxonomy groups, as benchmark-radar.com does.
DIRECTION_RANKED = "__ranked"
DIRECTION_FOCUS_RECORDS = 8


def direction_display(
    model: dict[str, Any], taxonomy: dict[str, Any], group: str = ""
) -> list[dict[str, Any]]:
    """The table's lines: group headings and rows, in display order.

    By default each taxonomy group, in taxonomy order, heads its directions in
    the model's order (most new records first), and "Not yet classified" ends
    the list without a heading. DIRECTION_RANKED is the model's own order; a
    group id is that group's rows. Mirrors directionDisplay in app.js.
    """
    rows = model["rows"]
    if group == DIRECTION_RANKED:
        return [{"row": row} for row in rows]
    if group:
        return [{"row": row} for row in rows if row["group"] == group]
    lines: list[dict[str, Any]] = []
    for entry in taxonomy["groups"]:
        members = [row for row in rows if row["group"] == entry["id"]]
        if members:
            lines.append({"heading": entry["name"], "count": len(members)})
            lines.extend({"row": row} for row in members)
    lines.extend({"row": row} for row in rows if row["group"] is None)
    return lines


def direction_focus_id(model: dict[str, Any], shown: list[str], wanted: str = "") -> str | None:
    """The focused direction: the one asked for when shown, else the shown
    direction with the most new records. Mirrors directionFocusId in app.js."""
    if wanted in shown:
        return wanted
    for row in model["rows"]:
        if row["id"] in shown:
            return row["id"]
    return None


def direction_focus_records(
    records: list[dict[str, Any]], direction: str, anchor: str, window_days: int
) -> list[dict[str, Any]]:
    """A direction's newest records in the window, as the table counts them.

    The same membership and window as direction_trend_rows' `current`: newest
    release first, then by name, at most DIRECTION_FOCUS_RECORDS. Mirrors
    directionFocusRecords in app.js.
    """
    end = _day_number(anchor)
    found = []
    for record in records:
        categories = (record.get("library_direction") or {}).get("categories") or ["unclassified"]
        released = record.get("released")
        if direction not in categories or not released:
            continue
        first_day, last_day = _day_span(released)
        if end - last_day >= 0 and end - first_day < window_days:
            found.append(record)
    found.sort(key=lambda record: (-_day_span(record["released"])[0], record["name"]))
    return found[:DIRECTION_FOCUS_RECORDS]
