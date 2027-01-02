"""Author-requested record links (#1465), titles (#1843), descriptions and licences (#1464)."""

from __future__ import annotations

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
    add_author_links,
    apply_author_corrections,
    load_record_corrections,
    load_record_links,
)
from benchmark_radar.record_pages import page_html
from benchmark_radar.snapshots import load_snapshots, rebuild_dashboard

ACL = "https://aclanthology.org/2026.emnlp-main.1078/"
DATASET = "https://huggingface.co/datasets/yucheng-du/recognition-refusal-misalignment"


def test_the_committed_file_lists_the_authors_two_links():
    links = load_record_links(DEFAULT_RECORD_LINKS_PATH)
    assert [link["url"] for link in links[("Hugging Face Papers", "2608.29109")]] == [
        ACL,
        DATASET,
    ]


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
    # Only records the file names get links; every other record is untouched.
    named = set(load_record_links(Path(__file__).parents[1] / "data/record_links.yml"))
    assert all(
        "author_links" not in item
        for item in items
        if (item["source"], item["source_id"]) not in named
    )
    assert copy.read_bytes() == before


def test_collection_never_reads_the_links_file(tmp_path, monkeypatch):
    # The daily job loads snapshots before it writes the day's snapshot, so a
    # broken record_links.yml must not stop that load.
    broken = tmp_path / "record_links.yml"
    broken.write_text("records: [{source: X}]", encoding="utf-8")
    monkeypatch.setattr(record_links, "DEFAULT_RECORD_LINKS_PATH", broken)
    record_links._default_corrections.cache_clear()
    committed = Path(__file__).parents[1] / "data/snapshots/2026-09-10.json"
    snapshots = tmp_path / "snapshots"
    snapshots.mkdir()
    shutil.copyfile(committed, snapshots / committed.name)
    try:
        [snapshot] = load_snapshots(snapshots)
    finally:
        record_links._default_corrections.cache_clear()
    assert all("author_links" not in item for item in snapshot["evidence_items"])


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


AM_RAGBENCH = ("GitHub", "Akramtaha98/AM-RAGBench-benchmark")
AM_RAGBENCH_SOURCE_SUMMARY = (
    "Human-verified Arabic–Malay benchmark for evaluating RAG faithfulness across Quran and "
    "Wikipedia domains 1,140 QA pairs, retrieval + LLM-judge evaluation, and independent "
    "second-annotator validation."
)


def test_the_committed_file_corrects_am_ragbench_against_its_committed_sighting():
    # summary_was must equal the committed sighting's summary, or the
    # correction would never apply.
    [sighting] = [
        item
        for item in json.loads(
            (Path(__file__).parents[1] / "data/snapshots/2026-11-23.json").read_text(
                encoding="utf-8"
            )
        )["evidence_items"]
        if (item["source"], item["source_id"]) == AM_RAGBENCH
    ]
    assert sighting["summary"] == AM_RAGBENCH_SOURCE_SUMMARY
    apply_author_corrections(sighting)
    assert sighting["summary_corrected"] is True
    assert "AI-assisted second-pass consistency check" in sighting["summary"]
    assert "independent second-annotator validation" not in sighting["summary"]
    assert [entry["license"] for entry in sighting["author_licenses"]] == [
        "CC BY 4.0",
        "CC BY-NC 4.0",
        "CC BY-SA 4.0",
    ]
    assert "/blob/e4a359ab4f5a33376b9aaca7aaedc197002c979c/" in sighting["author_licenses_source"]


def test_a_correction_stops_applying_once_the_source_changes_its_description():
    corrections = {
        ("GitHub", "a/b"): {"links": [], "summary": "Corrected.", "summary_was": "Old text."}
    }
    item = {"source": "GitHub", "source_id": "a/b", "summary": "The author's new  text."}
    apply_author_corrections(item, corrections)
    assert item["summary"] == "The author's new  text."
    assert "summary_corrected" not in item
    item = {"source": "GitHub", "source_id": "a/b", "summary": "Old\ntext."}
    apply_author_corrections(item, corrections)
    assert item == {
        "source": "GitHub",
        "source_id": "a/b",
        "summary": "Corrected.",
        "summary_corrected": True,
    }


def test_the_record_page_shows_the_corrected_description_and_each_licence():
    item = {
        "source": "GitHub",
        "source_id": AM_RAGBENCH[1],
        "title": "Akramtaha98/AM-RAGBench-benchmark",
        "url": "https://github.com/Akramtaha98/AM-RAGBench-benchmark",
        "summary": AM_RAGBENCH_SOURCE_SUMMARY,
    }
    apply_author_corrections(item)
    page = page_html("github/akramtaha98/am-ragbench-benchmark", item)
    assert "AI-assisted second-pass consistency check" in page
    assert "independent second-annotator validation" not in page
    for name in (
        "quran_ar_CC-BY-4.0.jsonl",
        "quran_ms_CC-BY-NC-4.0.jsonl",
        "wiki_CC-BY-SA-4.0.jsonl",
    ):
        assert name in page
    assert "Corrected at the author" in page


@pytest.mark.parametrize(
    "extra",
    [
        {"title": "New."},
        {"title_was": "Old."},
        {"authors": ["A"]},
        {"authors_was": []},
        {"authors": [], "authors_was": []},
        {"summary": "New."},
        {"summary_was": "Old."},
        {"licenses": [{"applies_to": "a.jsonl", "license": "CC BY 4.0"}]},
        {
            "licenses": [{"applies_to": "a.jsonl"}],
            "licenses_source": "https://example.org/LICENSE.md",
        },
        {
            "licenses": [{"applies_to": "a.jsonl", "license": "CC BY 4.0"}],
            "licenses_source": "http://example.org/LICENSE.md",
        },
    ],
)
def test_a_half_given_summary_or_licence_is_refused(tmp_path, extra):
    entry = {"source": "X", "source_id": "1", "requested_by": "a", "issue": 1} | extra
    path = tmp_path / "record_links.yml"
    path.write_text(json.dumps({"records": [entry]}), encoding="utf-8")
    with pytest.raises(RecordLinksError):
        load_record_corrections(path)


def test_the_committed_file_gives_the_vamvakas_record_its_current_description():
    # The author updated the Zenodo description on 2026-12-09 and asked for
    # the record to be refreshed (#1502); the 2026-12-05 sighting has the first.
    [sighting] = [
        item
        for item in json.loads(
            (Path(__file__).parents[1] / "data/snapshots/2026-12-05.json").read_text(
                encoding="utf-8"
            )
        )["evidence_items"]
        if (item["source"], str(item["source_id"])) == ("Zenodo", "24862646")
    ]
    assert sighting["summary"].startswith("The methods and feasibility of practice")
    apply_author_corrections(sighting)
    assert sighting["summary_corrected"] is True
    assert sighting["summary"].startswith(
        "Eleftherios C. Vamvakas — Research Summary, Policy Contributions & Academic Career"
    )
    assert "&" + "nbsp;" not in sighting["summary"]


@pytest.mark.parametrize("day", ["2026-10-21", "2026-10-22"])
def test_the_committed_file_gives_event_stvg_its_revised_abstract(day):
    # Both committed sightings carry the first abstract; the authors revised
    # it (#1497), and the arXiv record now gives the new figures.
    [sighting] = [
        item
        for item in json.loads(
            (Path(__file__).parents[1] / f"data/snapshots/{day}.json").read_text(encoding="utf-8")
        )["evidence_items"]
        if (item["source"], item["source_id"]) == ("Hugging Face Papers", "2610.22444")
    ]
    assert "4,016 annotated event occurrences" in sighting["summary"]
    apply_author_corrections(sighting)
    assert sighting["summary_corrected"] is True
    assert "4,036 annotated event occurrences across eight domains" in sighting["summary"]
    assert "5.14% m-vIoU at the 10-minute horizon" in sighting["summary"]
    assert "4,016" not in sighting["summary"]


def test_the_committed_file_links_agent_vigilos_old_record_to_its_new_address():
    # #1832: the repository moved from gregl83/agent-vigilo to
    # agent-vigilo/vigilo, and the radar has a record under each name. Both are
    # kept as records; the old one points to the new, and both carry the
    # licences the repository states.
    corrections = load_record_corrections(DEFAULT_RECORD_LINKS_PATH)
    old = corrections[("GitHub", "gregl83/agent-vigilo")]
    new = corrections[("GitHub", "agent-vigilo/vigilo")]
    assert old["links"][0]["url"] == "https://github.com/agent-vigilo/vigilo"
    assert [licence["license"] for licence in old["licenses"]] == [
        "FSL-1.1-ALv2",
        "Apache 2.0",
        "Apache 2.0",
    ]
    assert new["licenses"] == old["licenses"]
    assert "summary" not in old and "summary" not in new
    [sighting] = [
        item
        for item in json.loads(
            (Path(__file__).parents[1] / "data/snapshots/2026-10-27.json").read_text(
                encoding="utf-8"
            )
        )["evidence_items"]
        if (item["source"], item["source_id"]) == ("GitHub", "gregl83/agent-vigilo")
    ]
    apply_author_corrections(sighting)
    assert sighting["author_links"] == old["links"]
    assert sighting["author_links"][0]["url"] == "https://github.com/agent-vigilo/vigilo"
    assert sighting["author_licenses_source"].startswith(
        "https://github.com/agent-vigilo/vigilo/blob/19f8a23"
    )


OPENEBFM = ("Hugging Face Papers", "2610.33005")


def test_the_committed_file_retitles_openebfm_against_its_committed_sighting():
    # title_was and summary_was must equal the committed sighting's text, or the
    # correction would never apply.
    [sighting] = [
        item
        for item in json.loads(
            (Path(__file__).parents[1] / "data/snapshots/2026-10-28.json").read_text(
                encoding="utf-8"
            )
        )["evidence_items"]
        if (item["source"], item["source_id"]) == OPENEBFM
    ]
    assert sighting["title"].startswith("OpenESM:")
    apply_author_corrections(sighting)
    assert sighting["title_corrected"] is True
    assert sighting["summary_corrected"] is True
    assert sighting["title"].startswith("OpenEBFM:")
    assert "github.com/datamllab/openebfm" in sighting["summary"]
    page = page_html("hugging-face-papers/2610.33005", sighting)
    assert "OpenEBFM" in page
    assert "OpenESM" not in page


def test_a_title_correction_stops_applying_once_the_source_changes_its_title():
    corrections = {("GitHub", "a/b"): {"links": [], "title": "Corrected", "title_was": "Old"}}
    item = {"source": "GitHub", "source_id": "a/b", "title": "The author's new title"}
    apply_author_corrections(item, corrections)
    assert item == {"source": "GitHub", "source_id": "a/b", "title": "The author's new title"}
    item = {"source": "GitHub", "source_id": "a/b", "title": " Old "}
    apply_author_corrections(item, corrections)
    assert item["title"] == "Corrected"
    assert item["title_corrected"] is True


def test_the_committed_file_credits_rag_bench_india_to_its_four_authors():
    # #1880: GitHub search gives no authors, so the page named only the source.
    [sighting] = [
        item
        for item in json.loads(
            (Path(__file__).parents[1] / "data/snapshots/2026-09-16.json").read_text(
                encoding="utf-8"
            )
        )["evidence_items"]
        if item.get("source_id") == "AbdulCantCode/RAG-Bench-India"
    ]
    assert sighting["authors"] == []
    apply_author_corrections(sighting)
    assert sighting["authors"] == [
        "Shaik Abdul Latif",
        "Sharaj G S",
        "Vishal Priya Ranjan S",
        "Karthik M",
    ]
    assert sighting["authors_corrected"] is True
    page = page_html("github/abdulcantcode/rag-bench-india", sighting)
    assert "Shaik Abdul Latif, Sharaj G S, Vishal Priya Ranjan S, Karthik M" in page
    assert "Given by the authors" in page


def test_an_author_correction_stops_applying_once_the_source_names_authors():
    corrections = {("GitHub", "a/b"): {"links": [], "authors": ["X Y"], "authors_was": []}}
    item = {"source": "GitHub", "source_id": "a/b", "authors": ["Someone"]}
    apply_author_corrections(item, corrections)
    assert item == {"source": "GitHub", "source_id": "a/b", "authors": ["Someone"]}
    item = {"source": "GitHub", "source_id": "a/b"}
    apply_author_corrections(item, corrections)
    assert item["authors"] == ["X Y"]
    assert item["authors_corrected"] is True


def _committed_sighting(snapshot: str, source_id: str) -> dict:
    [sighting] = [
        item
        for item in json.loads(
            (Path(__file__).parents[1] / f"data/snapshots/{snapshot}.json").read_text(
                encoding="utf-8"
            )
        )["evidence_items"]
        if item.get("source_id") == source_id
    ]
    return sighting


def test_the_committed_file_corrects_trustmed_vlm_at_its_authors_request():
    # #1875: title, description and author from the repository's author.
    sighting = _committed_sighting("2026-10-01", "aakibinesar/medical-vision-language-ai")
    apply_author_corrections(sighting)
    assert sighting["title"] == "TrustMed-VLM: Trustworthy Medical Vision-Language AI"
    assert sighting["authors"] == ["Aakib Bin Nesar"]
    assert sighting["summary"].startswith("An independent evaluation project")
    assert sighting["title_corrected"] and sighting["summary_corrected"]
    assert sighting["authors_corrected"]


def test_the_committed_file_credits_the_amharic_space_to_its_creator():
    # #1872, #1874 and #1878: one creator, one record, on every committed sighting.
    for snapshot in ("2026-11-28", "2026-11-29"):
        sighting = _committed_sighting(snapshot, "abdulkerim-nlp/Amharic-NLP-Evaluation")
        apply_author_corrections(sighting)
        assert sighting["authors"] == ["Abdulkerim Mussa Ahmed"]
        assert sighting["authors_corrected"] is True
        # #1890: links to the creator's two profiles.
        assert [link["url"] for link in sighting["author_links"]] == [
            "https://huggingface.co/abdulkerim-nlp",
            "https://github.com/abdulkerim27",
        ]


JDBILLIO = ("Hugging Face", "jdbillio/ai-document-review-benchmark")
EDISCOVERY_REPORT = "https://ediscoverydecoder.com/benchmarks/ai-document-review/"


def test_the_committed_file_links_the_document_review_dataset_to_its_report():
    # #1960: Hugging Face's plain-text description keeps the card's "Read the
    # benchmark and explore the full results" but drops its link. The author's
    # link is shown on the record page; the description stays the source's own.
    [sighting] = [
        item
        for item in json.loads(
            (Path(__file__).parents[1] / "data/snapshots/2026-11-22.json").read_text(
                encoding="utf-8"
            )
        )["evidence_items"]
        if (item["source"], item["source_id"]) == JDBILLIO
    ]
    summary = sighting["summary"]
    assert "Read the benchmark and explore the full results" in summary
    apply_author_corrections(sighting)
    assert [link["url"] for link in sighting["author_links"]] == [EDISCOVERY_REPORT]
    assert sighting["summary"] == summary
    assert not sighting.get("summary_corrected")
    page = page_html("hugging-face/jdbillio/ai-document-review-benchmark", sighting)
    assert f'href="{EDISCOVERY_REPORT}"' in page
