"""Audited benchmarks carry a marker in search results (#1547).

Cited third-party findings were shown only on a benchmark's own page, so a
reader choosing between benchmarks never saw them. Result rows now carry the
count, and the Library row links to where the page lists the findings. The
tests check behaviour: the count is the record's, an unaudited row shows
nothing extra, and the link lands on the page's audits section.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from benchmark_radar.app_seeds import _library_seed, _score_browser_seed
from benchmark_radar.catalog import BENCHMARK_SEARCH_FIELDS, benchmark_search_payload
from benchmark_radar.site_pages import _audits_section

ROOT = Path(__file__).parent.parent
INDEX = ROOT / "site/data/benchmark-index.json"


def _audit(n: int) -> dict:
    return {
        "auditor": f"Auditor {n}",
        "audit_date": "2026-05-27",
        "audit_url": f"https://example.org/audit-{n}",
        "finding": f"Finding {n}.",
    }


def _rows(records: list[dict]) -> list[dict]:
    if shutil.which("node") is None:
        pytest.skip("node is not installed")
    done = subprocess.run(
        ["node", "tests/audit_marker_harness.mjs", json.dumps(records)],
        check=True,
        capture_output=True,
        text=True,
        cwd=ROOT,
        timeout=60,
    )
    return json.loads(done.stdout)


def test_the_index_counts_each_records_audits():
    if not INDEX.exists():
        pytest.skip("benchmark-index.json is generated; run normalize-catalog first")
    records = json.loads(INDEX.read_text(encoding="utf-8"))["benchmarks"]
    assert all(row["audit_count"] == len(row["audits"]) for row in records)
    assert any(row["audit_count"] for row in records)


def test_the_compact_search_file_carries_the_count():
    index = [
        {"key": "a", "slug": "a", "name": "A", "audits": [_audit(1), _audit(2)], "audit_count": 2},
        {"key": "b", "slug": "b", "name": "B", "audits": [], "audit_count": 0},
    ]
    payload = benchmark_search_payload(index)
    column = payload["fields"].index("audit_count")
    by_key = {
        values[payload["fields"].index("key")]: values[column] for values in payload["records"]
    }
    assert "audit_count" in BENCHMARK_SEARCH_FIELDS
    assert by_key == {"a": 2, "b": 0}


def test_audited_rows_show_their_count_and_unaudited_rows_show_nothing_extra():
    base = {"key": "k:a", "name": "Alpha", "source": "llm_stats", "score_count": 3}
    plain, one, two = _rows(
        [
            {**base, "slug": "plain", "audit_count": 0},
            {**base, "slug": "one", "audit_count": 1},
            {**base, "slug": "two", "audit_count": 2},
        ]
    )
    assert plain["label"] is None
    for row in (one, two):
        # The count is what the row adds, in every renderer: Home, Library and
        # Saturation.
        assert row["label"] in row["result"]
        assert row["label"] in row["library"]
        assert row["label"] in row["saturation"]
        assert row["result"].replace(row["label"], "").rstrip(" ·") == plain["result"].rstrip(" ·")
    assert all("audit" not in plain[view] for view in ("result", "library", "saturation"))
    assert one["label"] != two["label"]
    assert "2" in two["label"]
    # Nothing is added to a row without audits.
    assert "#audits" not in " ".join(plain["libraryLinks"])


def test_the_library_marker_links_to_the_pages_audits_section():
    [row] = _rows([{"key": "k:a", "slug": "alpha", "name": "Alpha", "audit_count": 1}])
    assert "/benchmarks/alpha/#audits" in row["libraryLinks"]
    section = _audits_section("Alpha", {"audits": [_audit(1)]})
    assert 'id="audits"' in section


def test_saturations_seed_marks_audited_benchmarks_like_its_renderer():
    # The seed readers see before scripts run carries the same marker (#1547).
    def seed_facts(audit_count: int) -> str:
        record = {
            "slug": "alpha",
            "key": "k:alpha",
            "name": "Alpha",
            "source": "model_reports",
            "audit_count": audit_count,
        }
        html = "".join(_score_browser_seed({}, [record], 100).values())
        return html.split('class="benchmark-result-facts">', 1)[1].split("</span>", 1)[0]

    plain, one, two = seed_facts(0), seed_facts(1), seed_facts(2)
    [row] = _rows([{"key": "k:alpha", "slug": "alpha", "name": "Alpha", "audit_count": 2}])
    assert "audit" not in plain
    assert one.startswith(plain) and two.startswith(plain)
    assert one != two
    assert two.endswith(row["label"])


def test_librarys_seed_links_audits_where_its_renderer_does():
    # Review on #1741: the server-rendered /library/ rows carry the same link
    # libraryRow() draws, after the source label, before the artifact links.
    def seed_facts(audit_count: int) -> str:
        record = {
            "slug": "alpha",
            "key": "k:alpha",
            "name": "Alpha",
            "source": "model_reports",
            "has_paper": True,
            "audit_count": audit_count,
        }
        html = "".join(_library_seed([record], {"groups": [], "categories": []}).values())
        return html.split('class="library-row-facts">', 1)[1].split("</p>", 1)[0]

    plain, two = seed_facts(0), seed_facts(2)
    [row] = _rows([{"key": "k:alpha", "slug": "alpha", "name": "Alpha", "audit_count": 2}])
    assert "audit" not in plain
    link = f'<a class="library-audits" href="/benchmarks/alpha/#audits">{row["label"]}</a>'
    assert link in two
    # Removing the link leaves exactly the unaudited row: nothing else moves.
    assert two.replace(f"{link} · ", "") == plain
    assert two.index(link) < two.index("Paper")
