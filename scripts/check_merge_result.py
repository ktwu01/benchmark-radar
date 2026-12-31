"""Check a PR's merge result against current main for collisions git does not flag (#1911).

CI tests a PR against the `main` of its last run. When `main` moves, two PRs can
each give the same URL slug or logo ID to a different record, and `git merge`
reports no conflict because the lines differ. Building the merge result here
takes seconds and needs no checkout, venv or CI run.

Run from the repository root right before merging:

    git fetch origin main pull/<N>/head:refs/remotes/pr/<N>
    python scripts/check_merge_result.py pr/<N>

Exit status 0 means the merge result has no conflict, no duplicate slug and no
duplicate logo ID. Anything else prints what to fix and exits 1.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections import Counter
from typing import Any

import yaml

SLUGS_PATH = "data/catalog/benchmark_slugs.yml"
LOGO_REGISTRY_PATH = "site/data/logo-registry.json"


def _git(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=False)


def duplicate_values(mapping: dict[str, Any]) -> dict[str, list[str]]:
    """Each value held by more than one key, with those keys in sorted order."""
    counts = Counter(str(value) for value in mapping.values())
    return {
        value: sorted(key for key, held in mapping.items() if str(held) == value)
        for value, count in sorted(counts.items())
        if count > 1
    }


def _fix(path: str, keys: list[str], kept: dict[str, Any], value: str, rebuild: str) -> str:
    """How to resolve one collision without touching what `main` already froze.

    Both rebuild scripts keep every existing assignment (and the slug loader
    refuses a duplicate outright), so rerunning one alone leaves the collision.
    The PR's own entry has to go first; the rebuild then gives it a free value.
    """
    frozen = [key for key in keys if str(kept.get(key)) == value]
    added = [key for key in keys if key not in frozen]
    if frozen and added:
        return (
            f"main gives it to {', '.join(frozen)}. Delete the entry for "
            f"{', '.join(added)} from {path}, then run `{rebuild}`"
        )
    return f"keep one, delete the others from {path}, then run `{rebuild}`"


def slug_problems(text: str, base_text: str = "") -> list[str]:
    slugs = (yaml.safe_load(text) or {}).get("benchmarks") or {}
    kept = (yaml.safe_load(base_text) or {}).get("benchmarks") or {} if base_text else {}
    rebuild = "python scripts/sync_benchmark_slugs.py"
    return [
        f"slug {slug!r} is held by {', '.join(keys)}; "
        + _fix(SLUGS_PATH, keys, kept, slug, rebuild)
        for slug, keys in duplicate_values(slugs).items()
    ]


def logo_problems(text: str, base_text: str = "") -> list[str]:
    registry = json.loads(text)
    base = json.loads(base_text) if base_text else {}
    rebuild = "python scripts/build_logo_registry.py"
    problems = []
    for section in ("organizations", "models"):
        kept = base.get(section) or {}
        for logo_id, names in duplicate_values(registry.get(section) or {}).items():
            problems.append(
                f"logo ID {logo_id} is held by {', '.join(names)}; "
                + _fix(LOGO_REGISTRY_PATH, names, kept, logo_id, rebuild)
            )
    return problems


def check(ref: str, base: str) -> list[str]:
    merged = _git("merge-tree", "--write-tree", "--name-only", base, ref)
    lines = merged.stdout.splitlines()
    if merged.returncode != 0:
        if not lines:
            return [f"git merge-tree failed: {merged.stderr.strip()}"]
        conflicted = [line for line in lines[1:] if line and not line.startswith("Auto-merging")]
        files = sorted({line for line in conflicted if not line.startswith("CONFLICT")})
        return [f"merge conflict with {base} in {', '.join(files) or 'unknown files'}"]
    tree = lines[0]
    problems = []
    for path, finder in ((SLUGS_PATH, slug_problems), (LOGO_REGISTRY_PATH, logo_problems)):
        shown = _git("show", f"{tree}:{path}")
        if shown.returncode == 0:
            on_base = _git("show", f"{base}:{path}")
            problems.extend(finder(shown.stdout, on_base.stdout if on_base.returncode == 0 else ""))
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("ref", help="the PR head, for example pr/1871")
    parser.add_argument("--base", default="origin/main", help="default: origin/main")
    args = parser.parse_args(argv)
    problems = check(args.ref, args.base)
    for problem in problems:
        print(problem)
    if not problems:
        print(f"{args.ref} merges into {args.base} with no conflict or duplicate slug or logo ID")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
