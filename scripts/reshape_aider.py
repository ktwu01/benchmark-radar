"""Reshape Aider's published leaderboards into the snapshot registry's format.

Aider (Apache-2.0, repository Aider-AI/aider) keeps each leaderboard it
publishes as a YAML file of benchmark runs in aider/website/_data/. Every run
names the model, the edit format, the aider version, the run date and the pass
rates. The three files are committed verbatim, with Aider's licence, under
data/leaderboard_snapshots/aider/, at upstream commit COMMIT (#1317).

WHAT THE RESHAPE HAS TO DECIDE

Each leaderboard is its own benchmark, so the three are never pooled:

    polyglot  225 exercises in six languages     score: pass_rate_2
    edit      133 Python exercises (the older)    score: pass_rate_2
    refactor  89 refactoring exercises            score: pass_rate_1

The score is the leaderboard's headline "percent correct", so each benchmark
declares a maximum of 100 and stays on the percent scale. The refactoring runs
allow one attempt, so they record only pass_rate_1.

A run that covered its leaderboard's full exercise set, or fell at most
NEAR_COMPLETE exercises short of it, is kept (review on #1366): Aider lists
such runs on its own leaderboard, and the row's protocol says how many
exercises it covered ("224 of 225 exercises"). A run over a different set, far
fewer exercises or (once) a polyglot-sized run filed in the edit file, measured
a different denominator, so it is dropped and listed when the script runs,
never repaired.

Aider ran every model itself, so each score is third_party and measured_by
Aider. Each run keeps its own date as score_date, the day the run was made.
The run's directory name is unique per run and becomes run_id, the identity
of the observation, so one model tried with two edit formats stays two
observations. Each row's protocol names the model as Aider labels it, the
run's edit format and, where the run recorded it, the aider version, so two
runs of one model say which setting made each score.

MODEL IDENTITY (review on #1366)

Aider names models but not their organizations. For the scores to join the
model x benchmark matrix, a run's model is matched to a model the catalog
already records from another cited source, never to a name from memory:
`--identity` writes data/leaderboard_snapshots/aider_model_identity.yml from
the committed catalog, and the reshape reads that reviewed file.

A name is mapped only when it, or failing that the name without its trailing
"(setting)" such as "(whole)" or "(32k thinking)", is exactly (ignoring case)
a model_id or model_name another source records, and every such record names
one organization and one model. The entry cites one of those records. Left
unmapped, each with its reason:

    architect pairs ("DeepSeek R1 + claude-3-5-sonnet-20241022"): two models
    moving aliases ("chatgpt-4o-latest (2025-03-29)"): the model changed
    names the catalog spells two ways, or does not record at all

A mapped run takes the catalog's organization and model name, so it joins
that model's row. Every run's model_id is Aider's own label, the checkpoint
and configuration it ran, so gpt-4o-2024-05-13 and gpt-4o-2024-08-06, or
gpt-5 (high) and gpt-5 (low), stay distinct models.

The upstream files are pinned by SHA-256 and checked before anything is read.
edit_leaderboard.yml has CRLF line endings on some lines, and a patch or an
editor that normalizes them changes the bytes; the reshape then stops instead
of reading a file that is no longer upstream's.

Usage, from the repository root:

    python scripts/reshape_aider.py --identity   # refresh the model mapping, then review it
    python scripts/reshape_aider.py
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
import sys
from datetime import date
from pathlib import Path

import yaml

COMMIT = "5dc9490bb35f9729ef2c95d00a19ccd30c26339c"
UPSTREAM_DIR = "aider/website/_data"
IN_DIR = Path("data/leaderboard_snapshots/aider")
OUT_DIR = Path("data/leaderboard_snapshots")
BENCHMARKS = OUT_DIR / "aider_benchmarks_2026-11-27.csv"
IDENTITY = OUT_DIR / "aider_model_identity.yml"
CATALOG = Path("data/catalog")
SCORES = OUT_DIR / "aider_benchmark_scores_2026-11-27.csv"

UPSTREAM_SHA256 = {
    "polyglot_leaderboard.yml": "85a50b25953512d18ba4bb0c23c0b8e626fcf9a5b52d287644b8a0b44b9535de",
    "edit_leaderboard.yml": "4c437c9e22c7fff8b0d61cb8fd4bf9bdf44370783ac9b00a840a80c81319d36e",
    "refactor_leaderboard.yml": "e01b88adf869b88501d48f9b041dbbb37e77e464e1bed886bb62f6b335c60561",
}

# A run at most this many exercises short of the full set is the same
# instrument with a few exercises unscored (they failed to run), not a
# different set; it is kept and labelled with its count.
NEAR_COMPLETE = 2

# id: (file, display name, metric, score field, full exercise set)
LEADERBOARDS = {
    "polyglot": (
        "polyglot_leaderboard.yml",
        "Aider Polyglot",
        "Percent correct after two attempts (pass_rate_2)",
        "pass_rate_2",
        225,
    ),
    "edit": (
        "edit_leaderboard.yml",
        "Aider Code Editing",
        "Percent correct after two attempts (pass_rate_2)",
        "pass_rate_2",
        133,
    ),
    "refactor": (
        "refactor_leaderboard.yml",
        "Aider Refactoring",
        "Percent correct in one attempt (pass_rate_1)",
        "pass_rate_1",
        89,
    ),
}


def upstream_url(filename: str) -> str:
    return f"https://github.com/Aider-AI/aider/blob/{COMMIT}/{UPSTREAM_DIR}/{filename}"


def protocol(run: dict) -> str:
    parts = [f"edit format {run['edit_format']}"] if run.get("edit_format") else []
    if run.get("versions"):
        parts.append(f"aider {run['versions']}")
    return " · ".join(parts)


# A dated checkpoint in parentheses, as in "Command R+ (08-24)" or
# "Mistral Large 2 (2407)", names a model version, not a run setting.
CHECKPOINT = re.compile(r"\((?:\d{2}-\d{2}|\d{4})\)\s*$")


# One date per match, most specific spelling first, so an ID's YYYY-MM-DD
# is read once and its MM-DD tail is never re-read as MM-YY (#1430).
_DATE = re.compile(
    r"(?<!\d)(?:"
    r"(?P<y1>\d{4})[-_.]?(?P<m1>\d{2})[-_.]?\d{2}"  # YYYY-MM-DD, YYYYMMDD
    r"|(?P<y2>\d{4})[-_.](?P<m2>\d{2})"  # YYYY-MM
    r"|(?P<m3>\d{2})[-_.](?P<y3>\d{4})"  # MM-YYYY
    r"|(?P<m4>\d{2})[-_.](?P<y4>\d{2})"  # MM-YY
    r"|(?P<y5>\d{2})(?P<m5>\d{2})"  # YYMM
    r"|(?P<y6>\d{4})(?P<m6>\d{2})"  # YYYYMM
    r")(?!\d)"
)


_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)


def year_months(text: str) -> set[tuple[int, int]]:
    """Every (year, month) a checkpoint spelling names, across MM-YY,
    MM-YYYY, YYYY-MM, YYYY-MM-DD, YYMM, YYYYMM and YYYYMMDD (Codex on
    #1430): "08-24", "08-2024" and "2024-08" all give (2024, 8); "2407"
    gives (2024, 7); "2025-08-24" gives only (2025, 8)."""
    found: set[tuple[int, int]] = set()
    if _UUID.search(text):
        # An opaque ID carries no checkpoint, even where a group is all digits.
        return found
    # Only whole tokens made of digits can be a date: in a UUID such as
    # 025ec6b6-...-24e4388d6863 the digits touch letters, so they are not one
    # (Codex on #1430). Adjacent digit tokens are read together.
    runs = "-".join(token if token.isdigit() else " " for token in re.split(r"[-_./\s()]+", text))
    for match in _DATE.finditer(runs):
        for n in range(1, 7):
            year, month = match.group(f"y{n}"), match.group(f"m{n}")
            if year:
                y = int(year) + (2000 if len(year) == 2 else 0)
                if 2020 <= y <= 2039 and 1 <= int(month) <= 12:
                    found.add((y, int(month)))
                break
    return found


def base_label(name: str) -> str:
    """Aider's label without its trailing run setting: "o3 (high)" -> "o3"."""
    return re.sub(r"\s*\([^()]*\)\s*$", "", name).strip() or name


def _runs() -> dict[str, list[dict]]:
    runs: dict[str, list[dict]] = {}
    for benchmark_id, (filename, *_rest) in LEADERBOARDS.items():
        raw = (IN_DIR / filename).read_bytes()
        expected = UPSTREAM_SHA256.get(filename)
        if expected and hashlib.sha256(raw).hexdigest() != expected:
            raise SystemExit(
                f"{IN_DIR / filename} is not upstream's file at {COMMIT}: its SHA-256 "
                f"differs from {expected}. Restore it byte for byte from {upstream_url(filename)}."
            )
        runs[benchmark_id] = yaml.safe_load(raw.decode("utf-8"))
    return runs


def build_identity(catalog: Path = CATALOG) -> dict[str, dict]:
    """Match each Aider model name to a model other cited sources record."""
    records: dict[str, set[tuple[str, str, str, str]]] = {}
    for path in sorted(catalog.glob("*_score_observations.jsonl")):
        source = path.name.removesuffix("_score_observations.jsonl")
        if source == "aider":
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            organization = str(row.get("organization") or "").strip()
            model_name = str(row.get("model_name") or "").strip()
            if not organization or not model_name:
                continue
            record = (organization, model_name, source, str(row.get("model_id") or ""))
            for key in {row.get("model_id"), model_name}:
                if key and str(key).strip():
                    records.setdefault(str(key).strip().casefold(), set()).add(record)
    names: dict[str, bool] = {}
    for runs in _runs().values():
        for run in runs:
            name = str(run["model"])
            # An architect pair names its editor model (#1409).
            names[name] = names.get(name, False) or bool(run.get("editor_model"))
    mapped: dict[str, dict] = {}
    unmapped: dict[str, str] = {}
    for name, architect in sorted(names.items()):
        # A pair names an editor model or joins two models with " + ". A bare
        # "+" is part of one name: "Command R+ (08-24)" is one model (#1409).
        if architect or " + " in name:
            unmapped[name] = "architect pair: two models made each edit"
            continue
        if "latest" in name.casefold():
            unmapped[name] = "moving alias: the model behind it changed over time"
            continue
        # The exact name first; only if nothing records it, the name without
        # its run setting.
        hits = records.get(name.casefold())
        matched_on = "name"
        if not hits:
            hits = records.get(base_label(name).casefold())
            matched_on = "name without setting"
            checkpoint = CHECKPOINT.search(name)
            if hits and checkpoint:
                # The undated name can cover several checkpoints. Keep only the
                # records whose model ID names this one (#1409):
                # "Mistral Large 2 (2407)" matches mistral-large-2-2407, but
                # "Command R+ (08-24)" does not match command-r-plus-04-2024.
                wanted = year_months(checkpoint.group(0))
                if wanted:
                    same = {hit for hit in hits if wanted & year_months(hit[3])}
                else:
                    digits = re.sub(r"\D", "", checkpoint.group(0))
                    same = {hit for hit in hits if digits in re.sub(r"\D", "", hit[3])}
                if not same:
                    ids = ", ".join(sorted({hit[3] for hit in hits if hit[3]}))
                    unmapped[name] = (
                        f'dated checkpoint: other sources record "{base_label(name)}" only '
                        f"as another checkpoint or undated ({ids})"
                    )
                    continue
                hits = same
                matched_on = "name without setting; model ID names the same checkpoint"
        if not hits:
            unmapped[name] = "no other catalog source records this model"
            continue
        if len({(org.casefold(), model.casefold()) for org, model, _, _ in hits}) > 1:
            spelled = sorted({f"{org} / {model}" for org, model, _, _ in hits})
            unmapped[name] = "the catalog records it as more than one model: " + "; ".join(spelled)
            continue
        organization, model_name, source, model_id = min(hits)
        mapped[name] = {
            "organization": organization,
            "model_name": model_name,
            "matched_on": matched_on,
            "evidence": {"source": source, "model_id": model_id, "model_name": model_name},
        }
    return {"mapped": mapped, "unmapped": unmapped}


def reshape() -> tuple[list[dict[str, str]], list[dict[str, str]], list[str]]:
    identity = yaml.safe_load(IDENTITY.read_text(encoding="utf-8"))
    benchmarks: list[dict[str, str]] = []
    scores: list[dict[str, str]] = []
    dropped: list[str] = []
    all_runs = _runs()
    for benchmark_id, (filename, name, metric, field, full) in LEADERBOARDS.items():
        runs = all_runs[benchmark_id]
        url = upstream_url(filename)
        kept = 0
        for run in runs:
            run_id = str(run["dirname"])
            cases = run.get("test_cases")
            score = run.get(field)
            run_date = run.get("date")
            if not isinstance(cases, int) or not full - NEAR_COMPLETE <= cases <= full:
                dropped.append(f"{benchmark_id}: {run_id}: {cases} exercises, not {full}")
                continue
            if not isinstance(score, (int, float)) or isinstance(score, bool):
                dropped.append(f"{benchmark_id}: {run_id}: no numeric {field}")
                continue
            if not isinstance(run_date, (str, date)):
                dropped.append(f"{benchmark_id}: {run_id}: no run date")
                continue
            label = str(run["model"])
            match = identity["mapped"].get(label)
            if match is None and label not in identity["unmapped"]:
                raise SystemExit(
                    f"{label!r} is not in {IDENTITY}; run with --identity and review the file."
                )
            # model_id is Aider's own label: the checkpoint and configuration
            # it ran, so gpt-4o-2024-05-13 and gpt-4o-2024-08-06, or gpt-5
            # (high) and (low), stay distinct models even where the catalog
            # gives them one display name (review on #1366). The catalog
            # supplies only the display name and organization that place the
            # run on that model's row.
            model_id = label
            if match:
                model_name, organization = match["model_name"], match["organization"]
            else:
                model_name, organization = label, ""
            scores.append(
                {
                    "benchmark_id": benchmark_id,
                    "benchmark_name": name,
                    "rank": "",
                    "model_id": model_id,
                    # The directory names a run: the observation's identity.
                    "run_id": run_id,
                    "model_name": model_name,
                    "organization_name": organization,
                    "benchmark_score": str(score),
                    "self_reported": "false",
                    "measured_by": "Aider",
                    "score_date": str(run_date),
                    # The conditions a run was made under, so two runs of one
                    # model (say diff and whole) stay distinguishable.
                    "protocol": " · ".join(
                        part
                        for part in (
                            f"as Aider labels it: {label}",
                            protocol(run),
                            f"{cases} of {full} exercises" if cases != full else "",
                        )
                        if part
                    ),
                    "source_url": url,
                }
            )
            kept += 1
        benchmarks.append(
            {
                "benchmark_id": benchmark_id,
                "name": name,
                "metric": metric,
                # Every score is a percentage of the exercises solved.
                "max_score": "100",
                "unit": "percent",
                "detail_source_url": url,
                "extra_json": json.dumps(
                    {
                        "exercises": full,
                        "score_field": field,
                        "runs_published": len(runs),
                        "runs_kept": kept,
                        "upstream_commit": COMMIT,
                    },
                    sort_keys=True,
                ),
            }
        )
    return benchmarks, scores, dropped


def write(path: Path, rows: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    if "--identity" in sys.argv[1:]:
        identity = build_identity()
        IDENTITY.write_text(
            "# Generated by scripts/reshape_aider.py --identity from data/catalog; review\n"
            "# before committing. Each mapped Aider model cites the catalog record it\n"
            "# matched; each unmapped one says why (#1366).\n"
            + yaml.safe_dump(identity, allow_unicode=True, sort_keys=True, width=100),
            encoding="utf-8",
        )
        print(
            f"{len(identity['mapped'])} mapped, {len(identity['unmapped'])} unmapped -> {IDENTITY}"
        )
        return
    benchmarks, scores, dropped = reshape()
    write(BENCHMARKS, benchmarks)
    write(SCORES, scores)
    print(f"{len(benchmarks)} benchmarks, {len(scores)} score rows -> {OUT_DIR}")
    for line in dropped:
        print(f"dropped {line}")


if __name__ == "__main__":
    main()
