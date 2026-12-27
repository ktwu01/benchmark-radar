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
    # libraryRow() draws, right after the source label. Behaviour only: the
    # link's target, its text against the renderer's, and its place.
    from html.parser import HTMLParser

    from benchmark_radar.app_seeds import record_source_label

    class Row(HTMLParser):
        def __init__(self):
            super().__init__()
            self.paragraphs, self.links, self._href = [], [], None

        def handle_starttag(self, tag, attrs):
            if tag == "p":
                self.paragraphs.append("")
            if tag == "a":
                self._href = dict(attrs).get("href")

        def handle_data(self, data):
            if self.paragraphs:
                self.paragraphs[-1] += data
            if self._href is not None:
                self.links.append((self._href, data))
                self._href = None

    record = {
        "slug": "alpha",
        "key": "k:alpha",
        "name": "Alpha",
        "source": "model_reports",
        "has_paper": True,
    }

    def seed(audit_count: int) -> Row:
        row = Row()
        html = _library_seed(
            [{**record, "audit_count": audit_count}], {"groups": [], "categories": []}
        )
        row.feed("".join(html.values()))
        return row

    plain, two = seed(0), seed(2)
    [rendered] = _rows([{"key": "k:alpha", "slug": "alpha", "name": "Alpha", "audit_count": 2}])
    audit_links = [(href, text) for href, text in two.links if href.endswith("#audits")]
    assert not [href for href, _ in plain.links if href.endswith("#audits")]
    assert audit_links == [("/benchmarks/alpha/#audits", rendered["label"])]
    # The link is the only difference, and it follows the source label.
    [facts] = [p for p in two.paragraphs if rendered["label"] in p]
    pieces = facts.split(" · ")
    source_at = pieces.index(record_source_label(record))
    assert pieces[source_at + 1] == rendered["label"]
    assert " · ".join(pieces[: source_at + 1] + pieces[source_at + 2 :]) in plain.paragraphs
