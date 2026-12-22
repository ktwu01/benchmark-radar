"""Reviewed arXiv backfill: papers the forward-only feed can never deliver (#585)."""

from datetime import UTC, datetime
from pathlib import Path

import yaml

from benchmark_radar import pipeline
from benchmark_radar.briefing import _evidence_records
from benchmark_radar.cli import load_config
from benchmark_radar.daily_top import briefing_items
from benchmark_radar.models import RadarItem
from benchmark_radar.pipeline import run_pipeline
from benchmark_radar.sources import load_reviewed_arxiv_backfill

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 21, 6, tzinfo=UTC)


def _row(identifier="2602.16763", **overrides):
    row = {
        "id": identifier,
        "url": f"https://arxiv.org/abs/{identifier}",
        "title": "When AI Benchmarks Plateau: A Systematic Study of Benchmark Saturation",
        "published_at": "2026-02-18",
        "updated_at": "2026-08-06",
        "abstract_excerpt": "We analyze benchmark saturation across 60 LLM benchmarks.",
        "requested_in": "https://github.com/ktwu01/benchmark-radar/issues/585",
    }
    row.update(overrides)
    return row


def _write(tmp_path, rows):
    path = tmp_path / "arxiv_backfill.yml"
    path.write_text(yaml.safe_dump({"records": rows}), encoding="utf-8")
    return path


def _config(path):
    return {
        "radar": {
            "lookback_hours": 48,
            "max_items_per_source": 10,
            "report_limit": 10,
            "minimum_score": 0,
        },
        "taxonomy": {"benchmark": ["benchmark"]},
        "sources": {
            "arxiv": {
                "enabled": True,
                "required": True,
                "allow_empty": True,
                "reviewed_backfill": str(path),
            }
        },
    }


def _live(identifier="2612.00001", title="A New LLM Evaluation Benchmark"):
    return RadarItem(
        source="arXiv",
        source_id=identifier,
        title=title,
        url=f"https://arxiv.org/abs/{identifier}",
        published_at=datetime(2026, 12, 20, tzinfo=UTC),
        summary="We release a benchmark dataset for language model evaluation.",
        event_kind="released",
        parser_version="arxiv-rss/1",
    )


def test_every_committed_row_loads():
    # The daily run only warns on a bad row so it can never lose the snapshot;
    # this is the check that stops one being merged.
    path = ROOT / "data" / "arxiv_backfill.yml"
    items, warnings = load_reviewed_arxiv_backfill(path, now=datetime.now(UTC))

    assert warnings == []
    assert items
    raw_rows = yaml.safe_load(path.read_text(encoding="utf-8"))["records"]
    assert len(items) == len(raw_rows)


def test_every_committed_row_survives_selection():
    # A row that loads can still be dropped: the pipeline keeps a paper only
    # when its title or excerpt matches a taxonomy category, and marks it seen
    # either way, so a row whose excerpt matches nothing is lost for good
    # (Codex on #1724). Score each row exactly as the daily run does.
    path = ROOT / "data" / "arxiv_backfill.yml"
    items, _ = load_reviewed_arxiv_backfill(path, now=datetime.now(UTC))
    taxonomy = load_config(ROOT / "config.yml")["taxonomy"]
    for item in items:
        scored = pipeline.score_item(item, taxonomy)
        assert scored.categories, f"{item.source_id} matches no taxonomy category"
        assert not scored.suppression_reasons, (item.source_id, scored.suppression_reasons)


def test_the_two_papers_from_the_issue_are_listed():
    items, _ = load_reviewed_arxiv_backfill(ROOT / "data" / "arxiv_backfill.yml", now=NOW)

    assert {item.source_id for item in items} >= {"2602.16763", "2602.11898"}


def test_rows_become_discovered_arxiv_records_not_releases(tmp_path):
    items, warnings = load_reviewed_arxiv_backfill(_write(tmp_path, [_row()]), now=NOW)

    assert warnings == []
    [paper] = items
    assert paper.source == "arXiv"
    assert paper.source_id == "2602.16763"
    assert paper.event_kind == "discovered"
    assert paper.published_at == datetime(2026, 2, 18, tzinfo=UTC)
    assert paper.updated_at == datetime(2026, 8, 6, tzinfo=UTC)


def test_bad_rows_are_skipped_with_a_warning_and_the_rest_load(tmp_path):
    rows = [
        _row(),
        _row("2602.16763"),  # repeated
        _row("arXiv:2602.11898"),  # not a bare id
        _row("2602.11898", url="https://arxiv.org/pdf/2602.11898"),
        _row("2603.00001", updated_at="2026-01-01"),  # before published_at
        _row("2603.00002", updated_at="2027-06-01"),  # future
        _row("2603.00003", title=""),
        _row("2603.00004", requested_in=None),
        _row("2603.00005", stars=10),  # unknown field
        _row(2603.00006),  # unquoted: YAML reads it as a float
        "not a mapping",
    ]

    items, warnings = load_reviewed_arxiv_backfill(_write(tmp_path, rows), now=NOW)

    assert [item.source_id for item in items] == ["2602.16763"]
    assert len(warnings) == len(rows) - 1
    assert all(warning.startswith("Reviewed backfill row") for warning in warnings)


def test_an_unreadable_file_warns_instead_of_raising(tmp_path):
    broken = tmp_path / "arxiv_backfill.yml"
    broken.write_text("records: [unclosed", encoding="utf-8")

    for path in (broken, tmp_path / "missing.yml"):
        items, warnings = load_reviewed_arxiv_backfill(path, now=NOW)
        assert items == []
        assert len(warnings) == 1


def test_a_backfilled_paper_enters_once_and_does_not_mask_the_live_count(tmp_path, monkeypatch):
    live = _live()
    monkeypatch.setitem(pipeline.SOURCE_FETCHERS, "arxiv", lambda c, s, n: [live])
    config = _config(_write(tmp_path, [_row()]))

    first = run_pipeline(config, NOW)

    by_id = {item.source_id: item for item in first.items}
    assert set(by_id) == {"2612.00001", "2602.16763"}
    assert by_id["2602.16763"].event_kind == "discovered"
    assert by_id["2602.16763"].discovered_at == NOW
    [health] = first.health
    assert health.ok
    assert health.item_count == 1  # what the live feed returned
    assert "Added 1 reviewed backfill record(s)" in (health.error or "")
    assert "2602.16763" in first.discovery_state["arxiv"]

    previous = {"discovery_state": first.discovery_state}
    second = run_pipeline(config, NOW.replace(day=22), previous_snapshot=previous)

    assert "2602.16763" not in {item.source_id for item in second.items}
    assert second.selection["fetched"] == 1


def test_a_live_copy_of_the_same_paper_wins(tmp_path, monkeypatch):
    live = _live("2602.16763", title="When AI Benchmarks Plateau")
    monkeypatch.setitem(pipeline.SOURCE_FETCHERS, "arxiv", lambda c, s, n: [live])

    run = run_pipeline(_config(_write(tmp_path, [_row()])), NOW)

    [paper] = [item for item in run.items if item.source_id == "2602.16763"]
    assert paper.event_kind == "released"
    assert paper.parser_version == "arxiv-rss/1"


def test_a_broken_backfill_file_does_not_fail_the_required_source(tmp_path, monkeypatch):
    broken = tmp_path / "arxiv_backfill.yml"
    broken.write_text("records: [unclosed", encoding="utf-8")
    monkeypatch.setitem(pipeline.SOURCE_FETCHERS, "arxiv", lambda c, s, n: [_live()])

    run = run_pipeline(_config(broken), NOW)

    [health] = run.health
    assert health.ok
    assert "Reviewed backfill skipped" in (health.error or "")
    assert [item.source_id for item in run.items] == ["2612.00001"]


def test_a_relative_path_resolves_beside_the_config_file(tmp_path, monkeypatch):
    (tmp_path / "data").mkdir()
    config_path = tmp_path / "config.yml"
    config_path.write_text(
        yaml.safe_dump({"sources": {"arxiv": {"reviewed_backfill": "data/arxiv_backfill.yml"}}}),
        encoding="utf-8",
    )
    monkeypatch.chdir(ROOT)

    config = load_config(config_path)

    assert config["sources"]["arxiv"]["reviewed_backfill"] == str(
        tmp_path / "data" / "arxiv_backfill.yml"
    )


def test_an_unquoted_id_is_skipped_with_a_hint(tmp_path):
    path = tmp_path / "arxiv_backfill.yml"
    path.write_text(
        "records:\n"
        "  - id: 2602.16763\n"
        "    url: https://arxiv.org/abs/2602.16763\n"
        "    title: When AI Benchmarks Plateau\n"
        "    published_at: '2026-02-18'\n"
        "    updated_at: '2026-08-06'\n"
        "    abstract_excerpt: We analyze benchmark saturation.\n"
        "    requested_in: https://github.com/ktwu01/benchmark-radar/issues/585\n",
        encoding="utf-8",
    )

    items, warnings = load_reviewed_arxiv_backfill(path, now=NOW)

    assert items == []
    assert len(warnings) == 1
    assert "quoted" in warnings[0]


def test_an_unexpected_loader_error_does_not_fail_the_required_source(tmp_path, monkeypatch):
    def explode(path, *, now):
        raise AttributeError("boom")

    monkeypatch.setattr(pipeline, "load_reviewed_arxiv_backfill", explode)
    monkeypatch.setitem(pipeline.SOURCE_FETCHERS, "arxiv", lambda c, s, n: [_live()])

    run = run_pipeline(_config(_write(tmp_path, [_row()])), NOW)

    [health] = run.health
    assert health.ok
    assert "Reviewed backfill skipped" in (health.error or "")
    assert [item.source_id for item in run.items] == ["2612.00001"]


def _evidence(identifier, title, *, backfill):
    return {
        "source": "arXiv",
        "source_id": identifier,
        "title": title,
        "url": f"https://arxiv.org/abs/{identifier}",
        "summary": "We release a benchmark.",
        "categories": ["benchmark"],
        "event_kind": "discovered" if backfill else "released",
        "parser_version": "arxiv-backfill/1" if backfill else "arxiv-rss/1",
        "total_score": 90 if backfill else 10,
    }


def test_the_briefing_never_reads_a_backfilled_paper_as_new_today():
    backfilled = _evidence("2602.16763", "When AI Benchmarks Plateau", backfill=True)
    new = _evidence("2612.00001", "A New Benchmark", backfill=False)

    selected = _evidence_records([{"date": "2026-12-21", "evidence_items": [backfilled, new]}])

    assert [item["source_id"] for item in selected] == ["2612.00001"]


def test_a_briefing_citation_of_a_backfilled_paper_takes_no_card():
    backfilled = _evidence("2602.16763", "When AI Benchmarks Plateau", backfill=True)
    new = _evidence("2612.00001", "A New Benchmark", backfill=False)
    snapshot = {
        "evidence_items": [backfilled, new],
        "briefing": {
            "generator": "openai-responses",
            "bullets": [
                "Saturation study. Evidence: E001. High confidence.",
                "A new benchmark. Evidence: E002. High confidence.",
            ],
            "citations": [
                {"id": "E001", "url": backfilled["url"], "title": backfilled["title"]},
                {"id": "E002", "url": new["url"], "title": new["title"]},
            ],
        },
    }

    picked = briefing_items(snapshot)

    assert [item["source_id"] for item, _ in picked] == ["2612.00001"]
