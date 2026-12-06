#!/usr/bin/env python3
"""Append Jason Wei's 2026 release-eval matrix to data/model_cards.yml (issue #1478).

Why: the registry held 22 documents from 2026, while the matrix covers 97 releases from 12
companies with benchmark mentions read from each company's own launch materials. kw decided on
2026-12-06 to use the matrix as a source, credited to Jason Wei. Every card this script writes
names the matrix in `compiled_from`, so a reader can tell these rows from hand-curated ones.

Rules:
- Only benchmark mentions (`x == 0`). Safety and internal evaluations the matrix keeps apart
  (`x == 1`) are not added. Scores are not added here; see issue #1478.
- A release already in the registry (same document URL, or one of the two releases listed in
  ALREADY_REGISTERED) is skipped, so no document is counted twice.
- A reported name maps to an existing benchmark id when it matches that id's name or alias
  exactly after normalisation, or through OVERRIDES. Anything else becomes a new benchmark,
  one per matrix family, with `domain: uncategorized` until someone curates it.
- `tracker_benchmarks` lists the ids whose mention came from the DataLearner tracker's
  transcription (`o == 0`) rather than from the official page.

Usage: python3 scripts/import_jason_wei_matrix.py   (run once; it refuses to run twice)
"""

import json
import re
from collections import defaultdict
from pathlib import Path
from urllib.parse import urlsplit

import yaml

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "data" / "model_cards.yml"
MATRIX = ROOT / "data" / "external" / "jason_wei_2026_release_matrix.json"
ARTIFACT = "https://claude.ai/artifact/22cBPJt6Aos6bYpjmB1BHw"
POST = "https://x.com/_jasonwei/status/2120283338640621826"
RETRIEVED = "2026-12-06"
MARKER = "compiled_from: " + ARTIFACT

ORG = {"Google DeepMind": "Google", "Alibaba (Qwen)": "Qwen"}
# Same release as an existing card under a different URL.
ALREADY_REGISTERED = {"Qwen3.8-27B", "GLM-5.3-Flash"}
GENERIC_PAGES = {"https://api-docs.deepseek.com/updates", "https://qwen.ai"}
# (family, reported name) -> id, where the alias table is ambiguous or wrong.
OVERRIDES = {
    ("τ-bench (τ² / τ³)", "τ²-bench"): "tau2_bench",
    ("τ-bench (τ² / τ³)", "τ²-Bench"): "tau2_bench",
    ("τ-bench (τ² / τ³)", "τ³-bench"): "tau3_bench",
    ("MMMU-Pro", "MMMU-Pro"): "mmmu_pro",
    ("ARC-AGI", "ARC-AGI-2"): "arc_agi_2",
    ("MultiChallenge", "MultiChallenge"): "multichallenge",
    ("Toolathlon", "Toolathlon"): "tool_decathlon",
    ("Toolathlon", "Toolathlon Verified"): "toolathlon_verified",
    ("VBench", "VBench"): "vbench",
    # MathArena Apex, not APEX-Agents: the existing apex_agents aliases "Apex" and
    # "Apex Shortlist" belong to the math benchmark.
    ("Apex (math)", "Apex"): "matharena_apex_2025",
    ("Apex (math)", "Apex Shortlist"): "matharena_apex_2025",
    ("Apex (math)", "Apex 2025"): "matharena_apex_2025",
    # The matrix keeps VoiceBench's spoken IFEval apart from IFEval; dropping the
    # parenthetical would merge the two and lose the VoiceBench mention.
    ("IFEval (VoiceBench)", "IFEval (VoiceBench)"): "ifeval_voicebench",
}
EXTRA_NEW = {
    "tau3_bench": ("τ³-bench", "τ-bench (τ² / τ³)"),
    "ifeval_voicebench": ("IFEval (VoiceBench)", "IFEval (VoiceBench)"),
}


def org_name(name):
    # The registry names Google DeepMind "Google" (tests/test_catalog.py).
    return ORG.get(name, name) if name else name


def norm(s):
    s = s.lower().replace("τ²", "tau2").replace("τ³", "tau3").replace("τ", "tau")
    s = s.replace("²", "2").replace("³", "3")
    s = re.sub(r"\(.*?\)", "", s)
    return re.sub(r"[^a-z0-9]+", "", s)


def url_key(u):
    return (
        urlsplit(u.strip())
        ._replace(fragment="")
        .geturl()
        .lower()
        .rstrip("/")
        .replace("http://", "https://")
        .replace("://www.", "://")
    )


def slug(s):
    s = s.lower().replace("τ", "tau").replace("²", "2").replace("³", "3")
    s = re.sub(r"\(.*?\)", "", s)
    return re.sub(r"_+", "_", re.sub(r"[^a-z0-9]+", "_", s)).strip("_")


def doc_type(u):
    # Match the host exactly; a substring test would also accept "arxiv.org.example.com".
    host = (urlsplit(u).hostname or "").lower()
    path = u.lower()
    if host == "arxiv.org" or host.endswith(".arxiv.org"):
        return "technical_report"
    if "system-card" in path or "system_card" in path or "systemcard" in path:
        return "system_card"
    if (
        host == "huggingface.co"
        or "model-card" in path
        or "modelcard" in path
        or "model_card" in path
    ):
        return "model_card"
    return "release_post"


def q(s):
    return json.dumps(s, ensure_ascii=False)


def main():
    text = REGISTRY.read_text(encoding="utf-8")
    if MARKER in text:
        raise SystemExit("matrix already imported")
    reg = yaml.safe_load(text)
    matrix = json.loads(MATRIX.read_text(encoding="utf-8"))

    alias = defaultdict(set)
    ids = set()
    for b in reg["benchmarks"]:
        ids.add(b["id"])
        for a in [b["name"], b["id"]] + b.get("aliases", []):
            alias[norm(a)].add(b["id"])
    seen_urls = {url_key(c["url"]) for c in reg["model_cards"]} | {
        url_key(s["url"]) for s in reg.get("source_documents", [])
    }
    registered = set(seen_urls)
    card_ids = {c["id"] for c in reg["model_cards"]}

    # Resolve every (family, name) to an id, creating one new benchmark per family.
    new = {}  # id -> {name, aliases, families, companies, creator}
    resolve = {}
    names = defaultdict(set)
    # Companies are counted over the whole matrix, including releases skipped below as
    # already registered, because the caveat states how many companies the matrix records.
    reporters = defaultdict(set)
    for r in matrix["releases"]:
        for e in r["evals"]:
            if not e["x"]:
                names[e["f"]].add(e["n"])
                reporters[(e["f"], e["n"])].add(r["co"])
    for fam, ns in names.items():
        fam_hit = alias.get(norm(fam), set())
        for n in sorted(ns):
            if (fam, n) in OVERRIDES:
                bid = OVERRIDES[(fam, n)]
            elif len(alias.get(norm(n), set())) == 1:
                bid = next(iter(alias[norm(n)]))
            elif len(fam_hit) == 1 and not alias.get(norm(n)):
                bid = next(iter(fam_hit))
            elif alias.get(norm(n)) or fam_hit:
                raise SystemExit(f"ambiguous mapping, add an override: {fam!r} / {n!r}")
            else:
                bid = slug(fam)
            resolve[(fam, n)] = bid
            if bid not in ids:
                entry = new.setdefault(
                    bid,
                    {
                        "name": EXTRA_NEW.get(bid, (fam,))[0],
                        "aliases": set(),
                        "creator": org_name(matrix["aff"].get(fam) or matrix["affx"].get(n)),
                        "companies": set(),
                    },
                )
                entry["aliases"].add(n)
                entry["companies"] |= reporters[(fam, n)]

    cards, skipped, review = [], [], []
    for r in matrix["releases"]:
        evals = [e for e in r["evals"] if not e["x"]]
        if not evals:
            continue
        keys = [url_key(u) for u in r["urls"]]
        # A shared changelog or company homepage does not identify a document; any other URL
        # already registered before this import means the release is in the registry.
        specific = [k for k in keys if k not in GENERIC_PAGES]
        if any(k in registered for k in specific) or r["model"] in ALREADY_REGISTERED:
            skipped.append(r)
            continue
        url = next((u for u, k in zip(r["urls"], keys, strict=True) if k not in seen_urls), None)
        if url is None:
            skipped.append(r)
            continue
        seen_urls.add(url_key(url))
        org = ORG.get(r["co"], r["co"])
        cid = base = "jw_" + slug(org + "_" + r["model"])[:60]
        k = 2
        while cid in card_ids:
            cid, k = f"{base}_{k}", k + 1
        card_ids.add(cid)
        bms, tracker = [], set()
        for e in evals:
            bid = resolve[(e["f"], e["n"])]
            if bid not in bms:
                bms.append(bid)
            if not e["o"]:
                tracker.add(bid)
        tracker = [
            b
            for b in bms
            if b in tracker and not any(resolve[(e["f"], e["n"])] == b and e["o"] for e in evals)
        ]
        cards.append(
            {
                "id": cid,
                "organization": org,
                "model": r["model"],
                "document_type": doc_type(url),
                "published": r["date"],
                "url": url,
                "source_urls": r["urls"],
                "basis": r["basis"],
                "benchmarks": bms,
                "tracker": tracker,
            }
        )

    # Chronology: the loader rejects a card that reports a benchmark released after it.
    released = {b["id"]: str(b["released"]) for b in reg["benchmarks"] if b.get("released")}
    for c in cards:
        late = [b for b in c["benchmarks"] if b in released and released[b] > c["published"]]
        if late:
            # Either the matrix date or the registry's `released` is wrong; neither is fixed by
            # guessing a revision date, so the mention is held back and listed for review.
            review.append((c["id"], c["published"], [(b, released[b]) for b in late]))
            c["benchmarks"] = [b for b in c["benchmarks"] if b not in late]
            c["tracker"] = [b for b in c["tracker"] if b not in late]
            c["held_back"] = late

    # Write the new benchmarks before `model_cards:` and the cards at the end of the file.
    bl = [
        "",
        "  # ---- Added from Jason Wei's 2026 release-eval matrix (issue #1478) ----",
        f"  # Source: {POST} (data as of {matrix['asOf']}). Not yet curated: domain is",
        "  # `uncategorized`, and url and released are left out until someone opens the",
        "  # benchmark's own paper or page.",
        "",
    ]
    for bid, b in sorted(new.items()):
        n = len(b["companies"])
        bl += [
            f"  - id: {bid}",
            f"    name: {q(b['name'])}",
            f"    aliases: [{', '.join(q(a) for a in sorted(b['aliases']))}]",
            "    domain: uncategorized",
        ]
        if b["creator"]:
            bl.append(f"    creator: {q(b['creator'])}")
        bl += [
            "    caveat: >-",
            f"      Added from Jason Wei's 2026 release-eval matrix, where {n} of 12 companies",
            "      reported it. Not yet curated: protocol, task set and score comparability",
            "      have not been checked against the benchmark's own documentation.",
            "",
        ]
    cl = [
        "",
        "  # ---- Added from Jason Wei's 2026 release-eval matrix (issue #1478) ----",
        f"  # Source: {POST}. Each card's `url` is the company's launch material the matrix",
        "  # cites; the mentions were read by the matrix author, not re-read here. `basis`",
        "  # says where the author read them (official page, or the DataLearner tracker's",
        "  # transcription), and `tracker_benchmarks` lists mentions taken only from the",
        "  # tracker. `published` is the release's first availability as the matrix records it.",
        "",
    ]
    for c in cards:
        cl += [
            f"  - id: {c['id']}",
            f"    organization: {q(c['organization'])}",
            f"    model: {q(c['model'])}",
            f"    document_type: {c['document_type']}",
            f"    published: {c['published']}",
        ]
        cl += [
            f"    url: {q(c['url'])}",
            f"    retrieved_at: {RETRIEVED}",
            f"    {MARKER}",
            f"    compiled_as_of: {matrix['asOf']}",
            f"    basis: {c['basis']}",
        ]
        if len(c["source_urls"]) > 1:
            cl.append(f"    source_urls: [{', '.join(q(u) for u in c['source_urls'])}]")
        cl.append(f"    benchmarks: [{', '.join(c['benchmarks'])}]")
        if c["tracker"]:
            cl.append(f"    tracker_benchmarks: [{', '.join(c['tracker'])}]")
        if c.get("held_back"):
            cl.append("    # Held back: the registry dates these benchmarks after this release.")
            cl.append(f"    held_back_benchmarks: [{', '.join(c['held_back'])}]")
        cl.append("")

    head, tail = text.split("\nmodel_cards:\n", 1)
    out = (
        head.rstrip("\n")
        + "\n"
        + "\n".join(bl)
        + "\nmodel_cards:\n"
        + tail.rstrip("\n")
        + "\n"
        + "\n".join(cl)
    )
    REGISTRY.write_text(out, encoding="utf-8")
    report = {
        "cards_added": len(cards),
        "releases_skipped": [r["model"] for r in skipped],
        "benchmarks_added": len(new),
        "mentions_added": sum(len(c["benchmarks"]) for c in cards),
        "tracker_only_mentions": sum(len(c["tracker"]) for c in cards),
        "revised_for_chronology": review,
    }
    print(json.dumps(report, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
