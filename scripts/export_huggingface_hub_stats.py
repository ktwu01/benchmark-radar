"""Screen every public Hugging Face dataset for evaluation sets (#1849).

`scripts/export_huggingface_bench_datasets.py` (#1806) walks the Hub's dataset
list by likes and stops at 10, so a new benchmark nobody has liked yet, or one
whose name does not contain "bench", never reaches the catalog. BenchAtlas
(https://otterllm.github.io/BenchAtlas/) screens the whole Hub instead, and
this script follows its method:

1. The base table is `datasets.parquet` from cfahlgren1/hub-stats (Apache-2.0),
   pinned at one commit (HUB_STATS_REVISION). It holds the metadata of every
   public dataset on the Hub that day. DuckDB reads only the columns it needs
   over HTTPS, so the 489 MB file is never saved to disk.
2. The Hub API (https://huggingface.co/docs/hub/api) is read page by page for
   the datasets created or changed since two days before the snapshot, and for
   every dataset carrying one of the three benchmark tags. These rows replace
   the table's by repository id.
3. Private, disabled and repeated ids are dropped, and every remaining dataset
   is screened by `evidence()`, which records the strongest visible sign that
   the repository is an evaluation set, or None.

The card description is read only to screen. Like
export_huggingface_bench_datasets.py, the output keeps short facts the Hub
publishes, never card text:

    id, created_at, likes, downloads, gated, license, arxiv ids,
    task categories, modalities, evidence

written to data/leaderboard_snapshots/huggingface_hub_stats/datasets.json with
the revision, the counts and the crawl time.

    pip install duckdb
    python scripts/export_huggingface_hub_stats.py

Needs network access to huggingface.co. No token: only public, listed repos
are read. The run reads about 0.5 GB and takes some minutes.
"""

from __future__ import annotations

import json
import re
import sys
import time
import unicodedata
import urllib.request
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "data/leaderboard_snapshots/huggingface_hub_stats/datasets.json"
CATALOG = ROOT / "data/catalog"

HUB = "https://huggingface.co"
HUB_STATS = "cfahlgren1/hub-stats"
HUB_STATS_REVISION = "6fb8ff20e2ebf3a96fc291f88c7e9b00de1d3c38"
HUB_STATS_DATE = "2026-12-27"
PARQUET = f"{HUB}/datasets/{HUB_STATS}/resolve/{HUB_STATS_REVISION}/datasets.parquet"
COLUMNS = ("_id", "id", "private", "disabled", "createdAt", "gated", "likes", "downloads")
TEXT_COLUMNS = ("description", "tags")
BENCHMARK_TAGS = ("benchmark:official", "benchmark:eval-yaml", "benchmark")
OVERLAP_DAYS = 2
PAGE_SIZE = 1000
NEXT_LINK = re.compile(r'<([^>]+)>;\s*rel="next"')

# Evidence, strongest first. Each label names what was seen, not a judgement
# of quality, and a dataset keeps only the first that applies.
EVIDENCE = {
    "official": "the Hub's benchmark:official tag",
    "eval_yaml": "an eval.yaml file (benchmark:eval-yaml tag)",
    "benchmark_tag": "a benchmark tag",
    "evaluation_tag": "an evaluation-set tag",
    "suite": "a repository of an evaluation suite's own organization (MTEB, BEIR)",
    "name": "the repository name says bench, benchmark or 评测",
    "card_statement": "the opening of the card says it is a benchmark or evaluation set",
    "run_output": (
        "a name or card sign above, but the name, tags or card mark one model's run, "
        "its outputs or training data; kept here to inspect, not imported"
    ),
}
EVALUATION_TAGS = {
    "evaluation-dataset",
    "evaluation-benchmark",
    "eval-dataset",
    "benchmark-dataset",
    "benchmarking-dataset",
    "eval-suite",
    "evaluation-suite",
    "eval-set",
}
SUITE_OWNERS = {"mteb", "beir"}
# Model outputs, run logs and leaderboard details describe a benchmark run, not
# a benchmark, whatever their name says.
OUTPUT_TAGS = {
    "eval-run",
    "evaluation-results",
    "benchmark-results",
    "model-outputs",
    "model-predictions",
}
OUTPUT_OWNERS = {
    "open-llm-leaderboard",
    "open-llm-leaderboard-old",
    "open-llm-leaderboard-v2",
    "open-llm-leaderboard-details",
}
OUTPUT_WORDS = re.compile(
    r"(?:^| )(?:results?|predictions?|outputs?|"
    r"traces?|trajectories|rollouts?|submissions?|logs?|runs?|scores|checkpoints?|"
    r"ckpt\d*|epoch\d*|step\d+|sft|dpo|train|training|pretrain|distill(?:ed|ation)?)(?: |$)"
)
OUTPUT_OPENING = re.compile(
    r"^.{0,100}?(?:(?:results|predictions|outputs|traces|trajectories|"
    r"submissions|scores) (?:of|for|from|on)|(?:training|fine tuning|pretraining) "
    r"(?:data|dataset|corpus)|(?:dataset|data|corpus) (?:used )?for (?:training|fine tuning))"
)
# A model name, a parameter count or a timestamp in the repository name marks
# one model's run on a benchmark (`swebench_verified_..._Qwen3_32B_20260501`,
# `RM-Bench-chat-Meta-Llama-3-8B-Instruct-yesno`), not the benchmark.
RUN_NAME = re.compile(
    r"(?:^| )(?:qwen|llama|glm|gpt|claude|gemini|mistral|mixtral|deepseek|gemma|olmo)"
    r"(?:\d[\w]*)?(?: |$)|(?:^| )\d+(?:\.\d+)?b(?: |$)|(?:19|20)\d{6}"
)
# A run uploader's hash suffix: `..._nl2bash-bugsseq_Q0bd72d6c`.
HASH_SUFFIX = re.compile(r"[0-9a-f]{8,}$")


def run_name(name: str) -> bool:
    """Whether a normalized repository name reads as one model's run."""
    suffix = HASH_SUFFIX.search(name)
    hashed = (
        bool(suffix) and any(c.isdigit() for c in suffix[0]) and any(c.isalpha() for c in suffix[0])
    )
    return hashed or bool(RUN_NAME.search(name))


NOT_BENCHMARK_NAME = re.compile(r"workbench|testbench|bench ?press|benchmarks? partition")
# Chinese names and cards say 基准 for benchmark, so the screen must match it.  # allow-基准
BENCH_NAME = re.compile(r"bench(?:marks?|es)?(?:v?\d+)?\b|评测|测评|基准")  # allow-基准
CARD_STATEMENT = re.compile(
    r"\b(?:a|an|the|is|this|new|first|introduce|introduces|present|presents)\b"
    r"(?: [a-z0-9]+){0,6} (?:benchmark|evaluation (?:dataset|set|suite|benchmark))\b"
    r"|\bbenchmark (?:for|of|designed to|that evaluates|to evaluate|consisting of)\b"
    r"|\b(?:dataset|set|suite|corpus) (?:designed |created |built |curated |intended )?"
    r"(?:to|for) (?:evaluat(?:e|ing|ion)|benchmark(?:ing)?)\b"
    r"|评测集|评测基准|测评集|基准测试"  # allow-基准
)


def words(text: str) -> str:
    """Casefold, NFKC, and keep words only, so `MM-Vet_v2` reads `mm vet v2`."""
    folded = unicodedata.normalize("NFKC", text).casefold()
    return " ".join(re.sub(r"[\W_]+", " ", folded).split())


def opening(description: str, length: int = 350) -> str:
    """The card's first sentences, without the Hub's truncation marker."""
    text = (description or "").split("… See the full description")[0]
    return words(text[:length])


def evidence(dataset_id: str, tags: list[str], description: str) -> str | None:
    """The strongest visible sign that a dataset is an evaluation set, or None.

    A tag is the authors' own word, so it decides before anything else. A sign
    read from the name or the card is overruled by a sign that the repository
    is one model's run, its outputs or training data; such a dataset is kept
    as ``run_output`` rather than dropped, so the call can be checked.
    """
    owner, _, repo = dataset_id.partition("/")
    owner, name = owner.lower(), words(repo)
    tagset = {str(tag).lower() for tag in tags}
    if "benchmark:official" in tagset:
        return "official"
    if "benchmark:eval-yaml" in tagset:
        return "eval_yaml"
    if tagset & {"benchmark", "benchmarks"}:
        return "benchmark_tag"
    if tagset & EVALUATION_TAGS:
        return "evaluation_tag"
    start = opening(description)
    if owner in SUITE_OWNERS:
        found = "suite"
    elif BENCH_NAME.search(name) and not NOT_BENCHMARK_NAME.search(name):
        found = "name"
    elif CARD_STATEMENT.search(start):
        found = "card_statement"
    else:
        return None
    if (
        tagset & OUTPUT_TAGS
        or owner in OUTPUT_OWNERS
        or OUTPUT_WORDS.search(name)
        or run_name(name)
        or OUTPUT_OPENING.search(start)
    ):
        return "run_output"
    return found


def tag_values(tags: list[str], prefix: str) -> list[str]:
    return sorted({tag.removeprefix(prefix) for tag in tags if tag.startswith(prefix)})


def created(value: object) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    return str(value)


def keep(row: dict, found: str) -> dict:
    """The short facts kept for one dataset. Card text is never copied."""
    tags = [str(tag) for tag in row.get("tags") or []]
    gated = row.get("gated")
    return {
        "id": row["id"],
        "created_at": created(row.get("createdAt")),
        "likes": int(row.get("likes") or 0),
        "downloads": int(row.get("downloads") or 0),
        "gated": gated if gated not in (None, "False", "false", "") else False,
        "license": tag_values(tags, "license:"),
        "arxiv": tag_values(tags, "arxiv:"),
        "task_categories": tag_values(tags, "task_categories:"),
        "modalities": tag_values(tags, "modality:"),
        "evidence": found,
    }


def fetch(url: str) -> tuple[object, str | None]:
    request = urllib.request.Request(url, headers={"User-Agent": "benchmark-radar/1849"})
    for attempt in range(5):
        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                payload = json.load(response)
                link = response.headers.get("Link") or ""
            match = NEXT_LINK.search(link)
            return payload, match.group(1) if match else None
        except OSError as error:
            if attempt == 4:
                raise SystemExit(f"{url}: {error}") from error
            time.sleep(2**attempt)
    raise AssertionError("unreachable")


def pages(label: str, **query: object):
    shown = str(query.get("sort") or "createdAt")
    url: str | None = f"{HUB}/api/datasets?{urlencode(query)}"
    while url:
        rows, url = fetch(url)
        if not isinstance(rows, list):
            raise SystemExit(f"{label}: the Hub returned a non-array payload")
        if rows:
            print(
                f"{label}: {len(rows)} rows, {shown} down to {rows[-1].get(shown)}", file=sys.stderr
            )
        yield from rows
        time.sleep(0.3)


def hub_changes(since: str) -> tuple[dict[str, dict], dict[str, int]]:
    """Datasets created or changed on or after `since`, and every tagged one."""
    changed: dict[str, dict] = {}
    for field in ("createdAt", "lastModified"):
        for row in pages(field, sort=field, direction=-1, limit=PAGE_SIZE):
            if str(row.get(field) or "")[:10] < since:
                break
            changed[row["_id"]] = row
    tagged: dict[str, int] = {}
    for tag in BENCHMARK_TAGS:
        count = 0
        for row in pages(tag, filter=tag, sort="createdAt", direction=-1, limit=PAGE_SIZE):
            changed[row["_id"]] = row
            count += 1
        tagged[tag] = count
    return changed, tagged


def snapshot_rows(skip: set[str]):
    """The pinned table's rows, read over HTTPS a batch at a time."""
    try:
        import duckdb
    except ImportError:
        raise SystemExit("this script needs DuckDB: pip install duckdb") from None
    connection = duckdb.connect()
    if PARQUET.startswith("https://"):
        connection.execute("INSTALL httpfs; LOAD httpfs;")
    columns = ", ".join(f'"{name}"' for name in COLUMNS + TEXT_COLUMNS)
    total = connection.execute(f"SELECT count(*) FROM read_parquet('{PARQUET}')").fetchone()[0]
    reader = connection.execute(f"SELECT {columns} FROM read_parquet('{PARQUET}')")
    read = 0
    while batch := reader.fetchmany(50_000):
        read += len(batch)
        print(f"hub-stats: {read:,} of {total:,} rows", file=sys.stderr)
        for values in batch:
            row = dict(zip(COLUMNS + TEXT_COLUMNS, values, strict=True))
            if row["_id"] not in skip:
                yield row
    yield {"_total": total}


def screen() -> dict:
    since = (date.fromisoformat(HUB_STATS_DATE) - timedelta(days=OVERLAP_DAYS)).isoformat()
    began = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    changed, tagged = hub_changes(since)
    seen: set[str] = set()
    kept: list[dict] = []
    screened = 0
    total = 0

    def consider(row: dict) -> None:
        nonlocal screened
        dataset_id = str(row.get("id") or "")
        if not dataset_id or row.get("private") or row.get("disabled"):
            return
        if dataset_id.lower() in seen:
            return
        seen.add(dataset_id.lower())
        screened += 1
        found = evidence(dataset_id, list(row.get("tags") or []), row.get("description") or "")
        if found:
            kept.append(keep(row, found))

    # The Hub's current rows first, so a renamed repository keeps its new id.
    for row in changed.values():
        consider(row)
    for row in snapshot_rows(set(changed)):
        if "_total" in row:
            total = row["_total"]
            continue
        consider(row)
    kept.sort(key=lambda item: (item["created_at"] or "", item["id"].lower()))
    return {
        "source": "Hugging Face Hub",
        "base_table": {
            "dataset": HUB_STATS,
            "revision": HUB_STATS_REVISION,
            "snapshot_date": HUB_STATS_DATE,
            "file": "datasets.parquet",
            "license": "apache-2.0",
            "rows": total,
        },
        "hub_api_overlay": {
            "endpoint": f"{HUB}/api/datasets",
            "changed_since": since,
            "rows": len(changed),
            "benchmark_tags": tagged,
        },
        "method": "https://otterllm.github.io/BenchAtlas/",
        "evidence": EVIDENCE,
        "crawl_began_at": began,
        "crawled_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "screened": screened,
        "dataset_count": len(kept),
        "datasets": kept,
    }


def catalog_dataset_ids() -> set[str] | None:
    """Hugging Face datasets the catalog already links, if a build exists."""
    files = list(CATALOG.glob("*_source_records.jsonl"))
    if not files:
        return None
    found: set[str] = set()
    for path in files:
        text = path.read_text(encoding="utf-8").lower()
        found.update(re.findall(r"huggingface\.co/datasets/([\w.-]+/[\w.-]+)", text))
        found.update(re.findall(r'"hf:([\w.-]+/[\w.-]+)"', text))
    return found


def dump(document: dict) -> str:
    """The document as JSON with one dataset per line, so a refresh diffs by dataset."""
    header = {key: value for key, value in document.items() if key != "datasets"}
    head = json.dumps(header, ensure_ascii=False, indent=1)[:-2]
    rows = ",\n".join(
        json.dumps(item, ensure_ascii=False, separators=(",", ":")) for item in document["datasets"]
    )
    return f'{head},\n "datasets": [\n{rows}\n ]\n}}\n'


def main() -> None:
    document = screen()
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(dump(document), encoding="utf-8")
    datasets = document["datasets"]
    print(
        f"{OUTPUT.relative_to(ROOT)}: {document['screened']:,} datasets screened, "
        f"{len(datasets):,} kept"
    )
    for label, count in Counter(item["evidence"] for item in datasets).most_common():
        print(f"  {count:>7,}  {label}")
    years = Counter((item["created_at"] or "?")[:4] for item in datasets)
    print("  by year created: " + ", ".join(f"{y} {n:,}" for y, n in sorted(years.items())))
    known = catalog_dataset_ids()
    if known is not None:
        new = sum(1 for item in datasets if item["id"].lower() not in known)
        print(f"  {new:,} of them have no Hugging Face dataset link in the current catalog")


if __name__ == "__main__":
    main()
