"""/card/: paste a benchmark's link, get its share card (#1018)."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from benchmark_radar.card_page import (
    CARD_PAGE_PATH,
    card_lookup,
    link_groups,
    lookup_key,
    write_card_page,
)
from benchmark_radar.catalog import artifact_identifier

ROOT = Path(__file__).resolve().parents[1]
MODULE = (ROOT / "site" / "assets" / "card-lookup.js").as_uri()


def _shard(name, *artifacts):
    return {
        "record": {
            "name": name,
            "artifacts": [{"kind": kind, "url": url} for kind, url in artifacts],
        }
    }


LOADED = [
    ("ax-b", _shard("AX-b", ("paper", "https://arxiv.org/abs/1905.00537v3"))),
    ("copa", _shard("COPA", ("paper", "https://arxiv.org/pdf/1905.00537"))),
    (
        "mmir",
        _shard(
            "MMIR",
            ("repo", "https://github.com/Eric-AI-Lab/MMIR"),
            ("dataset", "https://huggingface.co/datasets/rippleripple/MMIR"),
            ("website", "https://example.org/mmir"),
        ),
    ),
    ("no-links", _shard("No Links", ("website", "https://example.org"))),
    # Model-report importers call a Hugging Face dataset a website.
    ("mrcr", _shard("MRCR", ("website", "https://huggingface.co/datasets/openai/mrcr"))),
    (
        "accel",
        _shard("Accelerate Bench", ("repo", "https://github.com/Org/Accel/blob/main/README.md")),
    ),
    ("ssp", _shard("ScreenSpot Pro", ("paper", "https://huggingface.co/papers/2504.07981"))),
]


def test_each_own_link_maps_to_every_benchmark_that_cites_it():
    lookup = card_lookup(LOADED)

    assert lookup["keys"] == {
        "arxiv:1905.00537": ["ax-b", "copa"],
        "arxiv:2504.07981": ["ssp"],
        "gh:eric-ai-lab/mmir": ["mmir"],
        "gh:org/accel": ["accel"],
        "hf:openai/mrcr": ["mrcr"],
        "hf:rippleripple/mmir": ["mmir"],
    }
    assert lookup["linked"] == {}
    assert set(lookup["names"]) == {"ax-b", "copa", "mmir", "mrcr", "accel", "ssp"}


def test_evidence_links_do_not_count():
    # Only the record's own artifacts name it; a link cited as evidence for
    # something else would send an author to the wrong card.
    shard = _shard("Suite", ("paper", "https://arxiv.org/abs/2601.00001"))
    shard["record"]["openness"] = {
        "evidence": [{"evidence_url": "https://huggingface.co/datasets/other/thing"}]
    }

    assert set(card_lookup([("suite", shard)])["keys"]) == {"arxiv:2601.00001"}


def _record(*artifacts, released=None):
    record = {"artifacts": [dict(artifact) for artifact in artifacts]}
    if released:
        record["released_reference"] = {"source_url": released}
    return record


OWN = {"kind": "paper", "url": "https://arxiv.org/abs/2507.08538", "declared": True}
CITED = {"kind": "paper", "url": "https://arxiv.org/abs/2005.14165"}


def test_declared_links_are_own_and_the_rest_are_listed_not_dropped():
    record = _record(
        OWN,
        CITED,
        {
            "kind": "dataset",
            "url": "https://huggingface.co/datasets/RMT-team/babilong",
            "declared": True,
        },
        {"kind": "dataset", "url": "https://huggingface.co/datasets/facebook/babi_qa"},
        {"kind": "repo", "url": "https://github.com/booydar/babilong"},
    )

    own, linked = link_groups(record)

    assert own == {"arxiv:2507.08538", "hf:rmt-team/babilong", "gh:booydar/babilong"}
    assert linked == {"arxiv:2005.14165", "hf:facebook/babi_qa"}


def test_unmarked_papers_are_own_only_through_the_release_document():
    mine = {"kind": "paper", "url": "https://arxiv.org/abs/2410.05363"}
    other = {"kind": "paper", "url": "https://arxiv.org/abs/2408.02718"}

    assert link_groups(_record(other, mine, released="https://arxiv.org/abs/2410.05363v2")) == (
        {"arxiv:2410.05363"},
        {"arxiv:2408.02718"},
    )
    assert link_groups(_record(other, mine)) == (set(), {"arxiv:2410.05363", "arxiv:2408.02718"})
    assert link_groups(_record(mine)) == ({"arxiv:2410.05363"}, set())


def test_several_unmarked_datasets_are_all_own():
    datasets = [
        {"kind": "dataset", "url": f"https://huggingface.co/datasets/livebench/{name}"}
        for name in ("coding", "math")
    ]

    assert link_groups(_record(*datasets)) == (
        {"hf:livebench/coding", "hf:livebench/math"},
        set(),
    )


def test_a_badge_url_falls_back_to_the_stored_paper_id():
    badge = {
        "kind": "paper",
        "id": "arxiv:2511.20272",
        "url": "https://img.shields.io/badge/Paper-arXiv:2511.20272-b31b1b.svg",
    }

    assert link_groups(_record(badge)) == ({"arxiv:2511.20272"}, set())


def test_write_card_page_writes_the_page_and_its_lookup(tmp_path):
    report = write_card_page(LOADED, tmp_path, "<header>", "<footer>", "https://example.org")

    lookup = json.loads((tmp_path / "data" / "card-lookup.json").read_text())
    assert lookup["keys"]["gh:eric-ai-lab/mmir"] == ["mmir"]
    page = (tmp_path / CARD_PAGE_PATH.strip("/") / "index.html").read_text()
    assert '<link rel="canonical" href="https://example.org/card/">' in page
    assert "/assets/card-lookup.js" in page
    assert "issues/new?template=submit-benchmark.yml" in page
    assert report["benchmark_count"] == 6


def _node(script):
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    result = subprocess.run(
        [node, "--input-type=module", "-e", script],
        check=True,
        timeout=60,
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    return json.loads(result.stdout)


# Strict spellings that catalog.artifact_identifier also accepts: the lookup
# keeps the catalog's spelling for them.
STRICT = [
    "https://arxiv.org/abs/2602.16763",
    "https://arxiv.org/abs/2602.16763v4",
    "https://arxiv.org/pdf/2602.16763v2.pdf",
    "https://github.com/Eric-AI-Lab/MMIR",
    "https://github.com/Eric-AI-Lab/MMIR.git",
    "https://www.github.com/openai/simple-evals",
    "https://huggingface.co/datasets/rippleripple/MMIR",
]
# Every case, strict or not, goes through both the build (lookup_key) and the
# browser (linkKey): one rule on both sides is what makes any spelling of a
# benchmark's link find it.
CASES = {
    **{url: artifact_identifier(url) for url in STRICT},
    "2602.16763": "arxiv:2602.16763",
    "arXiv:2602.16763v2": "arxiv:2602.16763",
    "arxiv.org/abs/2602.16763": "arxiv:2602.16763",
    "https://arxiv.org/html/2602.16763v1": "arxiv:2602.16763",
    "https://export.arxiv.org/abs/2602.16763": "arxiv:2602.16763",
    "https://huggingface.co/papers/2602.16763": "arxiv:2602.16763",
    "https://huggingface.co/datasets/RippleRipple/MMIR/viewer/default": "hf:rippleripple/mmir",
    "https://hf.co/datasets/shaghayegh/stylistic-bias": "hf:shaghayegh/stylistic-bias",
    "https://hf.co/papers/2602.16763": "arxiv:2602.16763",
    "https://huggingface.co/datasets/financial_phrasebank": "hf:financial_phrasebank",
    "https://huggingface.co/datasets/squad/viewer/plain_text": "hf:squad",
    "https://huggingface.co/datasets/Squad/tree/main": "hf:squad",
    "https://github.com/Eric-AI-Lab/MMIR/tree/main/data": "gh:eric-ai-lab/mmir",
    "https://github.com/Org/Accel/blob/main/README.md": "gh:org/accel",
    "  https://github.com/Eric-AI-Lab/MMIR  ": "gh:eric-ai-lab/mmir",
    "https://example.org/paper": None,
    "https://huggingface.co/rippleripple/some-model": None,
    "https://huggingface.co/datasets": None,
    "https://huggingface.co/spaces/org/demo": None,
    "https://github.com/Eric-AI-Lab": None,
    "https://arxiv.org/list/cs.AI/recent": None,
    "not a link": None,
    "": None,
}


def test_the_build_and_the_browser_give_every_link_the_same_key():
    browser = _node(
        f"import {{ linkKey }} from {json.dumps(MODULE)};"
        f"console.log(JSON.stringify({json.dumps(list(CASES))}.map(linkKey)));"
    )
    build = [lookup_key(link) for link in CASES]

    assert dict(zip(CASES, build, strict=True)) == CASES
    assert dict(zip(CASES, browser, strict=True)) == CASES


def test_a_shared_link_returns_every_benchmark_and_a_miss_returns_none():
    lookup = card_lookup(LOADED)

    found = _node(
        f"import {{ findBenchmarks }} from {json.dumps(MODULE)};"
        f"const lookup = {json.dumps(lookup)};"
        "console.log(JSON.stringify(["
        "findBenchmarks(lookup, 'https://arxiv.org/abs/1905.00537'),"
        "findBenchmarks(lookup, 'https://arxiv.org/abs/2601.99999'),"
        "findBenchmarks(lookup, 'not a link')]));"
    )

    assert found[0]["matches"] == [
        {"slug": "ax-b", "name": "AX-b"},
        {"slug": "copa", "name": "COPA"},
    ]
    assert found[0]["linked"] == []
    assert found[1] == {"key": "arxiv:2601.99999", "matches": [], "linked": []}
    assert found[2] == {"key": None, "matches": [], "linked": []}


def test_a_listed_link_is_found_after_the_benchmarks_that_own_it():
    lookup = {
        "keys": {"arxiv:2506.21182": ["mteb"]},
        "linked": {"arxiv:2210.07316": ["mieb", "mteb"], "arxiv:2506.21182": ["mteb"]},
        "names": {"mteb": "MTEB", "mieb": "MIEB"},
    }

    found = _node(
        f"import {{ findBenchmarks }} from {json.dumps(MODULE)};"
        f"const lookup = {json.dumps(lookup)};"
        "console.log(JSON.stringify(["
        "findBenchmarks(lookup, 'https://arxiv.org/abs/2210.07316'),"
        "findBenchmarks(lookup, 'https://arxiv.org/abs/2506.21182')]));"
    )

    assert found[0]["matches"] == []
    assert [item["slug"] for item in found[0]["linked"]] == ["mieb", "mteb"]
    # A benchmark that owns a link is not repeated among those that list it.
    assert [item["slug"] for item in found[1]["matches"]] == ["mteb"]
    assert found[1]["linked"] == []


def test_the_catalog_build_writes_the_card_page():
    # normalize-catalog passes the site folder; without it nothing is written
    # outside the pages directory a caller asked for.
    source = (ROOT / "src" / "benchmark_radar" / "cli.py").read_text()
    assert 'write_benchmark_pages(DEFAULT_SHARD_DIR, card_site_dir=Path("site"))' in source


def test_only_the_newest_submission_writes_the_page():
    # The first submission waits on the lookup download; if a second one
    # finishes first, the first must not overwrite it when it lands.
    lookup = card_lookup(LOADED)
    script = (
        "let handler; const status = {textContent: ''};"
        "const results = {items: [], replaceChildren(...xs) { this.items = xs; }};"
        "const form = {hidden: true, value: '', addEventListener(_, h) { handler = h; }};"
        "globalThis.FormData = class {"
        " constructor(f) { this.v = f.value; } get() { return this.v; } };"
        "const make = (tag) => ({tag, children: [], append(...xs) { this.children.push(...xs); },"
        " addEventListener() {}, set textContent(t) { this.text = t; },"
        " get textContent() { return this.text; }});"
        "globalThis.document = {createElement: make, querySelector(sel) {"
        " return {'[data-card-lookup]': form, '[data-card-status]': status,"
        " '[data-card-results]': results}[sel] || null; }};"
        "const pending = [];"
        "globalThis.fetch = () => new Promise((resolve) => pending.push(resolve));"
        f"await import({json.dumps(MODULE)});"
        "const submit = (value) => { form.value = value;"
        " return handler({preventDefault() {}}); };"
        "const first = submit('https://arxiv.org/abs/1905.00537');"
        "const second = submit('https://github.com/Eric-AI-Lab/MMIR');"
        f"const body = {json.dumps(lookup)};"
        "const reply = {ok: true, json: async () => body};"
        "pending[1](reply); await second;"
        "pending[0](reply); await first;"
        "const names = results.items.map((li) => li.children[1].children[0].text);"
        "console.log(JSON.stringify({status: status.textContent, names}));"
    )

    page = _node(script)

    # The newest submission's benchmark fills the cards and the status line;
    # the older one, which landed last, replaced neither.
    assert page["names"] == ["MMIR"]
    assert "MMIR" in page["status"]
