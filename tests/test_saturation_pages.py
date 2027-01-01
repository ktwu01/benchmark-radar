"""Per-benchmark saturation pages (#635).

A benchmark gets /saturation/<slug>/ when one source holds a long enough
numeric series. The tests use fabricated shards in tmp_path and check what the
page claims (which value, which ceiling, which source), not its wording.
"""

import json
import re
from pathlib import Path

from benchmark_radar.feed import SITE_URL
from benchmark_radar.site_pages import (
    SATURATION_MIN_SCORES,
    saturation_sitemap_entries,
    write_benchmark_pages,
)


def _rows(source: str, values: list[float], precision: str = "document_publication") -> list[dict]:
    return [
        {
            "obs_id": f"{source}:{index}",
            "model_name": f"{source} model {index}",
            "organization": f"{source} lab",
            "value": value,
            "reported_date": f"2026-0{1 + index % 9}-1{index % 9}",
            "source_url": f"https://example.org/{source}/{index}",
            "date_precision": precision,
        }
        for index, value in enumerate(values)
    ]


def _series(
    source: str,
    rows: list[dict],
    *,
    declared_max: float | None = None,
    direction: str = "higher_is_better",
    contradicted: bool = False,
) -> dict:
    values = [row["value"] for row in rows]
    best = max(rows, key=lambda row: row["value"])
    worst = min(rows, key=lambda row: row["value"])
    return {
        "declared_max": declared_max,
        "direction": direction,
        "max_score_contradicted": contradicted,
        "first_score_record": {"reported_at": "2025-12-01"},
        "score_summary": {
            "display_multiplier": 1,
            "numeric_count": len(values),
            "model_count": len(values),
            "raw_max": best["value"],
            "raw_min": worst["value"],
            "source_reference": {
                "obs_id": best["obs_id"],
                "reported_date": best["reported_date"],
                "source_url": best["source_url"],
            },
            "minimum_source_reference": {
                "obs_id": worst["obs_id"],
                "reported_date": worst["reported_date"],
                "source_url": worst["source_url"],
            },
        },
    }


def _shard(slug: str, name: str, sources: dict[str, dict], siblings: list | None = None) -> dict:
    return {
        "schema_version": 1,
        "record": {
            "slug": slug,
            "name": name,
            "key": f"test:{slug}",
            "source": "test",
            "categories": [],
            "openness": {"status": "unknown"},
            "description": {},
            "provenance": {},
        },
        "siblings": siblings or [],
        "scores_by_source": sources,
    }


def _source(
    name: str, values: list[float], precision: str = "document_publication", **series_options
) -> dict:
    rows = _rows(name, values, precision)
    return {"rows": rows, "series": _series(name, rows, **series_options)}


def _build(tmp_path: Path, *shards: dict) -> tuple[Path, Path]:
    shard_dir = tmp_path / "shards"
    shard_dir.mkdir()
    for shard in shards:
        path = shard_dir / f"{shard['record']['slug']}.json"
        path.write_text(json.dumps(shard), encoding="utf-8")
    site = tmp_path / "site"
    write_benchmark_pages(shard_dir, site / "benchmarks")
    return shard_dir, site


def _text(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


ENOUGH = [float(value) for value in range(10, 10 + SATURATION_MIN_SCORES)]


def test_only_a_source_with_enough_scores_gets_a_page(tmp_path):
    long_series = _shard("long-bench", "Long", {"a_source": _source("a_source", ENOUGH)})
    short_series = _shard(
        "short-bench",
        "Short",
        # Enough scores in total, but no single source has enough.
        {
            "a_source": _source("a_source", ENOUGH[:-1]),
            "b_source": _source("b_source", ENOUGH[:-1]),
        },
    )
    shard_dir, site = _build(tmp_path, long_series, short_series)

    assert (site / "saturation" / "long-bench" / "index.html").is_file()
    assert not (site / "saturation" / "short-bench").exists()
    assert saturation_sitemap_entries(shard_dir) == [("/saturation/long-bench/", None)]


def test_each_source_is_summarised_on_its_own(tmp_path):
    shard = _shard(
        "two-source-bench",
        "Two Source",
        {
            "a_source": _source("a_source", [1, 2, 3, 4, 91]),
            "b_source": _source("b_source", [5, 6, 7, 8, 42]),
        },
    )
    _, site = _build(tmp_path, shard)
    html = (site / "saturation" / "two-source-bench" / "index.html").read_text()

    blocks = html.split("<h2>")[1:]
    assert len(blocks) == 2
    assert "91" in _text(blocks[0]) and "42" not in _text(blocks[0])
    assert "42" in _text(blocks[1]) and "91" not in _text(blocks[1])


def test_lower_is_better_series_reports_its_lowest_value(tmp_path):
    shard = _shard(
        "error-bench",
        "Error",
        {"a_source": _source("a_source", [7, 3, 9, 12, 15], direction="lower_is_better")},
    )
    _, site = _build(tmp_path, shard)
    html = (site / "saturation" / "error-bench" / "index.html").read_text()

    facts = re.findall(r"<dd>(.*?)</dd>", html)
    assert any(fact.startswith("3 (a_source model 1") for fact in facts)
    assert not any("a_source model 4" in fact for fact in facts)
    rows = re.findall(r"<tr><td>(.*?)</td>", html)
    assert rows[0] == "a_source model 1"


def test_ceiling_and_headroom_appear_only_when_stated_and_uncontradicted(tmp_path):
    stated = _shard(
        "stated-bench", "Stated", {"a_source": _source("a_source", ENOUGH, declared_max=100)}
    )
    unstated = _shard("unstated-bench", "Unstated", {"a_source": _source("a_source", ENOUGH)})
    contradicted = _shard(
        "contradicted-bench",
        "Contradicted",
        {"a_source": _source("a_source", ENOUGH, declared_max=10, contradicted=True)},
    )
    _, site = _build(tmp_path, stated, unstated, contradicted)

    def facts(slug: str) -> dict[str, str]:
        html = (site / "saturation" / slug / "index.html").read_text()
        return dict(re.findall(r"<dt>(.*?)</dt><dd>(.*?)</dd>", html))

    best = max(ENOUGH)
    stated_facts = facts("stated-bench")
    assert set(stated_facts.values()) >= {f"{100:g}", f"{100 - best:g}"}
    assert len(facts("unstated-bench")) == len(stated_facts) - 2
    assert len(facts("contradicted-bench")) == len(stated_facts) - 2


def test_an_equivalent_group_gets_one_page_at_its_primary(tmp_path):
    # The primary holds no long series; its sibling does.
    primary = _shard(
        "group-bench",
        "Group",
        {"a_source": _source("a_source", ENOUGH[:2])},
        siblings=[{"slug": "group-bench-2", "relation": "equivalent"}],
    )
    primary["record"]["artifacts"] = {"paper": "https://arxiv.org/abs/2401.00001"}
    member = _shard(
        "group-bench-2",
        "Group",
        {"b_source": _source("b_source", ENOUGH)},
        siblings=[{"slug": "group-bench", "relation": "equivalent"}],
    )
    shard_dir, site = _build(tmp_path, primary, member)

    pages = sorted(path.name for path in (site / "saturation").iterdir() if path.is_dir())
    assert len(pages) == 1
    (only,) = pages
    assert saturation_sitemap_entries(shard_dir) == [(f"/saturation/{only}/", None)]
    html = (site / "saturation" / only / "index.html").read_text()
    assert f'<link rel="canonical" href="{SITE_URL}/saturation/{only}/">' in html
    # Once the group qualifies, the primary's short series is shown too.
    assert html.count("<h2>") == 2
    assert "a_source model 0" in html and "b_source model 0" in html
    for slug in ("group-bench", "group-bench-2"):
        page = (site / "benchmarks" / slug / "index.html").read_text()
        assert f'href="/saturation/{only}/"' in page


def test_unscored_primary_links_to_the_page_and_history_opens_a_scored_member(tmp_path):
    primary = _shard(
        "bare-bench",
        "Bare",
        {},
        siblings=[{"slug": "bare-bench-2", "relation": "equivalent"}],
    )
    primary["record"]["artifacts"] = {"paper": "https://arxiv.org/abs/2401.00002"}
    member = _shard(
        "bare-bench-2",
        "Bare",
        {"b_source": _source("b_source", ENOUGH)},
        siblings=[{"slug": "bare-bench", "relation": "equivalent"}],
    )
    _, site = _build(tmp_path, primary, member)

    (only,) = [path.name for path in (site / "saturation").iterdir() if path.is_dir()]
    for slug in ("bare-bench", "bare-bench-2"):
        page = (site / "benchmarks" / slug / "index.html").read_text()
        assert f'href="/saturation/{only}/"' in page
    html = (site / "saturation" / only / "index.html").read_text()
    assert set(re.findall(r"lfrontier=([a-z0-9-]+)", html)) == {"bare-bench-2"}


def test_model_announcement_dates_are_not_presented_as_score_dates(tmp_path):
    shard = _shard(
        "dated-bench",
        "Dated",
        {
            "a_source": _source("a_source", ENOUGH, precision="document_publication"),
            "b_source": _source("b_source", ENOUGH, precision="model_announcement"),
        },
    )
    _, site = _build(tmp_path, shard)
    html = (site / "saturation" / "dated-bench" / "index.html").read_text()
    published, announced = html.split("<h2>")[1:]

    def date_labels(block: str) -> set[str]:
        return {
            label
            for label, value in re.findall(r"<dt>(.*?)</dt><dd>(.*?)</dd>", block)
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value)
        }

    # Both sources show their date range, but a model's announcement date never
    # sits under the label a reported score's date uses.
    assert date_labels(published) and date_labels(announced)
    assert not date_labels(published) & date_labels(announced)


def test_pages_link_both_ways_and_stale_pages_are_removed(tmp_path):
    shard = _shard("linked-bench", "Linked", {"a_source": _source("a_source", ENOUGH)})
    stale = tmp_path / "site" / "saturation" / "gone-bench"
    stale.mkdir(parents=True)
    (stale / "index.html").write_text("old", encoding="utf-8")
    dashboard = tmp_path / "site" / "saturation" / "index.html"
    dashboard.write_text("dashboard", encoding="utf-8")
    _, site = _build(tmp_path, shard)

    saturation = (site / "saturation" / "linked-bench" / "index.html").read_text()
    benchmark = (site / "benchmarks" / "linked-bench" / "index.html").read_text()
    assert f'href="{SITE_URL}/benchmarks/linked-bench/"' in saturation
    assert 'href="/saturation/linked-bench/"' in benchmark
    assert not stale.exists()
    assert dashboard.read_text() == "dashboard"


def test_benchmark_without_a_long_series_links_to_no_saturation_page(tmp_path):
    shard = _shard("quiet-bench", "Quiet", {"a_source": _source("a_source", ENOUGH[:1])})
    _, site = _build(tmp_path, shard)
    benchmark = (site / "benchmarks" / "quiet-bench" / "index.html").read_text()
    assert 'href="/saturation/quiet-bench/"' not in benchmark


def test_values_are_shown_as_reported_not_rescaled(tmp_path):
    """A source on a 0-1 scale that the site would display x100 still shows
    its own numbers: 0.08 stays 0.08, in the facts, the table and the snippet."""
    source = _source("a_source", [0.08, 0.2, 0.3, 0.35, 0.4], direction="lower_is_better")
    source["series"]["score_summary"]["display_multiplier"] = 100
    source["series"]["declared_max"] = 1.0
    shard = _shard("scaled-bench", "Scaled", {"a_source": source})
    _, site = _build(tmp_path, shard)
    html = (site / "saturation" / "scaled-bench" / "index.html").read_text()

    facts = dict(re.findall(r"<dt>(.*?)</dt><dd>(.*?)</dd>", html))
    # The extreme value and the stated ceiling, and each table row's score.
    shown = [value.split()[0] for key, value in facts.items() if "value" in key or "ceiling" in key]
    shown += re.findall(r"<tr><td>[^<]*</td><td>[^<]*</td><td>([^<]*)</td>", html)
    assert len(shown) > 2 and all(float(value) <= 1 for value in shown)
    description = re.search(r'name="description" content="([^"]*)"', html).group(1)
    assert "0.08" in description


def test_study_index_is_found_on_an_unscored_member_of_the_group(tmp_path):
    primary = _shard(
        "indexed-bench",
        "Indexed",
        {"a_source": _source("a_source", ENOUGH)},
        siblings=[{"slug": "indexed-bench-2", "relation": "equivalent"}],
    )
    primary["record"]["artifacts"] = {"paper": "https://arxiv.org/abs/2401.00003"}
    study = _shard(
        "indexed-bench-2",
        "Indexed",
        {},
        siblings=[{"slug": "indexed-bench", "relation": "equivalent"}],
    )
    study["record"]["source_metadata"] = {"benchmark_saturation": {"saturation_index": "0.9123"}}
    _, site = _build(tmp_path, primary, study)

    (only,) = [path.name for path in (site / "saturation").iterdir() if path.is_dir()]
    assert "0.9123" in (site / "saturation" / only / "index.html").read_text()
