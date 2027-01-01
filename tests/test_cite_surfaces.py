"""Every guide and record page tells its reader how to cite it (#1548).

Readers cite the number they took, at the moment they take it. A guide or
record page without the cite box sends them away with the number and no
citation, so the build fails when a template loses its /cite/ link.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from benchmark_radar.citation import (
    CITE_URL,
    apa_citation,
    bibtex_citation,
    cite_box,
)
from benchmark_radar.record_pages import page_html, write_record_pages
from benchmark_radar.site_bfe import write_bfe
from benchmark_radar.site_pages import write_benchmark_pages
from benchmark_radar.site_showcase import write_showcase
from benchmark_radar.site_standalone import PAGES_SOURCE_DIR, STANDALONE_PAGES

CITE_LINK = 'href="/publications/"'


def _site(tmp_path: Path) -> Path:
    site = tmp_path / "site"
    (site / "assets").mkdir(parents=True)
    for name in ("index.html", "assets/app.js", "assets/bfe.js"):
        (site / name).write_text(Path("site", name).read_text(encoding="utf-8"), encoding="utf-8")
    return site


def _record() -> dict:
    return {
        "observation_kind": "evidence",
        "source": "GitHub",
        "source_id": "o/r",
        "title": "o/r",
        "url": "https://github.com/o/r",
        "snapshot_date": "2026-12-10",
        "discovered_at": "2026-12-10T13:00:00+00:00",
    }


def _copy_text(page: str) -> dict:
    block = re.search(r'id="radar-citation">(.*?)</script>', page, re.S)
    assert block, "a page with a cite box must carry the text its buttons copy"
    return json.loads(block.group(1))


def test_cite_formats_url_is_the_cite_page():
    assert CITE_URL == "https://benchmark-radar.org/publications/"


@pytest.mark.parametrize(
    "page", [page for page in STANDALONE_PAGES if page.source.startswith("guides/")]
)
def test_every_guide_source_links_cite(page):
    source = (PAGES_SOURCE_DIR / page.source).read_text(encoding="utf-8")
    assert 'class="cite-box"' in source and CITE_LINK in source, page.source


def test_published_guide_carries_the_copy_text(tmp_path):
    from benchmark_radar.site_standalone import write_standalone_pages

    site = _site(tmp_path)
    write_standalone_pages(site)
    guide = (site / "guides" / "swe" / "index.html").read_text(encoding="utf-8")
    assert CITE_LINK in guide
    assert _copy_text(guide) == {"apa": apa_citation(), "bibtex": bibtex_citation()}


def test_record_page_has_a_cite_this_record_block(tmp_path):
    page = page_html("github/o/r", _record())
    assert "Cite this record:" in page and CITE_LINK in page
    assert "Snapshot: 2026-12-10" in page
    assert 'data-cite-copy="sentence"' in page
    # The BibTeX and APA ride in the shared chrome script, once for every page.
    write_record_pages([_record()], tmp_path)
    script = (tmp_path / "records" / "chrome.js").read_text(encoding="utf-8")
    assert "radar-citation" in script


def test_benchmark_page_has_a_cite_this_record_block(tmp_path):
    shard_dir = tmp_path / "shards"
    shard_dir.mkdir()
    shard = {
        "schema_version": 1,
        "record": {"slug": "demo", "name": "Demo", "key": "s:demo", "source": "s"},
        "siblings": [],
        "scores_by_source": {},
    }
    (shard_dir / "demo.json").write_text(json.dumps(shard), encoding="utf-8")
    output = tmp_path / "site" / "benchmarks"
    write_benchmark_pages(shard_dir, output)
    page = (output / "demo" / "index.html").read_text(encoding="utf-8")
    assert "Cite this record:" in page and CITE_LINK in page
    assert _copy_text(page)["bibtex"] == bibtex_citation()


def test_bfe_and_showcase_have_a_cite_box_under_the_title(tmp_path):
    site = _site(tmp_path)
    write_bfe(site, page_exists=lambda bid: True)
    bfe = (site / "bfe" / "index.html").read_text(encoding="utf-8")
    showcase = write_showcase(site).read_text(encoding="utf-8")
    for page in (bfe, showcase):
        assert 'class="cite-box"' in page and CITE_LINK in page
        assert _copy_text(page)["bibtex"] == bibtex_citation()
    assert bfe.index('class="cite-box"') < bfe.index('class="bfe-figure"')


def test_copy_buttons_stay_hidden_until_the_script_can_serve_them():
    box = cite_box("Lead.", "2026-12-10", heading="Cite this record:", sentence="S")
    assert box.count("data-cite-copy=") == box.count(" hidden>") == 3
    script = Path("site/assets/blog.js").read_text(encoding="utf-8")
    assert 'getElementById("radar-citation")' in script
