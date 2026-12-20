import json
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from export_report_figure_data import count_ingest_sources

from benchmark_radar.citation import (
    ARXIV_ID,
    ARXIV_URL,
    AUTHORS_BIBTEX,
    BIBTEX_KEY,
    TITLE_ARXIV,
    apa_citation,
)
from benchmark_radar.export import write_exports
from benchmark_radar.models import RadarItem, RadarRun
from benchmark_radar.snapshots import rebuild_dashboard, records_badge, write_snapshot

README = Path("README.md")
README_ZH = Path("README.zh-CN.md")
SKILL = Path("skills/benchmark-radar/SKILL.md")
TECHNICAL_REPORT = "https://arxiv.org/abs/2609.11115"
HUGGING_FACE_PAPER = "https://huggingface.co/papers/2609.11115"
LEGACY_REPORT_PDF = "https://github.com/ktwu01/benchmark-radar-paper/blob/main/main.pdf"


def _run(day: int) -> RadarRun:
    generated = datetime(2026, 8, day, 12, 15, tzinfo=UTC)
    return RadarRun(
        generated_at=generated,
        since=datetime(2026, 8, day - 1, 12, 15, tzinfo=UTC),
        items=[
            RadarItem(
                source="Hugging Face",
                source_id=f"org/dataset-{day}",
                title=f"Benchmark dataset {day}",
                url=f"https://huggingface.co/datasets/org/dataset-{day}",
                published_at=generated,
                categories=["benchmark"],
                summary="A scored evaluation dataset with documented verifier behaviour.",
                event_kind="released",
            )
        ],
        health=[],
        selection={"taxonomy_version": "taxonomy-v2", "lookback_hours": 48},
    )


def test_readme_embeds_the_data_driven_records_badge():
    # The record-count badge is the one README artifact whose whole purpose is
    # to be copied, so its URL is quoted twice: once rendered, once as a
    # copyable snippet. Both point at the published endpoint rather than at a
    # number typed into the prose, so the count cannot drift from the corpus
    # (issue #197).
    if not README.exists():  # pragma: no cover
        return
    text = README.read_text(encoding="utf-8")

    url = "https://benchmark-radar.org/data/records-badge.json"
    quoted = quote(url, safe="")
    assert f"https://img.shields.io/endpoint?url={quoted}" in text


def test_readme_badge_endpoint_filename_matches_the_dashboard_builder(tmp_path):
    # Ties the README's embedded badge URL to the writer, so renaming the
    # artifact breaks a test here rather than silently breaking the badge.
    snapshot_dir = tmp_path / "snapshots"
    write_snapshot(_run(2), snapshot_dir)
    output = tmp_path / "site" / "data" / "radar.json"

    rebuild_dashboard(snapshot_dir, output)

    assert (tmp_path / "site" / "data" / "records-badge.json").exists()


def test_leaderboard_badge_endpoint_filename_matches_the_exporter():
    # The leaderboard badge is a separate artifact produced by the export
    # layer; the README does not embed it, but the exporter contract must not
    # silently change under it.
    written = write_exports(Path(tempfile.mkdtemp()), source_url=None)
    assert written["badge"].name == "leaderboard-badge.json"


def test_records_badge_reports_the_corpus_not_a_hardcoded_number():
    # The badge derives its message from the dashboard bundle, so it can only
    # state what the corpus actually holds rather than a hand-edited count.
    dashboard = {"snapshot_count": 23, "corpus": {"observation_count": 4334}}
    document = json.loads(records_badge(dashboard))
    assert document["schemaVersion"] == 1
    assert document["label"] == "benchmark records collected"
    assert document["message"] == "4334 records · 23 days"


def test_chinese_readme_mirrors_the_english_one():
    # The owner asked for a multiple-language README; the Chinese page must
    # exist, carry the same data-driven badge, and link back to the English one
    # (issue #197).
    if not README_ZH.exists():  # pragma: no cover
        return
    zh = README_ZH.read_text(encoding="utf-8")

    url = "https://benchmark-radar.org/data/records-badge.json"
    quoted = quote(url, safe="")
    assert f"https://img.shields.io/endpoint?url={quoted}" in zh
    assert "[English](README.md)" in zh
    # The language switch sits at the top-left, above the title, with a plain
    # language label rather than a filename.
    assert '<div align="left">' in zh.split("# Benchmark Radar")[0]
    assert "[README.md](README.md)" not in zh


def test_readmes_link_the_current_technical_report():
    # The badge and resource links point at the published arXiv paper rather
    # than the source repository. The Daily Papers badge provides a second
    # discovery path.
    for readme in (README, README_ZH):
        text = readme.read_text(encoding="utf-8")
        assert f'<a href="{TECHNICAL_REPORT}">' in text
        assert f'<a href="{HUGGING_FACE_PAPER}">' in text
        assert 'src="site/assets/hf-paper-of-the-day.svg"' in text
        assert 'href="https://huggingface.co/papers/date/2026-09-14"' in text
        assert f"({TECHNICAL_REPORT})" in text
        assert LEGACY_REPORT_PDF not in text


def test_technical_report_readme_links_both_paper_pages():
    text = Path("docs/technical-report/README.md").read_text(encoding="utf-8")

    assert f'<a href="{TECHNICAL_REPORT}">' in text
    assert f'<a href="{HUGGING_FACE_PAPER}">' in text


def test_citation_metadata_prefers_the_technical_report():
    text = Path("CITATION.cff").read_text(encoding="utf-8")
    assert "preferred-citation:" in text
    assert 'doi: "10.48550/arXiv.2609.11115"' in text
    assert f'url: "{TECHNICAL_REPORT}"' in text


def test_every_hand_copied_bibtex_entry_matches_citation_py():
    """The BibTeX entry is hand-copied into five surfaces, so compare them.

    #601 shipped the arXiv entry to all five in one commit and left nothing
    checking that they agree. The next edit can update one and silently leave
    the rest stale, so each field is compared against citation.py. Whitespace
    is normalized first because the Python and JavaScript copies wrap the
    author line.
    """
    surfaces = (
        README,
        README_ZH,
        Path("CITATION.md"),
        Path("src/benchmark_radar/app_seeds.py"),
        Path("site/assets/app.js"),
    )
    fields = (
        f"@misc{{{BIBTEX_KEY},",
        f"title={{{TITLE_ARXIV}}};",
        f"author={{{AUTHORS_BIBTEX}}};",
        f"eprint={{{ARXIV_ID}}};",
        f"url={{{ARXIV_URL}}};",
    )
    for surface in surfaces:
        text = " ".join(surface.read_text(encoding="utf-8").split())
        for field in fields:
            assert field.replace(";", ",") in text, f"{surface} is missing {field}"


def test_citation_page_offers_apa_and_routes_agents_to_the_cff():
    # Issue #464: the friendly citation page leads with copy-paste APA for
    # readers and reserves CITATION.cff for AI agents, instead of sending
    # everyone to the raw .cff file.
    page = Path("CITATION.md").read_text(encoding="utf-8")
    assert apa_citation() in page
    assert "wu2026benchmarkradarlivingdatabase" in page
    assert TECHNICAL_REPORT in page
    assert "CITATION.cff" in page
    assert "AI agent" in page


def test_readmes_offer_a_short_agent_setup_prompt():
    # Regression: local-query setup should be one copy-paste command, not a second
    # maintainer manual (issue #436).
    english = README.read_text(encoding="utf-8")
    chinese = README_ZH.read_text(encoding="utf-8")
    english_section = english.split("## Query it locally", 1)[1].split("## More", 1)[0]
    chinese_section = chinese.split("## 在本地查询", 1)[1].split("## 更多", 1)[0]
    for section in (english_section, chinese_section):
        assert "npx skills add ktwu01/benchmark-radar" in section
        assert "skills/benchmark-radar/SKILL.md" in section
        assert "normalize-catalog" not in section
        assert "build-data-release" not in section


def test_readmes_expose_the_consumer_skill():
    # The setup prompt routes agents to the public, purpose-neutral consumer guide.
    assert SKILL.exists()
    skill_path = "skills/benchmark-radar/SKILL.md"
    assert skill_path in README.read_text(encoding="utf-8")
    assert skill_path in README_ZH.read_text(encoding="utf-8")


def test_consumer_skill_recovers_a_broken_cli() -> None:
    # Setup is the Skill's job, not a checklist the reader has to run: the two
    # published lines only work if the Skill installs and repairs on its own.
    text = SKILL.read_text(encoding="utf-8")
    assert "missing or broken" in text
    assert "--force-reinstall" in text
    assert "say you are installing the CLI from the official repository" in text
    assert "report what you ran" in text


def test_consumer_skill_offers_starter_example_on_setup() -> None:
    # When setup completes without a specific query, the Skill showcases a starter
    # example (e.g. popular agent benchmarks) so the user sees immediate results.
    text = SKILL.read_text(encoding="utf-8")
    assert "starter use case" in text
    assert "agent" in text
    assert "present a concise summary" in text


def test_consumer_skill_routes_related_work_to_the_draft_command() -> None:
    text = " ".join(SKILL.read_text(encoding="utf-8").split())
    assert "benchmark-radar related-work" in text
    assert "do not browse, sync, install, or call a remote API" in text


def test_consumer_skill_keeps_acceptance_with_the_agent() -> None:
    text = SKILL.read_text(encoding="utf-8")
    assert "retrieval_score" in text
    assert "idf_coverage" in text
    assert "remove conversational wrapper text" in text
    assert "no confident match" in text
    assert "call `show`" in text


def test_readmes_state_the_live_ingest_source_count() -> None:
    # Both READMEs advertise how many public sources the radar collects from.
    # The number was typed into the prose and had nothing holding it to the
    # registry, so adding a feed to config.yml or a fetcher to sources.py left
    # the claim stale. Derive it from the same helper the technical report's
    # figure data uses, so the two never disagree.
    connectors, feeds = count_ingest_sources(Path.cwd())
    total = connectors + feeds

    english = README.read_text(encoding="utf-8")
    chinese = README_ZH.read_text(encoding="utf-8")

    assert f"from {total} public sources every day" in english
    assert f"每天从 {total} 个公开来源采集" in chinese
    # Each README states the figure twice: once in the opening line and again
    # in the Abstract, which also splits it into connectors and feeds. Holding
    # only the first one let a connector PR update the headline and leave the
    # Abstract saying 37, so both READMEs contradicted themselves in the same
    # file while this test stayed green.
    assert (
        f"draws on {total} sources: {connectors} direct connectors and {feeds} first-party"
        in english
    )
    assert f"覆盖 {total} 个来源：{connectors} 个直接 connector 和 {feeds} 个机构自有的" in chinese


def test_readmes_state_the_imported_third_party_counts() -> None:
    # The acknowledgements say how many benchmarks Benchmark Saturation
    # annotated, how many runs Aider measured and how many benchmarks MTEB
    # defines. Those numbers were typed
    # into the prose too (#1477); hold them to the reports each import writes,
    # so a re-import that changes them cannot leave the READMEs stale.
    catalog = Path("data/catalog")
    saturation = json.loads(
        (catalog / "benchmark_saturation_normalization_validation.json").read_text(encoding="utf-8")
    )["source_record_count"]
    aider = json.loads(
        (catalog / "aider_normalization_validation.json").read_text(encoding="utf-8")
    )["score_observation_count"]
    mteb = json.loads((catalog / "mteb_normalization_validation.json").read_text(encoding="utf-8"))[
        "source_record_count"
    ]

    english = README.read_text(encoding="utf-8")
    chinese = README_ZH.read_text(encoding="utf-8")

    assert f"top five model scores for {saturation} benchmarks" in english
    assert f"adds {aider} runs it measured itself" in english
    assert f"人工标注了 {saturation} 个 benchmark" in chinese
    assert f"亲自测量的 {aider} 次运行" in chinese
    assert f"adds the {mteb} benchmarks it defines" in english
    assert f"贡献了它定义的 {mteb} 个 benchmark" in chinese
