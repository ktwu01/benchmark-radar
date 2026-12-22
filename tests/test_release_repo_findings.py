import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from release_repo_findings import (  # noqa: E402
    UNRANKED,
    disagreement_lines,
    fit_disagreements,
    reading_date,
)


def _pair(repo: str, upvotes: int, stars: int) -> tuple[str, dict, int, int]:
    entry = {
        "name": repo.title(),
        "release_date": "2026-12-01T05:00:00+00:00",
        "status": "ranked",
        "rank": 1,
    }
    return repo, entry, upvotes, stars


# Stars roughly track upvotes, except one paper with almost no stars and one
# repository with far more stars than its paper's upvotes.
STEADY = [(3, 4), (5, 5), (8, 7), (12, 13), (20, 19), (30, 33), (45, 41), (70, 75), (100, 96)]
PAIRS = [
    *(_pair(f"o/steady-{upvotes}", upvotes, stars) for upvotes, stars in STEADY),
    _pair("o/few-stars", 60, 1),
    _pair("o/many-stars", 2, 900),
]


def _repos(rows: list[tuple]) -> list[str]:
    return [row[2] for row in rows]


def test_each_side_starts_with_the_largest_gap():
    _, _, below, _, above = fit_disagreements(PAIRS)

    assert _repos(below)[0] == "o/few-stars"
    assert _repos(above)[0] == "o/many-stars"
    assert [abs(row[0]) for row in below] == sorted((abs(row[0]) for row in below), reverse=True)
    assert [row[0] for row in above] == sorted((row[0] for row in above), reverse=True)


def test_every_pair_lands_in_exactly_one_group():
    _, _, below, on, above = fit_disagreements(PAIRS)

    assert sorted(_repos(below) + _repos(on) + _repos(above)) == sorted(r for r, *_ in PAIRS)


def test_pairs_exactly_on_the_line_are_kept_and_listed():
    pairs = [_pair(f"o/exact-{n}", n, n) for n in range(4)]

    _, _, below, on, above = fit_disagreements(pairs)
    listed = "\n".join(disagreement_lines(pairs, 0))

    assert (below, above) == ([], [])
    assert _repos(on) == [r for r, *_ in pairs]
    assert all(f"github.com/{repo}" in listed for repo, *_ in pairs)


def test_a_limit_keeps_the_largest_gaps_and_still_counts_the_rest():
    _, _, below, _, above = fit_disagreements(PAIRS)
    lines = disagreement_lines(PAIRS, 1)
    items = [line for line in lines if line.startswith("  - ")]

    assert len(items) == 2
    assert f"github.com/{_repos(below)[0]}" in items[0]
    assert f"github.com/{_repos(above)[0]}" in items[1]
    assert any(f"of {len(below)}" in line for line in lines)
    assert any(f"of {len(above)}" in line for line in lines)


def test_a_line_names_dates_and_institutions():
    repo, entry, upvotes, stars = _pair("o/few-stars", 60, 1)
    entry["institutions"] = ["Keep, Beijing, China", "Peking University"]
    entry["repository_created"] = "2025-09-22"

    item = next(
        line
        for line in disagreement_lines([*PAIRS[:-2], (repo, entry, upvotes, stars)], 0)
        if "o/few-stars" in line
    )

    assert "2026-12-01" in item and "T05:00" not in item
    assert "2025-09-22" in item
    assert "Keep, Beijing, China; Peking University" in item


@pytest.mark.parametrize(
    ("limited_reason", "expected"),
    [("placeholder_repository", "placeholder_repository"), (None, "default")],
    ids=["placeholder", "not-enough-fresh-signal"],
)
def test_an_unranked_release_says_why(limited_reason, expected):
    repo, entry, upvotes, stars = _pair("o/few-stars", 60, 1)
    entry.update(status="limited_signals", rank=None, limited_reason=limited_reason)
    pairs = [*PAIRS[:-2], (repo, entry, upvotes, stars)]

    lines = disagreement_lines(pairs, 0)
    unranked = next(line for line in lines if "o/few-stars" in line)
    ranked = next(line for line in lines if "o/steady-3)" in line)

    assert UNRANKED[expected] in unranked
    assert not any(reason in ranked for reason in UNRANKED.values())


def test_the_output_gives_the_range_of_upvote_reading_dates():
    # A reading carried forward from a day without a new one keeps its older date.
    days = ["2026-12-21", "2026-12-14", "2026-12-20"]
    pairs = []
    for i, (repo, entry, upvotes, stars) in enumerate(PAIRS):
        pairs.append((repo, {**entry, "upvotes_measured": days[i % 3]}, upvotes, stars))

    text = "\n".join(disagreement_lines(pairs, 1))

    assert "2026-12-14" in text and "2026-12-21" in text


def test_a_carried_forward_reading_keeps_its_own_date():
    newest = "2026-12-21T12:27:41+00:00"
    fresh = {"value": 29, "status": "fresh", "source_url": "https://huggingface.co/papers/x"}
    stale = {**fresh, "status": "stale", "last_successful_date": "2026-12-20"}

    assert reading_date(fresh, newest) == newest
    assert reading_date(stale, newest) == "2026-12-20"


def test_the_predicted_star_count_is_never_negative():
    # Stars below upvotes everywhere give the line a negative intercept, so at
    # zero upvotes it would predict fewer than zero stars.
    pairs = [_pair("o/none", 0, 0), *(_pair(f"o/p{u}", u, u // 3) for u in (2, 5, 9, 20, 40, 80))]

    intercept, _, below, on, above = fit_disagreements(pairs)

    assert intercept < 0
    assert all(row[1] >= 0 for row in below + on + above)


@pytest.mark.parametrize(
    "pairs",
    [PAIRS[:2], [_pair(f"o/r{i}", 7, i) for i in range(4)]],
    ids=["too-few-pairs", "one-upvote-count"],
)
def test_no_line_gives_a_reason_instead_of_failing(pairs):
    with pytest.raises(ValueError):
        fit_disagreements(pairs)
    assert len(disagreement_lines(pairs, 10)) == 1
