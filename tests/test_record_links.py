"""Author-requested record links (#1465)."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from benchmark_radar.record_links import (
    DEFAULT_RECORD_LINKS_PATH,
    RecordLinksError,
    add_author_links,
    load_record_links,
)
from benchmark_radar.record_pages import page_html
from benchmark_radar.snapshots import load_snapshots

ACL = "https://aclanthology.org/2026.emnlp-main.1078/"
DATASET = "https://huggingface.co/datasets/yucheng-du/recognition-refusal-misalignment"


def test_the_committed_file_lists_the_authors_two_links():
    links = load_record_links(DEFAULT_RECORD_LINKS_PATH)
    assert [link["url"] for link in links[("Hugging Face Papers", "2608.29109")]] == [
        ACL,
        DATASET,
    ]


def test_the_record_gets_its_author_links_without_touching_its_identity(tmp_path):
    # The record's last committed sighting, 2026-09-10. Its artifact_urls also
    # decide which records are the same work, so they must not change; the
    # committed file is not rewritten either.
    committed = Path(__file__).parents[1] / "data/snapshots/2026-09-10.json"
    copy = tmp_path / committed.name
    shutil.copyfile(committed, copy)
    before = copy.read_bytes()
    original = next(
        item for item in json.loads(before)["evidence_items"] if item["source_id"] == "2608.29109"
    )
    [snapshot] = load_snapshots(tmp_path)
    record = next(item for item in snapshot["evidence_items"] if item["source_id"] == "2608.29109")
    assert [link["url"] for link in record["author_links"]] == [ACL, DATASET]
    assert record["artifact_urls"] == original["artifact_urls"]
    others = [item for item in snapshot["evidence_items"] if item["source_id"] != "2608.29109"]
    assert all("author_links" not in item for item in others)
    assert copy.read_bytes() == before


def test_the_record_page_links_each_author_link():
    item = {
        "source": "Hugging Face Papers",
        "source_id": "2608.29109",
        "title": "Recognition-Refusal Misalignment in LLMs",
        "url": "https://huggingface.co/papers/2608.29109",
    }
    add_author_links(item)
    page = page_html("hugging-face-papers/2608.29109", item)
    assert f'href="{ACL}"' in page
    assert f'href="{DATASET}"' in page


def test_the_card_links_each_author_link():
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    script = Path("site/assets/app.js").read_text(encoding="utf-8")
    helpers = script[
        script.index("const ARTIFACT_LINK_KINDS") : script.index('// "AgentPhishing: A Benchmark')
    ]
    item = {
        "source": "Hugging Face Papers",
        "url": "https://huggingface.co/papers/2608.29109",
        "artifact_urls": ["https://arxiv.org/abs/2608.29109"],
        "author_links": [{"label": "Paper", "url": ACL}, {"label": "Data", "url": DATASET}],
    }
    program = (
        "const t = (v, p = {}) => v.replace(/{(\\w+)}/g, (_, k) => p[k]);"
        "const element = (tag, props = {}, children = []) => ({ tag, props, children });"
        "const safeHttpUrl = (v) => (typeof v === 'string' ? v : '');"
        + helpers
        + f"console.log(JSON.stringify((artifactLinks({json.dumps(item)})?.children || [])"
        + ".map((a) => a.props.attrs.href)));"
    )
    hrefs = json.loads(
        subprocess.run(
            [node, "-e", program], capture_output=True, text=True, check=True, timeout=60
        ).stdout
    )
    assert ACL in hrefs and DATASET in hrefs


@pytest.mark.parametrize(
    "entry",
    [
        {"source": "X", "requested_by": "a", "issue": 1, "links": [{"label": "l", "url": ACL}]},
        {"source": "X", "source_id": "1", "issue": 1, "links": [{"label": "l", "url": ACL}]},
        {"source": "X", "source_id": "1", "requested_by": "a", "issue": 1, "links": []},
        {
            "source": "X",
            "source_id": "1",
            "requested_by": "a",
            "issue": 1,
            "links": [{"label": "l", "url": "http://insecure.example/"}],
        },
    ],
)
def test_an_entry_missing_its_provenance_or_a_safe_link_is_refused(tmp_path, entry):
    path = tmp_path / "record_links.yml"
    path.write_text(json.dumps({"records": [entry]}), encoding="utf-8")
    with pytest.raises(RecordLinksError):
        load_record_links(path)
