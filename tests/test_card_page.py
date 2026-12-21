"""/card/: paste a benchmark's link, get its share card (#1018)."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from benchmark_radar.card_page import CARD_PAGE_PATH, card_lookup, write_card_page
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
]


def test_each_own_link_maps_to_every_benchmark_that_cites_it():
    lookup = card_lookup(LOADED)

    assert lookup["keys"] == {
        "arxiv:1905.00537": ["ax-b", "copa"],
        "gh:eric-ai-lab/mmir": ["mmir"],
        "hf:rippleripple/mmir": ["mmir"],
    }
    assert lookup["names"] == {"ax-b": "AX-b", "copa": "COPA", "mmir": "MMIR"}


def test_evidence_links_do_not_count():
    # Only the record's own artifacts name it; a link cited as evidence for
    # something else would send an author to the wrong card.
    shard = _shard("Suite", ("paper", "https://arxiv.org/abs/2601.00001"))
    shard["record"]["openness"] = {
        "evidence": [{"evidence_url": "https://huggingface.co/datasets/other/thing"}]
    }

    assert set(card_lookup([("suite", shard)])["keys"]) == {"arxiv:2601.00001"}


def test_write_card_page_writes_the_page_and_its_lookup(tmp_path):
    report = write_card_page(LOADED, tmp_path, "<header>", "<footer>", "https://example.org")

    lookup = json.loads((tmp_path / "data" / "card-lookup.json").read_text())
    assert lookup["keys"]["gh:eric-ai-lab/mmir"] == ["mmir"]
    page = (tmp_path / CARD_PAGE_PATH.strip("/") / "index.html").read_text()
    assert '<link rel="canonical" href="https://example.org/card/">' in page
    assert "/assets/card-lookup.js" in page
    assert "issues/new?template=submit-benchmark.yml" in page
    assert report["benchmark_count"] == 3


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


BUILD_SPELLINGS = [
    "https://arxiv.org/abs/2602.16763",
    "https://arxiv.org/abs/2602.16763v4",
    "https://arxiv.org/pdf/2602.16763v2.pdf",
    "https://github.com/Eric-AI-Lab/MMIR",
    "https://github.com/Eric-AI-Lab/MMIR.git",
    "https://www.github.com/openai/simple-evals",
    "https://huggingface.co/datasets/rippleripple/MMIR",
]


def test_a_pasted_link_gets_the_same_key_as_the_build():
    keys = _node(
        f"import {{ linkKey }} from {json.dumps(MODULE)};"
        f"console.log(JSON.stringify({json.dumps(BUILD_SPELLINGS)}.map(linkKey)));"
    )

    assert keys == [artifact_identifier(url) for url in BUILD_SPELLINGS]


def test_forgiving_spellings_still_find_the_benchmark():
    cases = {
        "2602.16763": "arxiv:2602.16763",
        "arXiv:2602.16763v2": "arxiv:2602.16763",
        "arxiv.org/abs/2602.16763": "arxiv:2602.16763",
        "https://arxiv.org/html/2602.16763v1": "arxiv:2602.16763",
        "https://huggingface.co/papers/2602.16763": "arxiv:2602.16763",
        "https://huggingface.co/datasets/RippleRipple/MMIR/viewer/default": "hf:rippleripple/mmir",
        "https://github.com/Eric-AI-Lab/MMIR/tree/main/data": "gh:eric-ai-lab/mmir",
        "  https://github.com/Eric-AI-Lab/MMIR  ": "gh:eric-ai-lab/mmir",
        "https://example.org/paper": None,
        "https://huggingface.co/rippleripple/some-model": None,
        "https://github.com/Eric-AI-Lab": None,
        "not a link": None,
        "": None,
    }

    keys = _node(
        f"import {{ linkKey }} from {json.dumps(MODULE)};"
        f"console.log(JSON.stringify({json.dumps(list(cases))}.map(linkKey)));"
    )

    assert dict(zip(cases, keys, strict=True)) == cases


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
    assert found[1] == {"key": "arxiv:2601.99999", "matches": []}
    assert found[2] == {"key": None, "matches": []}


def test_the_catalog_build_writes_the_card_page():
    # normalize-catalog passes the site folder; without it nothing is written
    # outside the pages directory a caller asked for.
    source = (ROOT / "src" / "benchmark_radar" / "cli.py").read_text()
    assert 'write_benchmark_pages(DEFAULT_SHARD_DIR, card_site_dir=Path("site"))' in source
