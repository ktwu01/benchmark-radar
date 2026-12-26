"""Reproduce the release-repository findings from committed data only.

Reads data/snapshots/, data/release_repos.yml and data/release_institutions.yml
(no network) and prints the numbers behind the insights issues: how stars
concentrate, how many new repositories never get one, how a linked paper and
the institutions behind it relate to stars, how many repositories go quiet or
disappear, and how far the two attention signals agree.

With --disagreements it also lists where the two signals disagree most (#1134):
the repositories furthest below and above a least-squares line of log(1 + stars)
on log(1 + Hugging Face paper upvotes), fitted to the same pairs as the
correlation. Below the line are paper-first benchmarks (fewer stars than their
paper's upvotes predict); above it are repo-first ones (more stars than that).
Both counts are cumulative, and a repository can be older than its paper, so a
gap describes the two totals, not where the attention came from.

Every figure is a description of the Latest releases cohort on the date the
repository facts were retrieved, not a quality judgement of any benchmark.
Counts are of distinct repositories unless a line says otherwise.

    python scripts/release_repo_findings.py [--window 90d] [--disagreements [N]]
"""

from __future__ import annotations

import argparse
import math
import statistics
from pathlib import Path

from benchmark_radar.affiliation_rank import institution_counts, paper_institutions
from benchmark_radar.release_leaderboard import build_latest_releases_leaderboard
from benchmark_radar.release_signals import github_repo, load_release_signals
from benchmark_radar.snapshots import load_snapshots

TOP_INSTITUTIONS = 25


def _summary(stars: list[int]) -> str:
    if not stars:
        return "n=0"
    zero = sum(s == 0 for s in stars) / len(stars)
    return (
        f"n={len(stars)}, median {statistics.median(stars):g}★, "
        f"{zero:.0%} with zero stars, {sum(s >= 100 for s in stars)} with 100★ or more"
    )


def _pearson_log(pairs: list[tuple[float, float]]) -> float | None:
    if len(pairs) < 3:
        return None
    xs = [math.log1p(a) for a, _ in pairs]
    ys = [math.log1p(b) for _, b in pairs]
    mx, my = statistics.mean(xs), statistics.mean(ys)
    cov = sum((a - mx) * (b - my) for a, b in zip(xs, ys, strict=True))
    var = math.sqrt(sum((a - mx) ** 2 for a in xs) * sum((b - my) ** 2 for b in ys))
    return cov / var if var else None


# Why Latest releases lists a release without ranking it, in the site's words
# (LIMITED_REASONS in site/assets/app.js); "default" covers a release with no
# recorded reason, which the board leaves unranked for lack of fresh signal.
UNRANKED = {
    "placeholder_repository": "the repository has no code or data yet",
    "repository_archived": "the repository is archived",
    "repository_unavailable": "the repository is no longer available",
    "default": "not enough fresh durable signal to rank",
}


def reading_date(signal: dict, newest_snapshot: str) -> str:
    """The date a board signal's value was read.

    A fresh reading was taken in the newest snapshot. A stale one was carried
    forward from an earlier snapshot and keeps the date it was last read.
    """
    return signal.get("last_successful_date") or newest_snapshot


ON_LINE = 1e-9  # a residual this close to zero is on the line, not on either side


def fit_disagreements(attention: list[tuple[str, dict, int, int]]) -> tuple:
    """Fit log(1 + stars) on log(1 + upvotes) and split the pairs by side.

    Takes (repo, entry, upvotes, stars) and returns (intercept, slope, below,
    on, above). Each row is (residual, expected stars, repo, entry, upvotes,
    stars); below and above are sorted largest gap first, so every pair is in
    exactly one of the three lists. Raises ValueError when no line can be fitted.
    """
    if len(attention) < 3:
        raise ValueError("not enough pairs to fit a line.")
    xs = [math.log1p(upvotes) for _, _, upvotes, _ in attention]
    ys = [math.log1p(stars) for _, _, _, stars in attention]
    try:
        slope, intercept = statistics.linear_regression(xs, ys)
    except statistics.StatisticsError:
        raise ValueError(
            "every pair has the same upvote count, so no line can be fitted."
        ) from None
    rows = []
    for (repo, entry, upvotes, stars), x, y in zip(attention, xs, ys, strict=True):
        fitted = intercept + slope * x
        # A line with a negative intercept predicts fewer than zero stars at zero
        # upvotes; nobody can have fewer than zero, so the prediction shows zero.
        rows.append((y - fitted, max(math.expm1(fitted), 0.0), repo, entry, upvotes, stars))
    below = sorted((row for row in rows if row[0] < -ON_LINE), key=lambda row: (row[0], row[2]))
    above = sorted((row for row in rows if row[0] > ON_LINE), key=lambda row: (-row[0], row[2]))
    on = sorted((row for row in rows if abs(row[0]) <= ON_LINE), key=lambda row: row[2])
    return intercept, slope, below, on, above


def disagreement_lines(attention: list[tuple[str, dict, int, int]], limit: int) -> list[str]:
    """Describe the pairs furthest from the line, ``limit`` per side (0: all)."""
    try:
        intercept, slope, below, on, above = fit_disagreements(attention)
    except ValueError as reason:
        return [f"Disagreements: {reason}"]

    def line(row: tuple) -> str:
        residual, expected, repo, entry, upvotes, stars = row
        created = entry.get("repository_created")
        # The board keeps a paper's first three institutions; names can contain
        # commas ("Keep, Beijing, China"), so they are joined with semicolons.
        institutions = "; ".join(entry.get("institutions") or []) or "none recorded"
        # The site's own test for a ranked row (latestReleaseRow in app.js).
        ranked = entry.get("status") == "ranked" and entry.get("rank")
        reason = UNRANKED.get(entry.get("limited_reason") or "", UNRANKED["default"])
        held = "" if ranked else f" Not ranked on Latest releases: {reason}."
        return (
            f"  - {entry['name']} (github.com/{repo}"
            + (f", created {str(created)[:10]}" if created else "")
            + f"), released {str(entry['release_date'])[:10]}: "
            f"{upvotes} upvote{'' if upvotes == 1 else 's'}, {stars}★; the line predicts "
            f"{expected:.0f}★ (log gap {residual:+.2f}). "
            f"Institutions shown on Latest releases: {institutions}.{held}"
        )

    def section(title: str, rows: list) -> list[str]:
        shown = rows if limit == 0 else rows[:limit]
        return [f"{title}: {len(shown)} of {len(rows)} shown."] + [line(row) for row in shown]

    # A missing date sorts first as "".
    dates = sorted(str(entry.get("upvotes_measured") or "")[:10] for _, entry, _, _ in attention)
    if not dates[0]:
        when = "on dates not all recorded here"
    elif dates[0] == dates[-1]:
        when = f"read on {dates[0]}"
    else:
        when = f"read between {dates[0]} and {dates[-1]}"
    lines = [
        f"Fit over {len(below) + len(on) + len(above)} pairs: log(1 + stars) = {intercept:.2f} "
        f"{'-' if slope < 0 else '+'} {abs(slope):.2f} × log(1 + upvotes); "
        f"{len(below)} below the line, {len(above)} above it, {len(on)} on it.",
        "Stars are each repository's total on the date its facts were retrieved, including "
        "any from before the paper. Upvotes are each paper's latest successful reading, "
        f"{when}; a paper not re-read in a snapshot (a failed or paused request, or one "
        "past that day's request budget) keeps its previous reading and date.",
        *section(
            "Paper-first: fewer stars than the line predicts from the paper's upvotes, "
            "largest gap first",
            below,
        ),
        *section(
            "Repo-first: more stars than the line predicts from the paper's upvotes, "
            "largest gap first",
            above,
        ),
    ]
    if on:
        lines += section("On the line: as many stars as it predicts", on)
    return lines


def findings(window: str, snapshot_dir: Path, disagreements: int | None = None) -> list[str]:
    signals = load_release_signals()
    counts = institution_counts(paper_institutions(signals))
    top = {name for name, _ in counts.most_common(TOP_INSTITUTIONS)}
    board = build_latest_releases_leaderboard(
        load_snapshots(snapshot_dir), top_limit=None, signals=signals, institution_counts=counts
    )
    entries = board["windows"][window]["entries"]

    repos: dict[str, dict] = {}
    for entry in entries:
        repo = github_repo((entry["components"].get("github_stars") or {}).get("source_url"))
        if repo and repo not in repos:
            repos[repo] = entry
    rows = {repo: signals.repos.get(repo) or {} for repo in repos}
    checked = {r: row for r, row in rows.items() if row.get("stars_at_check") is not None}
    # unavailable is True only after the repository endpoint, which follows renames,
    # returned 404; None means the daily check has not reached that repo yet.
    gone = [r for r, row in rows.items() if row.get("unavailable") is True]
    unchecked = [r for r, row in rows.items() if row.get("unavailable") is None]
    retrieved = sorted({row.get("retrieved_at") for row in rows.values() if row})

    stars = sorted((row["stars_at_check"] for row in checked.values()), reverse=True)
    total = sum(stars) or 1

    def share(fraction: float) -> float:
        return sum(stars[: max(1, round(len(stars) * fraction))]) / total

    paper, no_paper, top_inst, other_inst, attention = [], [], [], [], []
    for repo, row in checked.items():
        entry, value = repos[repo], row["stars_at_check"]
        has_paper = bool(entry.get("institutions")) or "arxiv" in entry["canonical_artifact_id"]
        (paper if has_paper else no_paper).append(value)
        if entry.get("institutions"):
            in_top = any(name in top for name in entry["institutions"])
            (top_inst if in_top else other_inst).append(value)
        upvotes = (entry["components"].get("hf_paper_upvotes") or {}).get("value")
        if upvotes is not None:
            # The creation date shows when a repository is older than its paper.
            signal = entry["components"].get("hf_paper_upvotes") or {}
            dated = {
                **entry,
                "repository_created": row.get("created_at"),
                "upvotes_measured": reading_date(signal, board["generated_at"]),
            }
            attention.append((repo, dated, upvotes, value))

    sizes = sorted(row["size_kb"] for row in checked.values())
    one_day = sum(row.get("pushed_at") == row.get("created_at") for row in checked.values())
    pairs = [(upvotes, value) for _, _, upvotes, value in attention]
    r = _pearson_log(pairs)
    hundred = sum(s >= 100 for s in stars)
    extra = [] if disagreements is None else disagreement_lines(attention, disagreements)
    return [
        f"Window {window}: {len(entries)} releases, {len(repos)} distinct GitHub repositories, "
        f"facts retrieved {', '.join(str(d) for d in retrieved if d)}.",
        f"Repositories with facts: {len(checked)}; gone (404 on the repository endpoint, "
        f"deleted or made private): {len(gone)} ({len(gone) / len(repos):.1%}); "
        f"not yet checked: {len(unchecked)}.",
        f"Stars: {_summary(stars)}; top 1% hold {share(0.01):.0%} of all stars, "
        f"top 10% hold {share(0.10):.0%}.",
        f"Repository size: median {statistics.median(sizes):g} KB, "
        f"quartiles {sizes[len(sizes) // 4]} / {sizes[3 * len(sizes) // 4]} KB.",
        f"Never pushed after the day they were created: {one_day} ({one_day / len(checked):.0%}).",
        f"Linked to an arXiv paper: {_summary(paper)}.",
        f"No paper: {_summary(no_paper)}.",
        f"Paper repositories hold {sum(s >= 100 for s in paper)} of the {hundred} "
        f"repositories with 100★ or more, while being {len(paper) / len(checked):.0%} "
        "of the cohort.",
        f"Paper with a top-{TOP_INSTITUTIONS} institution: {_summary(top_inst)}.",
        f"Paper with other institutions: {_summary(other_inst)}.",
        "Hugging Face paper upvotes vs GitHub stars, log-log Pearson r: "
        + (f"{r:.2f} (n={len(pairs)})." if r is not None else "not enough pairs."),
        *extra,
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--window", default="90d", choices=["7d", "30d", "90d"])
    parser.add_argument("--snapshots", type=Path, default=Path("data/snapshots"))
    parser.add_argument(
        "--disagreements",
        type=int,
        nargs="?",
        const=10,
        metavar="N",
        help="also list the N repositories furthest below and above the upvotes-stars "
        "line (default 10; 0 lists every one)",
    )
    args = parser.parse_args(argv)
    if args.disagreements is not None and args.disagreements < 0:
        parser.error("--disagreements takes 0 or a positive count")
    for line in findings(args.window, args.snapshots, args.disagreements):
        print(line if line.startswith("  ") else f"- {line}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
