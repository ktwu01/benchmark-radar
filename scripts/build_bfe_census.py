#!/usr/bin/env python3
"""Write the frozen model-card census behind /bfe/ (data/bfe/model_card_census_v0.18.0.json).

Why frozen: kw decided the BFE page shows the registry as of release v0.18.0, so a card added
later does not move a published count. The census is therefore read from the registry at the
release commit, not from the working tree, and committed as a source input.

Counting rules, the same as Benchmarks' First Exam (arXiv:2612.02337):
- the unit is the document: a card that lists a benchmark twice counts once;
- a benchmark enters the census when 2 or more cards report it.

Usage:
  python3 scripts/build_bfe_census.py                     # registry at the v0.18.0 commit
  python3 scripts/build_bfe_census.py --registry FILE     # any registry file (tests)
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from benchmark_radar.bfe import (  # noqa: E402
    CENSUS_PATH,
    FREEZE_COMMIT,
    FREEZE_RELEASE,
    MIN_CARDS,
    build_census,
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--registry", type=Path, help="read this file instead of the release commit"
    )
    parser.add_argument("--commit", default=FREEZE_COMMIT)
    parser.add_argument("--out", type=Path, default=ROOT / CENSUS_PATH)
    args = parser.parse_args()
    if args.registry:
        text = args.registry.read_text(encoding="utf-8")
        commit = None
    else:
        text = subprocess.run(
            ["git", "-C", str(ROOT), "show", f"{args.commit}:data/model_cards.yml"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout
        commit = args.commit
    census = build_census(
        yaml.safe_load(text), source_commit=commit, release=FREEZE_RELEASE, min_cards=MIN_CARDS
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(census, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    totals = census["totals"]
    print(
        f"wrote {args.out}: {totals['model_cards']} cards, "
        f"{totals['organizations']} organizations, "
        f"{totals['benchmarks']} benchmarks in {MIN_CARDS}+ cards, {totals['mentions']:,} mentions"
    )


if __name__ == "__main__":
    main()
