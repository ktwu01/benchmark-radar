"""Benchmarks' First Exam (BFE 1.0) levels for the benchmarks AI model cards report.

Why this module exists: the /bfe/ page and every benchmark page show a BFE level, and both
must read one validated copy of the labels and of the frozen card census. The labels come
from the BFE paper (Koutian Wu and Ergan Shang, arXiv:2612.02337); the census counts the
Benchmark Radar model-card registry frozen at release v0.18.0, so later cards do not move
the published numbers.

Source inputs, both committed under ``data/bfe/`` (see its README):

* ``model_card_levels.jsonl``: one label per benchmark that 2+ cards report, copied verbatim
  from the paper repository. A model wrote them; nobody audited them by hand.
* ``model_card_census_v0.18.0.json``: per benchmark, how many cards report it and which
  organizations; written by ``scripts/build_bfe_census.py`` from the registry at the freeze
  commit.

A record joins a label only by its exact catalog key (``model-reports:<benchmark_id>``),
never by name.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

# Anchored to the repository, not the working directory: the dashboard build also runs
# from other directories (tests, maintainer scripts) and must still find the inputs.
REPO_ROOT = Path(__file__).resolve().parents[2]
LABELS_PATH = REPO_ROOT / "data/bfe/model_card_levels.jsonl"
CENSUS_PATH = REPO_ROOT / "data/bfe/model_card_census_v0.18.0.json"
REGISTRY_PATH = REPO_ROOT / "data/model_cards.yml"

FREEZE_RELEASE = "v0.18.0"
# The merge of #1479, which v0.18.0 tags (kw decision).
FREEZE_COMMIT = "c177ce9148ee7d92a2734508b602e933ed429402"
MIN_CARDS = 2

BFE_PATH = "/bfe/"
LEVELS_ALIAS_PATH = "/levels/"
BFE_PAPER_URL = "https://arxiv.org/abs/2612.02337"
RADAR_PAPER_URL = "https://arxiv.org/abs/2609.11115"
BFE_SITE_URL = "https://benchmarkfirstexam.com/"
LABELLER_DISPLAY = "Gemini 4 Neon (Antigravity)"

LEVELS: tuple[str, ...] = tuple(f"L{i}" for i in range(13))
UNCLASSIFIED = "unclassified"
META_EVALUATION = "meta-evaluation"
ALLOWED_LEVELS = frozenset((*LEVELS, UNCLASSIFIED, META_EVALUATION))

# Short names, as on the BFE figure.
LEVEL_NAMES: dict[str, str] = {
    "L0": "Retrieval",
    "L1": "Quiz",
    "L2": "Expert quiz",
    "L3": "Real coding",
    "L4": "Long agent tasks",
    "L5": "Whole jobs",
    "L6": "Testing the tests",
    "L7": "Reproducing research",
    "L8": "Self-improvement",
    "L9": "Open problems",
    "L10": "Hidden facts",
    "L11": "Chaotic systems",
    "L12": "Laplace's demon",
}
# "A passing score requires" column of docs/kw-bench-rubric.md (BFE 1.0).
LEVEL_REQUIRES: dict[str, str] = {
    "L0": "Finding and returning information that already exists in a source.",
    "L1": "A short, fixed answer that a non-specialist could derive in minutes.",
    "L2": "A fixed answer that needs domain expertise. Experts wrote or checked the items "
    "to be hard.",
    "L3": "Changing code inside a real project, where running tests on that code decides "
    "the score.",
    "L4": "Many tool or environment actions toward one stated goal, over a long human-time "
    "horizon.",
    "L5": "A complete professional deliverable from real paid work, judged at professional "
    "quality.",
    "L6": "Judging whether a test, a grader, or a claimed result is valid.",
    "L7": "A research result the evaluator already knows: replicating it when the task "
    "names it, or rediscovering it when the task does not.",
    "L8": "An output that measurably improves an AI system over a stated baseline.",
    "L9": "A result that nobody had when the benchmark was built, checked by a verifier.",
    "L10": "A prediction of a fact that nobody knows yet, scored when the world reveals it.",
    "L11": "A prediction of a system sensitive to initial conditions, scored against "
    "observations made after the prediction.",
    "L12": "A prediction of any state of the world.",
}
EXAM_LEVELS = frozenset(LEVELS[0:3])
WORK_LEVELS = frozenset(LEVELS[3:9])
UNKNOWN_LEVELS = frozenset(LEVELS[9:])

_LABEL_FIELDS = (
    "record_id",
    "benchmark_id",
    "name",
    "level",
    "rationale",
    "evidence_url",
    "evidence_title",
    "scored_outcome",
    "labeller",
    "labelled_at",
    "rubric",
)


class BfeDataError(ValueError):
    """The BFE source inputs disagree with each other or with the registry."""


def level_group(level: str) -> str | None:
    if level in EXAM_LEVELS:
        return "exam"
    if level in WORK_LEVELS:
        return "work"
    if level in UNKNOWN_LEVELS:
        return "unknown"
    return None


def record_key(benchmark_id: str) -> str:
    return f"model-reports:{benchmark_id}"


def build_census(
    registry: dict[str, Any],
    *,
    source_commit: str | None,
    release: str = FREEZE_RELEASE,
    min_cards: int = MIN_CARDS,
) -> dict[str, Any]:
    """Count, per benchmark, the cards and organizations that report it."""
    names = {str(b["id"]): str(b["name"]) for b in registry.get("benchmarks") or []}
    cards = registry.get("model_cards") or []
    counts: Counter[str] = Counter()
    orgs: dict[str, set[str]] = {}
    for card in cards:
        for benchmark_id in {str(b) for b in card.get("benchmarks") or []}:
            counts[benchmark_id] += 1
            orgs.setdefault(benchmark_id, set()).add(str(card["organization"]))
    kept = sorted(
        (bid for bid, n in counts.items() if n >= min_cards), key=lambda b: (-counts[b], b)
    )
    by_org = Counter(str(card["organization"]) for card in cards)
    return {
        "release": release,
        "source": "data/model_cards.yml",
        "source_commit": source_commit,
        "min_cards": min_cards,
        "totals": {
            "model_cards": len(cards),
            "organizations": len(by_org),
            "benchmarks": len(kept),
            "mentions": sum(counts[b] for b in kept),
        },
        "cards_by_organization": dict(sorted(by_org.items())),
        "benchmarks": {
            bid: {
                "name": names.get(bid, bid),
                "card_count": counts[bid],
                "organizations": sorted(orgs[bid]),
            }
            for bid in kept
        },
    }


def load_labels(path: Path = LABELS_PATH) -> list[dict[str, Any]]:
    """Read and check the labels; the order of the file is kept."""
    labels: list[dict[str, Any]] = []
    seen: set[str] = set()
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        label = json.loads(line)
        missing = [field for field in _LABEL_FIELDS if field not in label]
        if missing:
            raise BfeDataError(f"{path}:{number} lacks {missing}")
        bid = str(label["benchmark_id"])
        if label["level"] not in ALLOWED_LEVELS:
            raise BfeDataError(f"{path}:{number} has level {label['level']!r} outside BFE 1.0")
        if label["record_id"] != record_key(bid):
            raise BfeDataError(f"{path}:{number} record_id does not match benchmark_id {bid}")
        if bid in seen:
            raise BfeDataError(f"{path}:{number} repeats {bid}")
        seen.add(bid)
        labels.append(label)
    return labels


def labels_by_record(path: Path = LABELS_PATH) -> dict[str, dict[str, Any]]:
    """Labels keyed by exact catalog record key; empty when the file is absent."""
    if not path.is_file():
        return {}
    return {label["record_id"]: label for label in load_labels(path)}


@dataclass(frozen=True)
class BfeData:
    labels: list[dict[str, Any]]
    census: dict[str, Any]

    @property
    def by_id(self) -> dict[str, dict[str, Any]]:
        return {label["benchmark_id"]: label for label in self.labels}


def validate(
    labels: list[dict[str, Any]], census: dict[str, Any], registry_ids: Iterable[str]
) -> None:
    """Fail when the labels, the census and the registry do not describe one population."""
    totals = census["totals"]
    rows = census["benchmarks"]
    label_ids = {label["benchmark_id"] for label in labels}
    if label_ids != set(rows):
        extra = sorted(label_ids - set(rows))[:5]
        absent = sorted(set(rows) - label_ids)[:5]
        raise BfeDataError(f"labels and census differ: only labelled {extra}, unlabelled {absent}")
    if len(rows) != totals["benchmarks"]:
        raise BfeDataError(
            f"census lists {len(rows)} benchmarks, totals say {totals['benchmarks']}"
        )
    if sum(row["card_count"] for row in rows.values()) != totals["mentions"]:
        raise BfeDataError("census card counts do not sum to its mention total")
    if any(row["card_count"] < census["min_cards"] for row in rows.values()):
        raise BfeDataError("census holds a benchmark below its own card threshold")
    by_org = census["cards_by_organization"]
    if len(by_org) != totals["organizations"] or sum(by_org.values()) != totals["model_cards"]:
        raise BfeDataError("census organization totals do not match its per-organization counts")
    unknown_orgs = {org for row in rows.values() for org in row["organizations"]} - set(by_org)
    if unknown_orgs:
        raise BfeDataError(f"census names organizations with no card: {sorted(unknown_orgs)}")
    missing = sorted(label_ids - set(registry_ids))
    if missing:
        raise BfeDataError(f"labelled ids absent from the registry: {missing[:10]}")


def registry_benchmark_ids(path: Path = REGISTRY_PATH) -> set[str]:
    registry = yaml.safe_load(path.read_text(encoding="utf-8"))
    return {str(b["id"]) for b in registry.get("benchmarks") or []}


def load_bfe(
    labels_path: Path = LABELS_PATH,
    census_path: Path = CENSUS_PATH,
    registry_path: Path = REGISTRY_PATH,
) -> BfeData:
    labels = load_labels(labels_path)
    census = json.loads(census_path.read_text(encoding="utf-8"))
    validate(labels, census, registry_benchmark_ids(registry_path))
    return BfeData(labels=labels, census=census)


def _percent(part: int, whole: int) -> int:
    return round(100 * part / whole) if whole else 0


def summary(data: BfeData) -> dict[str, Any]:
    """Every number the page headline states, computed from the inputs."""
    rows = data.census["benchmarks"]
    placed = [label for label in data.labels if label["level"] in LEVELS]
    exam = [label for label in placed if label["level"] in EXAM_LEVELS]
    work = [label for label in placed if label["level"] in WORK_LEVELS]
    unknown = sorted(
        (label for label in placed if label["level"] in UNKNOWN_LEVELS),
        key=lambda label: label["name"],
    )
    unknown_labs = sorted(
        {org for label in unknown for org in rows[label["benchmark_id"]]["organizations"]}
    )
    totals = data.census["totals"]
    return {
        "benchmarks": totals["benchmarks"],
        "model_cards": totals["model_cards"],
        "organizations": totals["organizations"],
        "mentions": totals["mentions"],
        "placed": len(placed),
        "exam": len(exam),
        "exam_percent": _percent(len(exam), len(placed)),
        "work": len(work),
        "unknown": len(unknown),
        "unknown_names": [label["name"] for label in unknown],
        "unknown_labs": unknown_labs,
        "unclassified": sum(1 for label in data.labels if label["level"] == UNCLASSIFIED),
        "meta_evaluation": sum(1 for label in data.labels if label["level"] == META_EVALUATION),
    }


def _and(items: list[str]) -> str:
    if len(items) <= 2:
        return " and ".join(items)
    return ", ".join(items[:-1]) + ", and " + items[-1]


# English templates. The same strings are the I18N keys in site/assets/app.js, so the
# Chinese page fills the same placeholders.
TITLE_ONE = (
    "AI labs grade their models on exams. Only {k} of {n} labs tests answers nobody knows yet."
)
TITLE_MANY = (
    "AI labs grade their models on exams. Only {k} of {n} labs test answers nobody knows yet."
)
SUBTITLE_COUNTS = (
    "{benchmarks} benchmarks across {cards} AI model cards from {labs} labs. Of the {placed} "
    "we could place, {exam} ({percent}%) only score a known answer."
)
SUBTITLE_UNKNOWN = "The {count} that test unknown answers, {names}, appear only in {labs}'s cards."


def headline(stats: dict[str, Any]) -> tuple[str, str, str]:
    k = len(stats["unknown_labs"])
    title = (TITLE_ONE if k == 1 else TITLE_MANY).format(k=k, n=stats["organizations"])
    counts = SUBTITLE_COUNTS.format(
        benchmarks=stats["benchmarks"],
        cards=stats["model_cards"],
        labs=stats["organizations"],
        placed=stats["placed"],
        exam=stats["exam"],
        percent=stats["exam_percent"],
    )
    unknown = SUBTITLE_UNKNOWN.format(
        count=stats["unknown"],
        names=_and(stats["unknown_names"]),
        labs=_and(stats["unknown_labs"]),
    )
    return title, counts, unknown


def site_payload(
    data: BfeData,
    page_exists: Callable[[str], bool],
    *,
    slug_for: Callable[[str], str] | None = None,
) -> dict[str, Any]:
    """The JSON the /bfe/ chart reads: one row per census benchmark, no row dropped."""
    rows = data.census["benchmarks"]
    benchmarks = []
    for label in data.labels:
        bid = label["benchmark_id"]
        slug = slug_for(bid) if slug_for is not None else bid
        row = rows[bid]
        benchmarks.append(
            {
                "id": bid,
                "name": label["name"],
                "level": label["level"],
                "cards": row["card_count"],
                "organizations": row["organizations"],
                "rationale": label["rationale"],
                "evidence_url": label["evidence_url"],
                "evidence_title": label["evidence_title"],
                "page": f"/benchmarks/{slug}/" if page_exists(slug) else None,
            }
        )
    benchmarks.sort(key=lambda b: (-b["cards"], b["name"].lower()))
    stats = summary(data)
    return {
        "schema_version": 1,
        "release": data.census["release"],
        "source_commit": data.census["source_commit"],
        "labeller": LABELLER_DISPLAY,
        "rubric": "BFE 1.0",
        "paper": BFE_PAPER_URL,
        "summary": stats,
        "cards_by_organization": data.census["cards_by_organization"],
        "levels": [
            {"level": level, "name": LEVEL_NAMES[level], "group": level_group(level)}
            for level in LEVELS
        ],
        "benchmarks": benchmarks,
    }
