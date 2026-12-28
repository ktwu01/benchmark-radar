"""Export EvalScope's benchmark registry into a committed, pinned snapshot (#360).

EvalScope (ModelScope's evaluation framework, Apache-2.0, repository
modelscope/evalscope) describes every benchmark it can run in a metadata file
committed beside its adapters:

    evalscope/benchmarks/_meta/<name>.json

Each file's `meta` block holds the benchmark's display name, dataset id, paper
link, tags, category and description. This script reads those files from a
checkout of the pinned release and writes their descriptive fields, unchanged,
to

    data/leaderboard_snapshots/evalscope/benchmarks.json

with EvalScope's licence beside it. Prompt templates, sandbox settings, sample
items and dataset statistics are left out: they describe how EvalScope runs a
benchmark, not the benchmark. `scripts/reshape_evalscope.py` turns the export
into the catalog CSV. The build never imports `evalscope` and never touches the
network: the committed JSON is the source.

PINNED VERSION

The export refuses to run on any checkout other than EVALSCOPE_TAG_COMMIT, the
commit tagged v1.16.0. Each benchmark's `source_url` points at its metadata
file in that commit, so every field can be checked against the source. To
refresh: check out the new tag, update both constants, rerun this script and
the reshape, and update the registry entry.

    git clone --depth 1 --branch v1.16.0 https://github.com/modelscope/evalscope.git /tmp/evalscope
    python scripts/export_evalscope_benchmarks.py /tmp/evalscope
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
from pathlib import Path

EVALSCOPE_VERSION = "1.16.0"
EVALSCOPE_TAG_COMMIT = "56b5ed2acca033568a76e627217bf7ac00491841"
REPOSITORY = "modelscope/evalscope"
META_DIR = "evalscope/benchmarks/_meta"
# What the benchmark is, as opposed to how EvalScope runs it.
KEPT_FIELDS = (
    "pretty_name",
    "dataset_id",
    "paper_url",
    "tags",
    "category",
    "metrics",
    "subset_list",
    "eval_split",
    "description",
)

ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = ROOT / "data/leaderboard_snapshots/evalscope"


def export(checkout: Path) -> dict:
    head = subprocess.run(
        ["git", "-C", str(checkout), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    if head != EVALSCOPE_TAG_COMMIT:
        raise SystemExit(
            f"{checkout} is at {head}, not v{EVALSCOPE_VERSION} ({EVALSCOPE_TAG_COMMIT})"
        )
    benchmarks = []
    for path in sorted((checkout / META_DIR).glob("*.json")):
        meta = json.loads(path.read_text(encoding="utf-8"))["meta"]
        benchmarks.append(
            {
                "name": path.stem,
                **{field: meta.get(field) for field in KEPT_FIELDS},
                "source_url": (
                    f"https://github.com/{REPOSITORY}/blob/{EVALSCOPE_TAG_COMMIT}/"
                    f"{META_DIR}/{path.name}"
                ),
            }
        )
    return {
        "source": f"https://github.com/{REPOSITORY}",
        "version": EVALSCOPE_VERSION,
        "tag_commit": EVALSCOPE_TAG_COMMIT,
        "benchmark_count": len(benchmarks),
        "benchmarks": benchmarks,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("checkout", type=Path, help="a clone of modelscope/evalscope at the tag")
    args = parser.parse_args()
    document = export(args.checkout)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUTPUT_DIR / "benchmarks.json").write_text(
        json.dumps(document, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    shutil.copyfile(args.checkout / "LICENSE", OUTPUT_DIR / "LICENSE.txt")
    print(f"{document['benchmark_count']} benchmarks at v{EVALSCOPE_VERSION} -> {OUTPUT_DIR}")


if __name__ == "__main__":
    main()
