"""Static per-benchmark pages (issue #424) and their sitemap entries.

The pages are generated from the shards, never committed, and tested hermetically
against fabricated shards in tmp_path fixtures. They must be byte-deterministic,
escape every value they render, never emit placeholder text for missing fields,
and fail loudly rather than silently writing an empty directory.
"""

import json
import re
from html.parser import HTMLParser
from pathlib import Path

import pytest

from benchmark_radar.cards import benchmark_card_url
from benchmark_radar.feed import SITE_URL
from benchmark_radar.site_pages import (
    benchmark_page_urls,
    benchmark_sitemap_entries,
    write_benchmark_pages,
)
from benchmark_radar.site_seo import sitemap_tree
from benchmark_radar.site_shell import SOURCE_LABELS


def _shard(
    slug: str,
    name: str,
    *,
    source: str = "test_source",
    description: str | None = None,
    categories: list[str] | None = None,
    publisher: str | None = None,
    released: str | None = None,
    modality: str | None = None,
    scores: list[dict] | None = None,
    provenance: dict | None = None,
    source_metadata: dict | None = None,
) -> dict:
    record = {
        "slug": slug,
        "name": name,
        "key": f"{source}:{slug}",
        "source": source,
        "categories": categories or [],
        "modality": modality,
        "publisher": publisher,
        "released": released,
        "openness": {"status": "unknown", "code_license": None, "data_license": None},
        "description": {"en": description} if description else {},
        "provenance": provenance or {},
    }
    if source_metadata is not None:
        record["source_metadata"] = source_metadata
    scores_by_source = {source: {"rows": scores or [], "series": {}}} if scores else {}
    return {
        "schema_version": 1,
        "record": record,
        "siblings": [],
        "scores_by_source": scores_by_source,
    }


def _write_shards(tmp_path: Path, *shards: dict) -> Path:
    shard_dir = tmp_path / "shards"
    shard_dir.mkdir()
    for shard in shards:
        (shard_dir / f"{shard['record']['slug']}.json").write_text(
            json.dumps(shard, ensure_ascii=False), encoding="utf-8"
        )
    return shard_dir


def _generated_pages(tmp_path: Path, *shards: dict) -> Path:
    shard_dir = _write_shards(tmp_path, *shards)
    output = tmp_path / "site" / "benchmarks"
    write_benchmark_pages(shard_dir, output)
    return output


def _page_text(output: Path, slug: str) -> str:
    return (output / slug / "index.html").read_text(encoding="utf-8")


def _jsonld_blocks(html: str) -> list[dict]:
    return [
        json.loads(chunk.split(">", 1)[1].split("</script>", 1)[0])
        for chunk in html.split('type="application/ld+json"')[1:]
    ]


def test_writes_one_page_per_shard_plus_directory(tmp_path):
    output = _generated_pages(
        tmp_path,
        _shard("alpha-bench", "Alpha Bench"),
        _shard("beta-bench", "Beta Bench"),
    )
    assert (output / "alpha-bench" / "index.html").exists()
    assert (output / "beta-bench" / "index.html").exists()
    assert (output / "index.html").exists()


def test_generated_pages_give_every_image_an_alt_attribute(tmp_path):
    """Issue #946: validate alt attributes by parsing generated output.

    The homepage test used to ban "<img" in the generator source, which
    would also fail a generated page that legitimately adds an accessible
    <img alt="...">. Check the rendered pages instead: every image in
    every generated page must carry an alt attribute. No generated page
    emits an image today, so this guards the next one the generator adds.
    """

    class Images(HTMLParser):
        def __init__(self):
            super().__init__()
            self.images = []

        def handle_starttag(self, tag, attrs):
            if tag == "img":
                self.images.append(dict(attrs))

    output = _generated_pages(
        tmp_path,
        _shard("alpha-bench", "Alpha Bench"),
        _shard("beta-bench", "Beta Bench"),
    )
    pages = sorted(output.rglob("*.html"))
    assert pages, "the generator wrote no pages to check"
    for page in pages:
        parser = Images()
        parser.feed(page.read_text(encoding="utf-8"))
        for image in parser.images:
            assert "alt" in image, f"{page}: image without alt: {image.get('src')}"


def test_benchmark_pages_share_the_dashboard_shell_without_duplicate_navigation(tmp_path):
    from benchmark_radar.blog_shell import extract_site_chrome

    dashboard = Path("site/index.html").read_text(encoding="utf-8")
    chrome = extract_site_chrome(dashboard, active_path="/saturation/")
    output = _generated_pages(tmp_path, _shard("alpha-bench", "Alpha Bench"))
    page = _page_text(output, "alpha-bench")
    directory = (output / "index.html").read_text(encoding="utf-8")
    for text in (page, directory):
        assert chrome.header in text
        assert chrome.footer in text
        assert text.count("<footer>") == 1
        assert '<nav class="site">' not in text
        assert 'id="main-content"' in text
        assert 'src="/assets/blog.js"' in text
        assert text.count('src="/assets/clarity.js"') == 1
    assert page.count('class="record-history-link"') == 1
    assert f'href="{SITE_URL}/saturation/?lfrontier=alpha-bench"' in page


def test_pages_build_when_invoked_outside_repository(tmp_path, monkeypatch):
    # Callers selecting a custom shard/output directory cannot rely on the shell's cwd.
    shard_dir = _write_shards(tmp_path, _shard("alpha-bench", "Alpha Bench"))
    output = tmp_path / "pages"
    monkeypatch.chdir(tmp_path)
    write_benchmark_pages(shard_dir, output)
    assert "Alpha Bench" in _page_text(output, "alpha-bench")


def test_output_is_byte_deterministic(tmp_path):
    shard_dir = _write_shards(tmp_path, _shard("alpha-bench", "Alpha Bench"))
    first = tmp_path / "first"
    second = tmp_path / "second"
    write_benchmark_pages(shard_dir, first)
    write_benchmark_pages(shard_dir, second)
    for path in sorted(p.relative_to(first) for p in first.rglob("index.html")):
        assert (second / path).read_bytes() == (first / path).read_bytes()


def test_unscored_page_does_not_advertise_results_from_an_empty_bucket(tmp_path):
    shard = _shard("alpha-bench", "Alpha Bench")
    shard["scores_by_source"] = {"test_source": {"rows": [], "series": {}}}

    output = _generated_pages(tmp_path, shard)
    page = _page_text(output, "alpha-bench")

    assert "Results" not in page.split("</title>", 1)[0]
    assert "No reported scores are on record" in page


def test_page_shows_importer_original_evidence_and_review_status(tmp_path):
    output = _generated_pages(
        tmp_path,
        _shard(
            "alpha-bench",
            "Alpha Bench",
            source="claire_radar",
            provenance={
                "source_url": "https://example.org/original-record",
                "review_state": "source-reviewed",
            },
        ),
    )
    page = _page_text(output, "alpha-bench")

    assert f"<dt>Importer</dt><dd>{SOURCE_LABELS['claire_radar']}</dd>" in page
    assert "Original evidence" in page
    assert 'href="https://example.org/original-record"' in page
    assert "Review status" in page
    assert "source-reviewed" in page


@pytest.mark.parametrize("source_url", ["javascript:alert(1)", "data:text/html,x", "http://["])
def test_page_omits_unsafe_original_evidence_links(tmp_path, source_url):
    output = _generated_pages(
        tmp_path,
        _shard(
            "alpha-bench",
            "Alpha Bench",
            source="claire_radar",
            provenance={"source_url": source_url},
        ),
    )
    page = _page_text(output, "alpha-bench")

    assert "Original evidence" not in page
    assert source_url not in page


def test_page_has_unique_title_and_canonical(tmp_path):
    output = _generated_pages(
        tmp_path,
        _shard("alpha-bench", "Alpha Bench"),
        _shard("beta-bench", "Beta Bench"),
    )
    alpha = _page_text(output, "alpha-bench")
    beta = _page_text(output, "beta-bench")
    assert "<title>Alpha Bench: What It Tests | Benchmark Radar</title>" in alpha
    assert "<title>Beta Bench: What It Tests | Benchmark Radar</title>" in beta
    assert alpha.split("<title>")[1] != beta.split("<title>")[1]
    assert (
        '<link rel="canonical" href="https://benchmark-radar.org/benchmarks/alpha-bench/">' in alpha
    )


def test_benchmark_and_directory_pages_declare_the_same_share_card_as_the_homepage(tmp_path):
    # Issue #891: a deep link shared on X should get the same large card as the
    # homepage, so every head carries the image, its size and twitter:image.
    # A benchmark page carries its own card (issue #671) in the same block.
    output = _generated_pages(tmp_path, _shard("alpha-bench", "Alpha Bench"))
    homepage = Path("site/index.html").read_text(encoding="utf-8")

    def expected(card):
        return [
            f'<meta property="og:image" content="{card}">',
            '<meta property="og:image:width" content="1200">',
            '<meta property="og:image:height" content="630">',
            '<meta name="twitter:card" content="summary_large_image">',
            f'<meta name="twitter:image" content="{card}">',
        ]

    site_card = f"{SITE_URL}/assets/og-card.png"
    for tag in expected(site_card):
        assert tag in homepage
        assert tag in (output / "index.html").read_text("utf-8")
    for tag in expected(benchmark_card_url("alpha-bench")):
        assert tag in _page_text(output, "alpha-bench")


def test_interactive_view_link_lands_on_saturation_with_the_slug(tmp_path):
    output = _generated_pages(tmp_path, _shard("alpha-bench", "Alpha Bench"))
    page = _page_text(output, "alpha-bench")
    # The permalink needs the leaderboard page, not a bare lfrontier query on
    # the root, which opens the default Today view and cannot resolve the slug.
    assert 'href="https://benchmark-radar.org/saturation/?lfrontier=alpha-bench"' in page
    assert "?lfrontier=alpha-bench" not in page.replace("/saturation/?lfrontier=alpha-bench", "")


def test_page_previews_and_shares_its_own_benchmark_card(tmp_path):
    output = _generated_pages(tmp_path, _shard("gpqa", "GPQA <Diamond>"))
    html = _page_text(output, "gpqa")
    # On the page's own host: X showed no preview for a card on another host (#891).
    card = "https://benchmark-radar.org/cards/gpqa.png"
    assert f'<meta property="og:image" content="{card}">' in html
    # Hidden until share-card.js wakes it, so no reader meets a dead control.
    button = re.search(r"<button[^>]*data-share-benchmark=[^>]*>", html).group(0)
    assert 'data-share-benchmark="gpqa"' in button
    assert 'data-name="GPQA &lt;Diamond&gt;"' in button
    assert " hidden" in button
    assert '<script src="/assets/share-card.js" type="module"></script>' in html


def test_card_urls_agree_between_the_build_and_the_browser():
    script = Path("site/assets/share-card.js").read_text(encoding="utf-8")
    base = re.search(r'CARDS_URL =\s*"([^"]+)"', script).group(1)
    # The browser asks its own origin for the card the page names.
    assert benchmark_card_url("gpqa") == f"{SITE_URL}{base}/gpqa.png"


def test_description_is_present_and_derived_from_the_shard(tmp_path):
    output = _generated_pages(
        tmp_path,
        _shard(
            "alpha-bench",
            "Alpha Bench",
            description="A tough reasoning test with a long tail.",
        ),
        _shard("beta-bench", "Beta Bench"),
    )
    alpha = _page_text(output, "alpha-bench")
    beta = _page_text(output, "beta-bench")
    assert "A tough reasoning test with a long tail." in alpha
    assert '<meta name="description" content="' in alpha
    assert beta.count('<meta name="description" content="') == 1
    assert len(beta.split('content="', 1)[1].split('"', 1)[0]) <= 160


def test_visible_overview_is_complete_and_has_no_observation_count(tmp_path):
    description = (
        "A benchmark of scientific reasoning across biology, chemistry and physics. "
        "Each question requires specialist knowledge and has been checked by independent experts. "
        "The final sentence explains the evaluation task in full."
    )
    output = _generated_pages(
        tmp_path,
        _shard("alpha-bench", "Alpha Bench", description=description, scores=[{"value": 0}]),
        _shard("beta-bench", "Beta Bench", scores=[{"value": 0}]),
    )
    page = _page_text(output, "alpha-bench")
    assert f'<p class="lede">{description}</p>' in page
    assert "<h2>About Alpha Bench</h2>" not in page
    assert len(page.split('name="description" content="')[1].split('"')[0]) <= 160
    overview = page.split('<p class="lede">')[1].split("</section>")[0]
    assert "Reported scores" not in overview
    fallback = _page_text(output, "beta-bench").split('<p class="lede">')[1].split("</p>")[0]
    assert fallback == "Beta Bench is an AI benchmark in the Benchmark Radar catalog."


def test_score_evidence_is_complete_inside_closed_source_disclosures(tmp_path):
    shard = _shard("alpha-bench", "Alpha Bench", scores=[{"model_name": "Zero", "value": 0}])
    shard["scores_by_source"]["llm_stats"] = {
        "rows": [{"model_name": "Other model", "value": 42}],
        "series": {},
    }
    page = _page_text(_generated_pages(tmp_path, shard), "alpha-bench")
    disclosures = re.findall(r'<details class="record-scores">(.*?)</details>', page, re.S)
    assert len(disclosures) == 2
    for disclosure in disclosures:
        summary = disclosure.split("</summary>")[0]
        assert "Reported benchmark scores · " in summary
        assert "Reported scores: 1" not in summary
        assert "Reported scores: 1" in disclosure
        assert "<table>" in disclosure
        assert disclosure.count("<tbody><tr>") == 1
    assert any("Zero</td>" in part and "<td>0</td>" in part for part in disclosures)
    assert any("Other model</td>" in part for part in disclosures)
    assert 'record-scores" open' not in page


def test_jsonld_blocks_are_single_objects_with_expected_types(tmp_path):
    output = _generated_pages(tmp_path, _shard("alpha-bench", "Alpha Bench"))
    blocks = _jsonld_blocks(_page_text(output, "alpha-bench"))
    types = [block["@type"] for block in blocks]
    assert types == ["WebPage", "BreadcrumbList"]
    webpage = blocks[0]
    assert webpage["@id"] == "https://benchmark-radar.org/benchmarks/alpha-bench/"
    assert webpage["about"]["name"] == "Alpha Bench"
    crumbs = [item["name"] for item in blocks[1]["itemListElement"]]
    assert crumbs == ["Benchmark Radar", "Benchmark directory", "Alpha Bench"]


def test_benchmark_is_described_as_a_dataset_from_its_own_fields(tmp_path):
    """Answer engines cite the paper and the publisher, so both reach the markup."""
    shard = _shard(
        "alpha-bench",
        "Alpha Bench",
        description="A tough reasoning test.",
        categories=["math", "Official"],
        released="2025-03-04",
    )
    shard["record"]["publisher"] = {"name": "Alpha Lab", "role": "hub_publisher"}
    shard["record"]["artifacts"] = [
        {"kind": "repo", "url": "https://github.com/alpha/bench"},
        {"kind": "paper", "url": "https://arxiv.org/abs/2501.00001"},
    ]
    output = _generated_pages(tmp_path, shard, _shard("beta-bench", "Beta Bench"))
    alpha_text = _page_text(output, "alpha-bench")
    webpage = _jsonld_blocks(alpha_text)[0]
    entity = webpage["about"]
    assert entity["@type"] == "Dataset"
    assert entity["@id"] == "https://benchmark-radar.org/benchmarks/alpha-bench/#benchmark"
    assert webpage["mainEntity"] == {"@type": "Dataset", "@id": entity["@id"]}
    assert entity["citation"] == ["https://arxiv.org/abs/2501.00001"]
    assert entity["sameAs"] == ["https://github.com/alpha/bench"]
    assert entity["publisher"] == {"@type": "Organization", "name": "Alpha Lab"}
    assert entity["datePublished"] == "2025-03-04"
    assert entity["keywords"] == ["math"]
    # Score dates are evidence dates, not when the page changed, so no
    # modification time is claimed.
    assert "dateModified" not in webpage
    assert (
        '<link rel="alternate" type="application/json" '
        'href="https://benchmark-radar.org/data/benchmarks/alpha-bench.json">'
    ) in alpha_text

    beta = _jsonld_blocks(_page_text(output, "beta-bench"))[0]
    for missing in ("citation", "sameAs", "publisher", "datePublished", "keywords"):
        assert missing not in beta["about"]


def test_object_publisher_reaches_the_visible_facts(tmp_path):
    """The Publisher fact reads publisher["name"]; an object is not a missing value (#982)."""
    shard = _shard("alpha-bench", "Alpha Bench", categories=["math"])
    shard["record"]["publisher"] = {
        "name": "mbzuai",
        "role": "hub_publisher",
        "locator": "detail.basicInfo.publishOrg",
    }
    string_shard = _shard("beta-bench", "Beta Bench", publisher="Beta Lab")
    output = _generated_pages(tmp_path, shard, string_shard)
    alpha = _page_text(output, "alpha-bench")
    # A hub card's publisher is often not the benchmark's creator (#982), so
    # the page labels the role the way the dynamic site does.
    assert "<dt>Publisher</dt><dd>mbzuai (published the hub card)</dd>" in alpha
    assert "published by mbzuai" not in alpha
    assert "<dt>Publisher</dt><dd>Beta Lab</dd>" in _page_text(output, "beta-bench")


def test_stated_saturation_index_reaches_the_visible_facts(tmp_path):
    """The study's stated index and label render as its own fact (#1085).

    The value is the study's, as stated in source_metadata: shown, never
    recomputed, and labelled with the study. A record the study did not
    annotate shows no such row rather than a zero.
    """
    stated = {
        "benchmark_saturation": {
            "saturation_index": "0.916397111",
            "saturation_index_interpreted": "Very high",
            "test_samples": "500",
        }
    }
    shard = _shard(
        "math-500",
        "MATH-500",
        source="benchmark_saturation",
        source_metadata=stated,
    )
    plain = _shard("alpha-bench", "Alpha Bench")
    output = _generated_pages(tmp_path, shard, plain)
    assert (
        "<dt>Saturation index (study)</dt>"
        "<dd>0.916397111 (Very high) — Benchmark Saturation study (arXiv:2602.16763)</dd>"
        in _page_text(output, "math-500")
    )
    assert "Saturation index (study)" not in _page_text(output, "alpha-bench")


def _facts_block(page: str) -> str:
    return page.split("<dl>")[1].split("</dl>")[0]


def _questions_block(page: str) -> str:
    """The questions section, found by its class so its wording stays free to change."""
    return page.split('<section class="record-questions">')[1].split("</section>")[0]


def _answers(page: str) -> list[str]:
    """One string per answered question, in page order."""
    return _questions_block(page).split("<h3>")[1:]


def test_recorded_authors_reach_the_visible_facts_and_imported_licences_do_not(tmp_path):
    """Authors the shard already held reach the page (#1108). An imported
    licence can be another repository's or dataset's, so none is stated."""
    shard = _shard("alpha-bench", "Alpha Bench")
    shard["record"].update(
        authors=["Ada Lovelace", "Alan Turing"],
        openness={
            "status": "open",
            "code_license": "MIT",
            "data_license": "CC-BY-4.0",
            "evidence": ["https://example.org/reviewed-readme"],
        },
    )
    output = _generated_pages(tmp_path, shard)
    page = _page_text(output, "alpha-bench")
    for value in ("Ada Lovelace", "Alan Turing"):
        assert value in _facts_block(page)
    for value in ("MIT", "CC-BY-4.0"):
        assert value not in page


def test_a_long_author_list_says_how_many_more_the_paper_lists(tmp_path):
    shard = _shard("alpha-bench", "Alpha Bench")
    shard["record"]["authors"] = [f"Author {index:03d}" for index in range(1, 41)]
    output = _generated_pages(tmp_path, shard)
    facts = _facts_block(_page_text(output, "alpha-bench"))
    assert "Author 016" in facts
    assert "Author 017" not in facts
    assert re.search(r"\b24\b", facts)


def test_questions_are_answered_from_the_record_with_its_evidence(tmp_path):
    shard = _shard(
        "alpha-bench",
        "Alpha Bench",
        released="2026-03-04",
        scores=[
            {"model_name": "Model A", "value": 1, "reported_date": "2026-04-01"},
            {"model_name": "Model A", "value": 2, "reported_date": "2026-05-02"},
            {"model_name": "Model B", "value": 3, "reported_date": "2026-06-03"},
        ],
    )
    shard["record"].update(
        authors=["Ada Lovelace", "Alan Turing", "Grace Hopper", "Edsger Dijkstra"],
        authors_reference={
            "basis": "arxiv_metadata",
            "source_url": "https://arxiv.org/abs/2603.00001",
        },
        institutions=["Example University"],
        institutions_reference={
            "basis": "openalex_linked_institutions",
            "source_url": "https://api.openalex.org/works/doi:10.48550/arxiv.2603.00001",
        },
        artifacts=[{"kind": "repo", "url": "https://github.com/example/alpha-bench/"}],
        evidence_summary={"document_count": 1, "model_count": 7, "model_count_basis": "id"},
    )
    output = _generated_pages(tmp_path, shard)
    makers, scores = _answers(_page_text(output, "alpha-bench"))
    # Who made it: a count, the first three names, how many more, and both sources.
    assert re.search(r"\b4\b", makers)
    assert "Grace Hopper" in makers
    assert "Edsger Dijkstra" not in makers
    assert "Example University" in makers
    assert 'href="https://arxiv.org/abs/2603.00001"' in makers
    assert 'href="https://api.openalex.org/works/doi:10.48550/arxiv.2603.00001"' in makers
    # Scores are counted, never ranked or dated: a row's date is often the
    # model's announcement, not the score's.
    assert re.search(r"\b3\b", scores)
    assert "2026-0" not in scores
    # The model count is the catalog's, not a count of the names in the rows.
    assert re.search(r"\b7\b", scores)
    assert not re.search(r"\b2 models?\b", scores)
    # Where the code is stays with the links section, which lists it once.
    assert "github.com/example/alpha-bench" not in _questions_block(
        _page_text(output, "alpha-bench")
    )


def test_an_unknown_model_count_is_not_replaced_by_a_count_of_names(tmp_path):
    """The catalog counts models by source id and records unknown as unknown (principle.md)."""
    shard = _shard(
        "alpha-bench",
        "Alpha Bench",
        scores=[{"model_name": "Model A", "value": 1}, {"model_name": "Model B", "value": 2}],
    )
    shard["record"]["evidence_summary"] = {"model_count": None, "model_count_basis": None}
    output = _generated_pages(tmp_path, shard)
    (scores,) = _answers(_page_text(output, "alpha-bench"))
    assert re.search(r"\b2\b", scores)
    # No number of models is given, whatever the sentence around it says.
    assert not re.search(r"\d\s+models?\b", scores)


def test_a_record_with_nothing_to_answer_has_no_questions_section(tmp_path):
    output = _generated_pages(tmp_path, _shard("alpha-bench", "Alpha Bench"))
    assert "record-questions" not in _page_text(output, "alpha-bench")


def test_a_hub_card_publisher_does_not_answer_who_made_the_benchmark(tmp_path):
    """A hub card's publisher is often not the creator (#982)."""
    hub = _shard("alpha-bench", "Alpha Bench")
    hub["record"]["publisher"] = {"name": "Hub Lab", "role": "hub_publisher"}
    hub["record"]["authors"] = ["Ada Lovelace"]
    maintainer = _shard("beta-bench", "Beta Bench")
    maintainer["record"]["publisher"] = {"name": "Beta Lab", "role": "maintainer"}
    output = _generated_pages(tmp_path, hub, maintainer)
    assert "Hub Lab" not in _questions_block(_page_text(output, "alpha-bench"))
    assert "Beta Lab" in _questions_block(_page_text(output, "beta-bench"))


def test_a_reviewed_publisher_links_every_source_its_review_cited(tmp_path):
    based = _shard("beta-bench", "Alpha Bench")
    based["record"].update(
        publisher={"name": "Beta Lab", "role": "maintainer"},
        identity_override={
            "evidence": [
                {"anchor_type": "repo_readme", "url": "https://example.org/repo"},
                {"anchor_type": "paper", "url": "https://example.org/paper"},
                {"anchor_type": "paper", "url": "javascript:alert(1)"},
            ]
        },
    )
    output = _generated_pages(tmp_path, based)
    (makers,) = _answers(_page_text(output, "beta-bench"))
    assert "Beta Lab" in makers
    assert 'href="https://example.org/repo"' in makers
    assert 'href="https://example.org/paper"' in makers
    assert "javascript:" not in makers


def test_the_release_date_is_not_asked(tmp_path):
    """Many catalog dates are a repository's or an upload's creation, an
    update's paper, or a registry entry with no source, so the page states the
    date in its facts, as before, and does not answer for it (#1638)."""
    shard = _shard("alpha-bench", "Alpha Bench", released="2026-03-04")
    shard["record"]["released_reference"] = {
        "basis": "benchmark_release",
        "source_url": "https://example.org/date-evidence",
    }
    output = _generated_pages(tmp_path, shard)
    page = _page_text(output, "alpha-bench")
    assert "2026-03-04" in _facts_block(page)
    assert "record-questions" not in page


def test_question_answers_escape_record_values(tmp_path):
    shard = _shard("alpha-bench", "Alpha <b>Bench</b>")
    shard["record"]["authors"] = ["<script>alert(1)</script>", '"><img src=x onerror=alert(2)>']
    output = _generated_pages(tmp_path, shard)
    page = _page_text(output, "alpha-bench")
    assert "<script>alert(1)</script>" not in page
    assert "<img src=x onerror" not in page
    questions = _questions_block(page)
    assert "<b>Bench</b>" not in questions
    assert "Alpha &lt;b&gt;Bench&lt;/b&gt;" in questions


def test_node_references_carry_their_own_type_so_they_resolve_off_the_homepage(tmp_path):
    """A bare `@id` resolves nowhere but the homepage, which Search Console rejects."""
    output = _generated_pages(tmp_path, _shard("alpha-bench", "Alpha Bench"))
    directory = (output / "index.html").read_text(encoding="utf-8")
    for text in (_page_text(output, "alpha-bench"), directory):
        part_of = _jsonld_blocks(text)[0]["isPartOf"]
        assert part_of["@type"] == "WebSite"
        assert part_of["@id"] == "https://benchmark-radar.org/#website"
        assert part_of["url"] == "https://benchmark-radar.org/"


def test_values_are_escaped_and_cannot_inject_markup(tmp_path):
    output = _generated_pages(
        tmp_path,
        _shard(
            "alpha-bench",
            "Alpha <script>alert(1)</script>",
            description="Cross-site <script>description</script> payload",
            publisher='"><img src=x onerror=alert(2)>',
        ),
    )
    page = _page_text(output, "alpha-bench")
    assert "<script>alert(1)</script>" not in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page
    assert "<img src=x onerror" not in page
    assert "payload</script>" not in page
    # two JSON-LD blocks, chrome data, two chrome scripts, the citation copy
    # text and share-card.js
    assert page.count("</script>") == 7


def test_no_placeholder_text_for_missing_fields(tmp_path):
    output = _generated_pages(tmp_path, _shard("alpha-bench", "Alpha Bench"))
    page = _page_text(output, "alpha-bench")
    for token in ("undefined", "None", "NaN", "null"):
        assert token not in page.lower()
    assert "Description unavailable" not in page


def test_zero_score_is_rendered_not_replaced(tmp_path):
    output = _generated_pages(
        tmp_path,
        _shard(
            "alpha-bench",
            "Alpha Bench",
            scores=[{"model_name": "Model-X", "organization": "Org", "raw_value": "0", "value": 0}],
        ),
    )
    page = _page_text(output, "alpha-bench")
    assert "<td>0</td>" in page
    assert "<td>—</td>" not in page.split("Reported value", 1)[1].split("</tr>", 1)[0]


def test_scores_are_partitioned_by_source(tmp_path):
    output = _generated_pages(
        tmp_path,
        _shard(
            "alpha-bench",
            "Alpha Bench",
            source="llm_stats",
            scores=[
                {"model_name": "A", "organization": "OrgA", "raw_value": "0.6", "value": 0.6},
                {"model_name": "B", "organization": "OrgB", "raw_value": "0.4", "value": 0.4},
            ],
        ),
    )
    page = _page_text(output, "alpha-bench")
    assert "LLM Stats" in page
    assert "llm_stats" not in page
    assert "never merged into a single cross-source ranking" in page
    evidence = page.split('<details class="record-scores">', 1)[1].split("</details>")[0]
    assert '<p class="caveat">Reported scores: 2</p>' in evidence
    assert "<dt>Reported scores</dt>" not in page


def test_directory_page_lists_every_benchmark(tmp_path):
    output = _generated_pages(
        tmp_path,
        _shard("zeta-bench", "Zeta Bench"),
        _shard("alpha-bench", "Alpha Bench"),
    )
    directory = (output / "index.html").read_text(encoding="utf-8")
    assert "<title>Benchmark directory · Benchmark Radar</title>" in directory
    assert "Alpha Bench" in directory and "Zeta Bench" in directory
    assert directory.index("Alpha Bench") < directory.index("Zeta Bench")
    assert "2 benchmarks" in directory
    assert '<a href="https://benchmark-radar.org/benchmarks/alpha-bench/">' in directory


def test_benchmark_page_urls_are_sorted_canonicals(tmp_path):
    shard_dir = _write_shards(
        tmp_path,
        _shard("zeta-bench", "Zeta Bench"),
        _shard("alpha-bench", "Alpha Bench"),
    )
    urls = benchmark_page_urls(shard_dir)
    assert urls == [
        f"{SITE_URL}/benchmarks/alpha-bench/",
        f"{SITE_URL}/benchmarks/zeta-bench/",
    ]
    assert benchmark_page_urls(tmp_path / "missing") == []


def test_sitemap_includes_benchmark_pages_when_entries_are_passed(tmp_path):
    tree = sitemap_tree(
        [{"generated_at": "2026-08-21T02:17:00+00:00"}],
        [("/benchmarks/alpha-bench/", "2025-05-22"), ("/benchmarks/zeta-bench/", None)],
    )
    urls = [
        node.text
        for node in tree.getroot().findall(
            "sm:url/sm:loc", {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        )
    ]
    assert urls == [
        f"{SITE_URL}/",
        f"{SITE_URL}/library/",
        f"{SITE_URL}/models/",
        f"{SITE_URL}/trends/",
        f"{SITE_URL}/saturation/",
        f"{SITE_URL}/leaderboard/",
        f"{SITE_URL}/explore/",
        f"{SITE_URL}/cli/",
        f"{SITE_URL}/cite/",
        f"{SITE_URL}/rubric/",
        f"{SITE_URL}/benchmarks/",
        f"{SITE_URL}/benchmarks/alpha-bench/",
        f"{SITE_URL}/benchmarks/zeta-bench/",
    ]
    lastmods = [
        node.text
        for node in tree.getroot().findall(
            "sm:url/sm:lastmod", {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        )
    ]
    # Eleven site-wide dates, then the benchmark's own; the undated page gets none.
    assert lastmods == ["2026-08-21"] * 11 + ["2025-05-22"]


def test_benchmark_sitemap_omits_unverified_page_change_dates(tmp_path):
    """Release/score dates describe evidence, not when the page changed (#987)."""
    shard_dir = _write_shards(
        tmp_path,
        _shard("zeta-bench", "Zeta Bench", released=None, description="Zeta tasks."),
        _shard("release-only", "Release Only", released="2025-03-04", description="Release tasks."),
        _shard("alpha-bench", "Alpha Bench", released="2024-02-01"),
    )
    alpha = json.loads((shard_dir / "alpha-bench.json").read_text(encoding="utf-8"))
    alpha["scores_by_source"] = {
        "model_reports": {
            "rows": [
                {"reported_date": "2025-05-22"},
                {"reported_date": "2026-01-09"},
                {"reported_date": "not a date"},
                # Right shape, no such day. It must not reach the sitemap.
                {"reported_date": "2026-02-30"},
            ]
        }
    }
    (shard_dir / "alpha-bench.json").write_text(json.dumps(alpha), encoding="utf-8")

    entries = benchmark_sitemap_entries(shard_dir)
    assert entries == [
        ("/benchmarks/alpha-bench/", None),
        ("/benchmarks/release-only/", None),
        ("/benchmarks/zeta-bench/", None),
    ]
    # The serializer must not fill an unknown benchmark date with the global
    # snapshot date. Keep every URL, including release-only and undated rows.
    namespace = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    tree = sitemap_tree([{"generated_at": "2026-10-26T00:00:00Z"}], entries)
    expected_urls = {SITE_URL + path for path, _ in entries}
    benchmark_nodes = [
        node
        for node in tree.getroot().findall("sm:url", namespace)
        if node.findtext("sm:loc", namespaces=namespace) in expected_urls
    ]
    assert len(benchmark_nodes) == len(entries)
    assert all(node.find("sm:lastmod", namespace) is None for node in benchmark_nodes)
    assert benchmark_sitemap_entries(tmp_path / "missing") == []
    empty = tmp_path / "empty"
    empty.mkdir()
    assert benchmark_sitemap_entries(empty) == []


def test_write_benchmark_pages_fails_loudly_without_shards(tmp_path):
    with pytest.raises(FileNotFoundError):
        write_benchmark_pages(tmp_path / "missing", tmp_path / "out")
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(ValueError):
        write_benchmark_pages(empty, tmp_path / "out")


def test_path_traversal_slug_is_rejected(tmp_path):
    shard_dir = _write_shards(tmp_path, _shard("alpha-bench", "Alpha Bench"))
    (shard_dir / "..%2fescape.json").write_text(
        json.dumps(_shard("../escape", "Escape")), encoding="utf-8"
    )
    with pytest.raises(ValueError):
        write_benchmark_pages(shard_dir, tmp_path / "out")


def test_slug_outside_the_slug_alphabet_is_rejected(tmp_path):
    """A slug reaches URLs and attributes unescaped, so the guard is the alphabet."""
    shard_dir = _write_shards(tmp_path, _shard("alpha-bench", "Alpha Bench"))
    (shard_dir / "quoted.json").write_text(
        json.dumps(_shard('alpha" onload="x', "Quoted")), encoding="utf-8"
    )
    with pytest.raises(ValueError):
        write_benchmark_pages(shard_dir, tmp_path / "out")


def _artifact_shard(slug: str, name: str, kinds: list[str], **kwargs) -> dict:
    shard = _shard(slug, name, **kwargs)
    shard["record"]["artifacts"] = [
        {"kind": kind, "url": f"https://example.org/{slug}/{kind}"} for kind in kinds
    ]
    return shard


def test_title_lists_only_the_search_intents_the_page_can_answer(tmp_path):
    """A title promising a dataset link on a page without one is a rewritten title."""
    output = _generated_pages(
        tmp_path,
        _artifact_shard("alpha-bench", "Alpha Bench", ["paper", "repo"]),
        _artifact_shard(
            "gpqa",
            "GPQA",
            ["dataset"],
            scores=[{"model_name": "A", "raw_value": "0.6", "value": 0.6}],
        ),
    )
    alpha = _page_text(output, "alpha-bench")
    gpqa = _page_text(output, "gpqa")
    # The facets follow the links and scores the page holds; the wording of
    # each is not the subject here (review on #1436).
    alpha_title = alpha.split("<title>", 1)[1].split("</title>", 1)[0]
    gpqa_title = gpqa.split("<title>", 1)[1].split("</title>", 1)[0]
    assert "Paper" in alpha_title and "Code" in alpha_title
    assert "Dataset" not in alpha_title
    assert "Dataset" in gpqa_title
    assert "Paper" not in gpqa_title and "Code" not in gpqa_title
    # "GPQA" carries no "bench", so the word a reader types is added to it.
    assert gpqa_title.startswith("GPQA Benchmark: ")


def test_the_heading_keeps_the_catalog_name(tmp_path):
    """Codex on #1436: the title rule is for search; the visible heading keeps
    the catalog name and does not add a second "Benchmark" to one that has it."""
    name = "LegalBench: A Collaboratively Built Benchmark for Legal Reasoning"
    page = _page_text(_generated_pages(tmp_path, _shard("legal", name)), "legal")
    heading = page.split("<h1>", 1)[1].split("</h1>", 1)[0]
    assert heading == name


def test_the_source_label_is_on_the_page_not_in_the_title(tmp_path):
    """#1101: "(LLM Stats)" is provenance a searcher never types, and it pushed
    the useful words past the cut-off. It stays on the page as the importer."""
    output = _generated_pages(
        tmp_path,
        _shard("mvbench-llm-stats", "MVBench", source="llm_stats"),
        _shard("mvbench-opencompass", "MVBench", source="opencompass_hub"),
    )
    first = _page_text(output, "mvbench-llm-stats")
    second = _page_text(output, "mvbench-opencompass")
    for page in (first, second):
        title = page.split("<title>", 1)[1].split("</title>", 1)[0]
        assert "LLM Stats" not in title and "OpenCompass Hub" not in title, title
    assert "<dt>Importer</dt><dd>LLM Stats</dd>" in first
    assert "<dt>Importer</dt><dd>OpenCompass Hub</dd>" in second


def test_every_benchmark_title_follows_the_search_pattern(tmp_path):
    """#1101: every page title starts with the name, then "Benchmark" unless the
    name already ends in "bench", "benchmark" or "benchmarks", and never carries
    the importer's label. Checked structurally on every generated page, not
    against fixed wording, so the facet words can change (review on #1436)."""
    shards = [
        _artifact_shard("agieval", "AGIEval", ["paper", "repo"]),
        _artifact_shard("mvbench", "MVBench", ["dataset"], source="llm_stats"),
        _artifact_shard(
            "swe", "SWE-bench Verified", [], scores=[{"model_name": "A", "value": 0.5}]
        ),
        _artifact_shard("plural", "ChemE ML Benchmarks", ["paper"]),
        _artifact_shard("closing", "MGSM (Multilingual Grade School Math (MGSM) benchmark)", []),
        _shard("mvbench-two", "MVBench", source="opencompass_hub"),
    ]
    output = _generated_pages(tmp_path, *shards)
    for shard in shards:
        record = shard["record"]
        page = _page_text(output, record["slug"])
        title = page.split("<title>", 1)[1].split("</title>", 1)[0]
        name = record["name"]
        assert title.startswith(name), title
        rest = title[len(name) :]
        ends = name.lower().rstrip(" )].").endswith(("bench", "benchmark", "benchmarks"))
        assert rest.startswith(": " if ends else " Benchmark: "), title
        assert title.endswith(" | Benchmark Radar"), title
        assert "(" not in rest.split(" | ")[0], title
        assert record["source"] not in title


def test_artifact_links_are_published_instead_of_staying_in_the_shard(tmp_path):
    output = _generated_pages(
        tmp_path, _artifact_shard("alpha-bench", "Alpha Bench", ["paper", "repo", "dataset"])
    )
    page = _page_text(output, "alpha-bench")
    assert "<h2>Alpha Bench paper, code and dataset</h2>" in page
    for kind in ("paper", "repo", "dataset"):
        assert f'href="https://example.org/alpha-bench/{kind}"' in page


def test_resource_chips_share_marks_and_only_remove_repeated_destinations(tmp_path):
    shard = _shard("alpha-bench", "Alpha Bench")
    shard["record"]["artifacts"] = [
        {"kind": "repo", "url": "https://github.com/example/bench"},
        {"kind": "repo", "url": " https://github.com/example/bench "},
        {"kind": "repo", "url": "https://www.github.com/example/other"},
        {"kind": "paper", "url": "https://arxiv.org/abs/example"},
        {"kind": "dataset", "url": "https://huggingface.co/datasets/example/bench"},
        {"kind": "paper", "url": "ftp://example.org/paper"},
        {"kind": "website", "url": "https://github.com.example.org/bench"},
    ]
    shard["record"]["provenance"] = {"source_url": "https://github.com/example/bench"}
    page = _page_text(_generated_pages(tmp_path, shard), "alpha-bench")
    assert page.count('href="https://github.com/example/bench"') == 1
    assert 'href="https://www.github.com/example/other"' in page
    for brand in ("github", "arxiv", "huggingface"):
        assert f'href="/assets/source-icons.svg#{brand}"' in page
    assert 'aria-label="Code · https://github.com/example/bench · GitHub"' in page
    assert 'aria-label="Code · https://www.github.com/example/other · GitHub"' in page
    assert 'aria-label="Website · github.com.example.org"' in page
    assert "Original evidence" not in page
    assert 'href="ftp://example.org/paper"' not in page


def test_related_benchmarks_link_siblings_in_the_same_category(tmp_path):
    output = _generated_pages(
        tmp_path,
        _shard("alpha-bench", "Alpha Bench", categories=["coding_agent"]),
        _shard("beta-bench", "Beta Bench", categories=["coding_agent"]),
        _shard("gamma-bench", "Gamma Bench", categories=["safety"]),
    )
    alpha = _page_text(output, "alpha-bench")
    assert "<h2>Related coding agent benchmarks</h2>" in alpha
    assert f'href="{SITE_URL}/benchmarks/beta-bench/"' in alpha
    assert "gamma-bench" not in alpha
    # A page never lists itself as its own neighbour: the only self-reference
    # left is the canonical URL in the head.
    assert alpha.count(f'href="{SITE_URL}/benchmarks/alpha-bench/"') == 1


def test_related_heading_names_the_categories_the_first_link_shares(tmp_path):
    """The heading describes the first link, whatever evidence ranked it first."""
    paper = [{"kind": "paper", "url": "https://arxiv.org/abs/2601.00001"}]
    shards = [
        _shard("alpha-bench", "Alpha Bench", categories=["coding_agent"]),
        _shard("beta-bench", "Beta Bench", categories=["coding_agent"]),
        _shard("gamma-bench", "Gamma Bench", categories=["safety"]),
    ]
    for shard in shards:
        shard["record"]["artifacts"] = paper
    output = _generated_pages(tmp_path, *shards)
    assert "coding agent" in _heading_above_link(_page_text(output, "alpha-bench"), "beta-bench")
    assert "safety" not in _heading_above_link(_page_text(output, "gamma-bench"), "alpha-bench")


def _heading_above_link(page: str, slug: str) -> str:
    above = page[: page.index(f'href="{SITE_URL}/benchmarks/{slug}/"')]
    return above.rsplit("<h2>", 1)[1].split("</h2>", 1)[0]


def _related_targets(page: str) -> list[str]:
    section = page.split("<h2>Related", 1)[1].split("</ul>", 1)[0]
    return [chunk.split("/", 1)[0] for chunk in section.split(f"{SITE_URL}/benchmarks/")[1:]]


def test_related_links_spread_across_a_category_instead_of_its_alphabetical_head(tmp_path):
    """Issue #673: name order sent every page's links to the same eight pages."""
    shards = [
        _shard(f"bench-{index:02d}", f"Bench {index:02d}", categories=["coding_agent"])
        for index in range(20)
    ]
    output = _generated_pages(tmp_path, *shards)
    linked = {
        target
        for shard in shards
        for target in _related_targets(_page_text(output, shard["record"]["slug"]))
    }
    # Name order reached 9 of 20 pages; equal candidates must now spread.
    assert len(linked) >= 15


def test_a_shared_artifact_outranks_alphabetically_earlier_category_siblings(tmp_path):
    siblings = [
        _shard(f"a-bench-{index}", f"A Bench {index}", categories=["coding_agent"])
        for index in range(10)
    ]
    alpha = _shard("alpha-tasks", "Alpha Tasks", categories=["coding_agent"])
    zeta = _shard("zeta-bench", "Zeta Bench", categories=["coding_agent"])
    shared = [{"kind": "paper", "url": "https://arxiv.org/abs/2601.00001"}]
    alpha["record"]["artifacts"] = shared
    zeta["record"]["artifacts"] = shared
    output = _generated_pages(tmp_path, *siblings, alpha, zeta)
    assert _related_targets(_page_text(output, "alpha-tasks"))[0] == "zeta-bench"


def test_status_tags_do_not_relate_benchmarks(tmp_path):
    output = _generated_pages(
        tmp_path,
        _shard("alpha-bench", "Alpha Bench", categories=["Unsupported", "不支持"]),
        _shard("beta-bench", "Beta Bench", categories=["Unsupported", "不支持"]),
    )
    assert "beta-bench" not in _page_text(output, "alpha-bench")


def test_uncategorized_placeholder_is_never_shown_or_used_to_relate(tmp_path):
    """#1506: uncurated imports share only the placeholder domain."""
    output = _generated_pages(
        tmp_path,
        _shard("alpha-bench", "Alpha Bench", categories=["uncategorized"]),
        _shard("beta-bench", "Beta Bench", categories=["uncategorized"]),
    )
    page = _page_text(output, "alpha-bench")
    assert "beta-bench" not in page
    assert "uncategorized" not in page.lower()
    assert "Not yet curated" in page
    assert "curation pending" in page


def test_a_curated_page_carries_no_curation_status(tmp_path):
    output = _generated_pages(tmp_path, _shard("alpha-bench", "Alpha Bench", categories=["coding"]))
    assert "curation pending" not in _page_text(output, "alpha-bench")


def test_citing_documents_are_listed_with_their_sources(tmp_path):
    shard = _shard("alpha-bench", "Alpha Bench")
    shard["record"]["documents"] = [
        {
            "title": "Claude Opus 5",
            "organization": "Anthropic",
            "published": "2026-07-24",
            "source_url": "https://example.org/opus-5",
        }
    ]
    output = _generated_pages(tmp_path, shard)
    page = _page_text(output, "alpha-bench")
    assert "<h2>Which sources cite Alpha Bench?</h2>" in page
    assert 'href="https://example.org/opus-5"' in page


def test_a_two_word_category_description_is_padded_with_real_evidence(tmp_path):
    """`Coding` describes nothing and reads identically on forty other pages."""
    output = _generated_pages(
        tmp_path,
        _shard(
            "alpha-bench",
            "Alpha Bench",
            description="Coding",
            scores=[{"model_name": "A", "raw_value": "0.6", "value": 0.6}],
        ),
    )
    description = _page_text(output, "alpha-bench").split('name="description" content="')[1]
    description = description.split('"')[0]
    assert description.startswith("Coding.")
    assert "1 reported scores" in description


def test_page_publishes_recorded_audits_with_receipts(tmp_path):
    shard = _shard("alpha-bench", "Alpha Bench")
    shard["record"]["audits"] = [
        {
            "auditor": "June Kim",
            "audit_date": "2026-05-24",
            "audit_url": "https://example.com/alpha-audit",
            "finding": "Some Alpha instances cannot run.",
            "receipts": ["https://example.com/alpha-receipt"],
        }
    ]
    output = _generated_pages(tmp_path, shard)
    page = _page_text(output, "alpha-bench")
    assert "Independent audits of Alpha Bench" in page
    assert "Some Alpha instances cannot run." in page
    assert 'href="https://example.com/alpha-audit"' in page
    assert 'href="https://example.com/alpha-receipt"' in page


def test_page_without_audits_has_no_audits_section(tmp_path):
    output = _generated_pages(tmp_path, _shard("alpha-bench", "Alpha Bench"))
    assert "Independent audits" not in _page_text(output, "alpha-bench")


def test_renamed_record_forwards_its_former_address_and_names_its_origin(tmp_path):
    # Issue #1589: a Claire Radar record is named after its arXiv paper, and
    # the address it had under the importer's name forwards to it.
    shard = _shard("arxiv-2610-07423", "2D FET Bench", source="claire_radar")
    shard["record"]["key"] = "arxiv:2610.07423"
    shard["record"]["former_keys"] = ["claire-radar:2610.07423"]
    # As normalize-catalog writes it (catalog_slugs.former_slugs, #1106).
    shard["record"]["former_slugs"] = ["claire-radar-2610-07423"]
    output = _generated_pages(tmp_path, shard, _shard("alpha-bench", "Alpha Bench"))

    forward = _page_text(output, "claire-radar-2610-07423")
    assert 'href="/benchmarks/arxiv-2610-07423/"' in forward
    assert f'<link rel="canonical" href="{SITE_URL}/benchmarks/arxiv-2610-07423/">' in forward
    assert '<meta name="robots" content="noindex">' in forward
    assert benchmark_page_urls(tmp_path / "shards") == [
        f"{SITE_URL}/benchmarks/alpha-bench/",
        f"{SITE_URL}/benchmarks/arxiv-2610-07423/",
    ]

    page = _page_text(output, "arxiv-2610-07423")
    assert "<dt>Source</dt><dd>arXiv</dd>" in page
    assert SOURCE_LABELS["claire_radar"] not in page
    assert "<dt>Importer</dt>" in _page_text(output, "alpha-bench")


def _equivalent(*shards: dict) -> None:
    """Give each shard the sibling descriptors normalize-catalog writes for one group."""
    for shard in shards:
        shard["siblings"] = [
            {
                "key": other["record"]["key"],
                "slug": other["record"]["slug"],
                "name": other["record"]["name"],
                "source": other["record"]["source"],
                "relation": "equivalent",
            }
            for other in shards
            if other is not shard
        ]


def _canonical_href(page: str) -> str:
    return re.search(r'<link rel="canonical" href="([^"]+)">', page).group(1)


def test_reviewed_equivalent_pages_share_one_canonical_and_one_sitemap_entry(tmp_path):
    # Issue #1105: one benchmark, one page per source, one canonical. The
    # primary is the member with the most linked artifacts.
    mmlu = _shard("mmlu", "MMLU", source="model_reports")
    mmlu["record"]["artifacts"] = [
        {"kind": "paper", "url": "https://arxiv.org/abs/2009.03300"},
        {"kind": "repo", "url": "https://github.com/hendrycks/test"},
    ]
    stats = _shard("llm-stats-mmlu", "MMLU", source="llm_stats", scores=[{"score": 90}] * 5)
    stats["record"]["artifacts"] = [{"kind": "paper", "url": "https://arxiv.org/abs/2009.03300"}]
    stats["record"]["former_keys"] = ["llm-stats:old-mmlu"]
    hub = _shard("opencompass-498-mmlu", "MMLU", source="opencompass_hub")
    _equivalent(mmlu, stats, hub)
    # Equal artifacts: the member with more reported scores is primary.
    ifeval = _shard("ifeval", "IFEval", source="model_reports")
    stats_ifeval = _shard("llm-stats-ifeval", "IFEval", source="llm_stats", scores=[{"score": 80}])
    _equivalent(ifeval, stats_ifeval)
    # A variant is related, not the same benchmark: it never consolidates.
    # Each has a description, so the indexability gate (#1910) keeps it listed.
    mmmu = _shard("mmmu", "MMMU", description="Multimodal questions.")
    mmmu_pro = _shard("mmmu-pro", "MMMU-Pro", description="Harder multimodal questions.")
    mmmu["siblings"] = [
        {
            "key": "test_source:mmmu-pro",
            "slug": "mmmu-pro",
            "name": "MMMU-Pro",
            "source": "test_source",
            "relation": "variant:successor",
        }
    ]
    # A shared name without a reviewed group never consolidates either.
    same_name = _shard(
        "llm-stats-mmmu", "MMMU", source="llm_stats", description="Multimodal questions."
    )
    shards = (mmlu, stats, hub, ifeval, stats_ifeval, mmmu, mmmu_pro, same_name)
    output = _generated_pages(tmp_path, *shards)

    canonical = {
        shard["record"]["slug"]: _canonical_href(_page_text(output, shard["record"]["slug"]))
        for shard in shards
    }
    assert canonical == {
        "mmlu": f"{SITE_URL}/benchmarks/mmlu/",
        "llm-stats-mmlu": f"{SITE_URL}/benchmarks/mmlu/",
        "opencompass-498-mmlu": f"{SITE_URL}/benchmarks/mmlu/",
        "ifeval": f"{SITE_URL}/benchmarks/llm-stats-ifeval/",
        "llm-stats-ifeval": f"{SITE_URL}/benchmarks/llm-stats-ifeval/",
        "mmmu": f"{SITE_URL}/benchmarks/mmmu/",
        "mmmu-pro": f"{SITE_URL}/benchmarks/mmmu-pro/",
        "llm-stats-mmmu": f"{SITE_URL}/benchmarks/llm-stats-mmmu/",
    }

    sitemap = {SITE_URL + path for path, _ in benchmark_sitemap_entries(tmp_path / "shards")}
    assert sitemap == set(canonical.values())
    primaries = sorted(url.split("/")[-2] for url in set(canonical.values()))
    assert benchmark_page_urls(tmp_path / "shards") == [
        f"{SITE_URL}/benchmarks/{slug}/" for slug in primaries
    ]
    # No two sitemap URLs belong to one reviewed group, and every page's
    # canonical is a sitemap URL.
    for shard in shards:
        group = {shard["record"]["slug"]} | {
            sibling["slug"] for sibling in shard["siblings"] if sibling["relation"] == "equivalent"
        }
        assert len({f"{SITE_URL}/benchmarks/{slug}/" for slug in group} & sitemap) == 1
        assert canonical[shard["record"]["slug"]] in sitemap

    # Every page stays served and listed in the directory.
    directory = (output / "index.html").read_text(encoding="utf-8")
    for shard in shards:
        assert f'href="{SITE_URL}/benchmarks/{shard["record"]["slug"]}/"' in directory

    # A former address still sends readers to its record, while its canonical
    # skips the hop and names the group's primary.
    forward = _page_text(output, "llm-stats-old-mmlu")
    assert 'href="/benchmarks/llm-stats-mmlu/"' in forward
    assert _canonical_href(forward) == f"{SITE_URL}/benchmarks/mmlu/"


def _robots(page: str) -> str:
    return re.search(r'<meta name="robots" content="([^"]+)">', page).group(1)


def test_pages_with_nothing_of_their_own_are_noindex_and_left_out_of_the_sitemap(tmp_path):
    """#1910: a page is indexable once it has a description, a paper, code, or a score."""
    bare = _shard("bare-bench", "Bare Bench", source="huggingface_bench")
    bare["record"]["artifacts"] = [
        {"kind": "dataset", "url": "https://huggingface.co/datasets/someone/bare-bench"}
    ]
    described = _shard("described-bench", "Described Bench", description="Tests things.")
    paper = _shard("paper-bench", "Paper Bench")
    paper["record"]["artifacts"] = [{"kind": "paper", "url": "https://arxiv.org/abs/2401.00001"}]
    code = _shard("code-bench", "Code Bench")
    code["record"]["artifacts"] = [{"kind": "repo", "url": "https://github.com/someone/code"}]
    scored = _shard("scored-bench", "Scored Bench", scores=[{"score": 50}])
    shards = (bare, described, paper, code, scored)
    output = _generated_pages(tmp_path, *shards)

    indexable = {"described-bench", "paper-bench", "code-bench", "scored-bench"}
    for shard in shards:
        slug = shard["record"]["slug"]
        robots = _robots(_page_text(output, slug))
        assert robots.startswith("index") is (slug in indexable), (slug, robots)
    assert _robots(_page_text(output, "bare-bench")) == "noindex,follow"

    sitemap = {path for path, _ in benchmark_sitemap_entries(tmp_path / "shards")}
    assert sitemap == {f"/benchmarks/{slug}/" for slug in indexable}
    # The bare page is still built, canonical to itself, and listed in the directory.
    assert benchmark_page_urls(tmp_path / "shards") == [
        f"{SITE_URL}/benchmarks/{slug}/" for slug in sorted({*indexable, "bare-bench"})
    ]
    directory = (output / "index.html").read_text(encoding="utf-8")
    assert f'href="{SITE_URL}/benchmarks/bare-bench/"' in directory


class _ReportedBy(HTMLParser):
    """The items of a page's `#reported-by` list, as current flag, link and text."""

    def __init__(self) -> None:
        super().__init__()
        self.depth = 0
        self.items: list[dict] = []

    def handle_starttag(self, tag: str, attrs: list) -> None:
        attributes = dict(attrs)
        if tag == "section" and (self.depth or attributes.get("id") == "reported-by"):
            self.depth += 1
        elif self.depth and tag == "li":
            current = attributes.get("aria-current") == "page"
            self.items.append({"current": current, "href": None, "text": ""})
        elif self.depth and tag == "a" and self.items:
            self.items[-1]["href"] = attributes.get("href")

    def handle_endtag(self, tag: str) -> None:
        if tag == "section" and self.depth:
            self.depth -= 1

    def handle_data(self, data: str) -> None:
        if self.depth and self.items:
            self.items[-1]["text"] += data


def _reported_by(page: str) -> list[dict]:
    parser = _ReportedBy()
    parser.feed(page)
    return parser.items


def test_reported_by_links_every_other_record_of_the_group(tmp_path):
    mmlu = _shard("mmlu", "MMLU", source="model_reports")
    mmlu["record"]["artifacts"] = [{"kind": "paper", "url": "https://arxiv.org/abs/2009.03300"}]
    stats = _shard("llm-stats-mmlu", "MMLU <5-shot>", source="llm_stats")
    hub = _shard("opencompass-498-mmlu", "MMLU", source="opencompass_hub")
    _equivalent(mmlu, stats, hub)
    output = _generated_pages(tmp_path, mmlu, stats, hub, _shard("lone-bench", "Lone Bench"))

    group = {shard["record"]["slug"]: shard["record"]["source"] for shard in (mmlu, stats, hub)}
    for slug in group:
        page = _page_text(output, slug)
        items = _reported_by(page)
        # The page itself is marked, not linked; every other record is linked.
        assert [item["href"] for item in items if item["current"]] == [None]
        listed = [slug if item["current"] else item["href"].split("/")[-2] for item in items]
        # One item per record of the group, the primary first.
        assert listed == ["mmlu", "llm-stats-mmlu", "opencompass-498-mmlu"]
        for member, item in zip(listed, items, strict=True):
            assert SOURCE_LABELS[group[member]] in item["text"]
            if not item["current"]:
                assert item["href"] == f"{SITE_URL}/benchmarks/{member}/"
        # A record name reaches the page escaped.
        assert any("MMLU <5-shot>" in item["text"] for item in items)
        assert "<5-shot>" not in page

    assert _reported_by(_page_text(output, "lone-bench")) == []
    assert 'id="reported-by"' not in _page_text(output, "lone-bench")


def test_addresses_from_before_the_slug_migration_forward_to_the_record(tmp_path):
    # Issue #1106: #1537 named pages after the benchmark, so the address a
    # page had under its source key (/benchmarks/llm-stats-mmlu/) went
    # missing. It now forwards, stays out of the sitemap, and never replaces
    # a page that holds that slug today.
    mmlu = _shard("mmlu-4", "MMLU", source="llm_stats")
    mmlu["record"].update(key="llm-stats:mmlu", former_slugs=["llm-stats-mmlu"])
    holder = _shard("llm-stats-gpqa", "Holder")
    gpqa = _shard("gpqa", "GPQA", source="llm_stats")
    gpqa["record"].update(key="llm-stats:gpqa", former_slugs=["llm-stats-gpqa"])
    output = _generated_pages(tmp_path, mmlu, holder, gpqa)

    forward = _page_text(output, "llm-stats-mmlu")
    assert 'href="/benchmarks/mmlu-4/"' in forward
    assert '<meta name="robots" content="noindex">' in forward
    assert "Holder" in _page_text(output, "llm-stats-gpqa")
    assert f"{SITE_URL}/benchmarks/llm-stats-mmlu/" not in benchmark_page_urls(tmp_path / "shards")
