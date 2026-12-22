import math
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from release_repo_findings import disagreement_lines  # noqa: E402


def _pair(repo: str, upvotes: int, stars: int) -> tuple[str, dict, int, int]:
    entry = {"name": repo.title(), "release_date": "2026-12-01T05:00:00+00:00"}
    return repo, entry, upvotes, stars


# Stars roughly track upvotes, except one paper nobody has starred yet and one
# tool that spread on GitHub.
STEADY = [(3, 4), (5, 5), (8, 7), (12, 13), (20, 19), (30, 33), (45, 41), (70, 75), (100, 96)]
PAIRS = [
    *(_pair(f"o/steady-{upvotes}", upvotes, stars) for upvotes, stars in STEADY),
    _pair("o/read-not-starred", 60, 1),
    _pair("o/starred-not-read", 2, 900),
]


def _sections(lines: list[str]) -> tuple[list[str], list[str]]:
    """Split the output into the paper-first and repo-first item lines."""
    headers = [i for i, line in enumerate(lines) if not line.startswith("  - ")]
    paper_first = lines[headers[1] + 1 : headers[2]]
    repo_first = lines[headers[2] + 1 :]
    return paper_first, repo_first


def _order(items: list[str]) -> list[str]:
    return [item.split("(github.com/")[1].split(")")[0] for item in items]


def test_each_side_starts_with_the_largest_disagreement():
    paper_first, repo_first = _sections(disagreement_lines(PAIRS, 10))

    assert _order(paper_first)[0] == "o/read-not-starred"
    assert _order(repo_first)[0] == "o/starred-not-read"


def test_every_pair_lands_on_exactly_one_side_when_nothing_is_cut():
    paper_first, repo_first = _sections(disagreement_lines(PAIRS, 0))

    listed = _order(paper_first) + _order(repo_first)
    assert sorted(listed) == sorted(repo for repo, *_ in PAIRS)


def test_a_limit_keeps_the_largest_gaps_and_reports_what_it_left_out():
    full_paper, full_repo = _sections(disagreement_lines(PAIRS, 0))
    lines = disagreement_lines(PAIRS, 1)
    paper_first, repo_first = _sections(lines)

    assert _order(paper_first) == _order(full_paper)[:1]
    assert _order(repo_first) == _order(full_repo)[:1]
    # The headers still count every repository on each side.
    assert f"of {len(full_paper)}" in lines[1]
    assert f"of {len(full_repo)}" in lines[3]


def test_a_line_names_the_release_date_and_institutions():
    repo, entry, upvotes, stars = _pair("o/read-not-starred", 60, 1)
    entry["institutions"] = ["Keep, Beijing, China", "Peking University"]

    item = next(
        line
        for line in disagreement_lines([*PAIRS[:-2], (repo, entry, upvotes, stars)], 0)
        if "o/read-not-starred" in line
    )

    assert "2026-12-01" in item and "T05:00" not in item
    assert "Keep, Beijing, China; Peking University" in item


def test_the_expected_star_count_is_never_negative():
    # Stars below upvotes everywhere give the line a negative intercept, so at
    # zero upvotes it would expect fewer than zero stars.
    pairs = [_pair("o/none", 0, 0), *(_pair(f"o/p{u}", u, u // 3) for u in (2, 5, 9, 20, 40, 80))]
    xs = [math.log1p(upvotes) for _, _, upvotes, _ in pairs]
    ys = [math.log1p(stars) for _, _, _, stars in pairs]
    assert statistics.linear_regression(xs, ys).intercept < 0

    item = next(line for line in disagreement_lines(pairs, 0) if "o/none" in line)

    assert "expects -" not in item


def test_too_few_or_identical_pairs_say_why_instead_of_failing():
    assert len(disagreement_lines(PAIRS[:2], 10)) == 1
    same_upvotes = [_pair(f"o/r{i}", 7, i) for i in range(4)]
    assert len(disagreement_lines(same_upvotes, 10)) == 1
