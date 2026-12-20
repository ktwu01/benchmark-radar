"""Export MTEB's benchmark registry into a committed, pinned snapshot (#810).

MTEB (Massive Text Embedding Benchmark, Apache-2.0, repository
embeddings-benchmark/mteb) defines each benchmark it runs, MTEB(eng, v2),
BEIR, ViDoRe and the rest, as a `Benchmark` object in its package, with a
description, a reference link, a BibTeX citation and its tasks. Its
maintainer asked for these to be on the radar in #810. This script reads that
registry from the released package and writes it, unchanged, to

    data/leaderboard_snapshots/mteb/benchmarks.json

with MTEB's licence beside it. `scripts/reshape_mteb.py` turns that file into
the catalog CSV. The build never imports `mteb` and never touches the
network: the committed JSON is the source.

PINNED VERSION

The export refuses to run against any `mteb` other than MTEB_VERSION, the
release whose git tag is MTEB_TAG_COMMIT. Each benchmark's `definition_url`
points at the line that defines it in that commit, so a reader can check every
field against the source. To refresh: install the new release, update both
constants, rerun this script and the reshape, and update the registry entry.

Run with the pinned package installed:

    pip install mteb==2.28.12
    python scripts/export_mteb_benchmarks.py
"""

from __future__ import annotations

import inspect
import json
import re
import shutil
import sys
from importlib import metadata
from pathlib import Path

MTEB_VERSION = "2.28.12"
# `git ls-remote --tags https://github.com/embeddings-benchmark/mteb 2.28.12`
MTEB_TAG_COMMIT = "7fbe406607940a4de47781f1d05eb180492ce171"
REPO_BLOB = f"https://github.com/embeddings-benchmark/mteb/blob/{MTEB_TAG_COMMIT}"

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "data/leaderboard_snapshots/mteb"


def _definition_url(name: str, package_root: Path) -> str | None:
    """The line in the pinned commit that defines the benchmark named `name`."""
    pattern = re.compile(r"""^\s*name\s*=\s*(['"])""" + re.escape(name) + r"""\1\s*,?\s*$""")
    for path in sorted((package_root / "benchmarks").rglob("*.py")):
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if pattern.match(line):
                relative = path.relative_to(package_root.parent).as_posix()
                return f"{REPO_BLOB}/{relative}#L{number}"
    return None


def _task(task) -> dict:
    meta = task.metadata
    return {
        "name": meta.name,
        "type": meta.type,
        "modalities": sorted(meta.modalities or []),
    }


def export() -> list[dict]:
    import mteb

    installed = metadata.version("mteb")
    if installed != MTEB_VERSION:
        sys.exit(f"mteb {installed} is installed; this export is pinned to {MTEB_VERSION}")
    package_root = Path(inspect.getsourcefile(mteb)).parent
    benchmarks = []
    for benchmark in sorted(mteb.get_benchmarks(), key=lambda item: item.name):
        definition = _definition_url(benchmark.name, package_root)
        if definition is None:
            sys.exit(f"{benchmark.name}: no `name=` line found in the package source")
        benchmarks.append(
            {
                "name": benchmark.name,
                "display_name": benchmark.display_name,
                "aliases": list(benchmark.aliases or ()),
                "description": benchmark.description,
                "reference": benchmark.reference,
                "citation": benchmark.citation,
                "version": benchmark.version,
                "superseded_by": benchmark.superseded_by,
                "definition_url": definition,
                "tasks": [_task(task) for task in benchmark.tasks],
            }
        )
    return benchmarks, package_root


def main() -> None:
    benchmarks, package_root = export()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    document = {
        "source": "MTEB",
        "package": "mteb",
        "version": MTEB_VERSION,
        "tag_commit": MTEB_TAG_COMMIT,
        "benchmark_count": len(benchmarks),
        "benchmarks": benchmarks,
    }
    path = OUT_DIR / "benchmarks.json"
    path.write_text(json.dumps(document, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    licence = package_root.parent / f"mteb-{MTEB_VERSION}.dist-info" / "licenses" / "LICENSE"
    shutil.copyfile(licence, OUT_DIR / "LICENSE.txt")
    print(f"{path.relative_to(ROOT)}: {len(benchmarks)} benchmarks from mteb {MTEB_VERSION}")


if __name__ == "__main__":
    main()
