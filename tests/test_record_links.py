"""Author-requested record links (#1465) and descriptions (#1497)."""

from __future__ import annotations

import gzip
import html
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from benchmark_radar import record_links
from benchmark_radar import snapshots as snapshots_module
from benchmark_radar.record_links import (
    DEFAULT_RECORD_LINKS_PATH,
    RecordLinksError,
    apply_author_request,
    load_record_links,
)
from benchmark_radar.record_pages import page_html, write_record_pages
from benchmark_radar.release_signals import ReleaseSignals
from benchmark_radar.snapshots import (
    dashboard_search_index,
    load_snapshots,
    rebuild_dashboard,
)

ACL = "https://aclanthology.org/2026.emnlp-main.1078/"
DATASET = "https://huggingface.co/datasets/yucheng-du/recognition-refusal-misalignment"


def test_the_committed_file_lists_the_authors_two_links():
    requests = load_record_links(DEFAULT_RECORD_LINKS_PATH)
    request = requests[("Hugging Face Papers", "2608.29109")]
    assert [link["url"] for link in request["author_links"]] == [ACL, DATASET]
    assert "summary" not in request


def test_the_rebuild_gives_the_record_its_author_links_without_touching_its_identity(
    tmp_path, monkeypatch
):
    # The record's last committed sighting, 2026-09-10. Its artifact_urls also
    # decide which records are the same work, so they must not change; the
    # committed file is not rewritten either.
    committed = Path(__file__).parents[1] / "data/snapshots/2026-09-10.json"
    snapshots = tmp_path / "snapshots"
    snapshots.mkdir()
    copy = snapshots / committed.name
    shutil.copyfile(committed, copy)
    before = copy.read_bytes()
    original = next(
        item for item in json.loads(before)["evidence_items"] if item["source_id"] == "2608.29109"
    )
    built: list = []

    class Stop(Exception):
        pass

    def capture(snapshots, **_):
        built.extend(snapshots)
        raise Stop

    monkeypatch.setattr(snapshots_module, "dashboard_data", capture)
    with pytest.raises(Stop):
        rebuild_dashboard(snapshots, tmp_path / "radar.json")
    items = built[0]["evidence_items"]
    [record] = [item for item in items if item["source_id"] == "2608.29109"]
    assert [link["url"] for link in record["author_links"]] == [ACL, DATASET]
    assert record["artifact_urls"] == original["artifact_urls"]
    assert record["summary"] == original["summary"]
    assert "summary_issue" not in record
    assert all("author_links" not in item for item in items if item is not record)
    assert copy.read_bytes() == before


def test_an_author_description_replaces_the_source_one_wherever_the_record_is_shown(tmp_path):
    asked = [
        ("Hugging Face Papers", "2610.22444", ["2026-10-21", "2026-10-22"], "4,016 annotated"),
        (
            "GitHub",
            "Akramtaha98/AM-RAGBench-benchmark",
            ["2026-11-23"],
            "independent second-annotator validation",
        ),
    ]
    # Cut the committed days down to the record itself and one other, so a real
    # rebuild writes the full export, the day files and the search index.
    snapshots = tmp_path / "snapshots"
    snapshots.mkdir()
    for source, source_id, days, gone in asked:
        for day in days:
            committed = Path(__file__).parents[1] / f"data/snapshots/{day}.json"
            snapshot = json.loads(committed.read_text(encoding="utf-8"))
            items = snapshot["evidence_items"]
            record = next(
                item for item in items if (item["source"], item["source_id"]) == (source, source_id)
            )
            assert gone in record["summary"]
            other = next(item for item in items if item is not record and item.get("summary"))
            snapshot["evidence_items"] = [record, other]
            (snapshots / committed.name).write_text(json.dumps(snapshot), encoding="utf-8")
    site = tmp_path / "site"
    radar = rebuild_dashboard(
        snapshots,
        site / "data/radar.json",
        # The curated catalog plays no part here and is slow to read.
        registry_path=tmp_path / "none",
        benchmark_shard_dir=tmp_path / "none",
        release_signals=ReleaseSignals(),
    )
    write_record_pages(dashboard_search_index(radar)["observations"], site)
    # No file the build writes still carries the old wording.
    written = {}
    for path in site.rglob("*"):
        if path.is_file():
            raw = path.read_bytes()
            raw = gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw
            written[path.relative_to(site).as_posix()] = raw.decode("utf-8")
    requests = load_record_links(DEFAULT_RECORD_LINKS_PATH)
    for source, source_id, _, gone in asked:
        assert [path for path, text in written.items() if gone in text] == []
        request = requests[(source, source_id)]
        slug = f"{source.lower().replace(' ', '-')}/{source_id.lower()}"
        page = written[f"records/{slug}/index.html"]
        assert html.escape(request["summary"]) in page
        assert f'issues/{request["summary_issue"]}"' in page
        assert json.dumps(request["summary"], ensure_ascii=False) in written["data/radar.json"]


def test_collection_never_reads_the_links_file(tmp_path, monkeypatch):
    # The daily job loads snapshots before it writes the day's snapshot, so a
    # broken record_links.yml must not stop that load.
    broken = tmp_path / "record_links.yml"
    broken.write_text("records: [{source: X}]", encoding="utf-8")
    monkeypatch.setattr(record_links, "DEFAULT_RECORD_LINKS_PATH", broken)
    record_links._default_links.cache_clear()
    committed = Path(__file__).parents[1] / "data/snapshots/2026-09-10.json"
    snapshots = tmp_path / "snapshots"
    snapshots.mkdir()
    shutil.copyfile(committed, snapshots / committed.name)
    try:
        [snapshot] = load_snapshots(snapshots)
    finally:
        record_links._default_links.cache_clear()
    assert all("author_links" not in item for item in snapshot["evidence_items"])


def test_the_record_page_links_each_author_link():
    item = {
        "source": "Hugging Face Papers",
        "source_id": "2608.29109",
        "title": "Recognition-Refusal Misalignment in LLMs",
        "url": "https://huggingface.co/papers/2608.29109",
    }
    apply_author_request(item)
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
    # The ACL URL also sits in artifact_urls after another paper link, so the
    # card suppresses it there as a second paper; the author's link still shows.
    item = {
        "source": "Hugging Face Papers",
        "url": "https://huggingface.co/papers/2608.29109",
        "artifact_urls": ["https://arxiv.org/abs/2608.29109", ACL],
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
