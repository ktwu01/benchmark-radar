from urllib.parse import parse_qs, urlsplit
from xml.etree import ElementTree as ET

from benchmark_radar.feed import SITE_URL
from benchmark_radar.record_pages import (
    assign_slugs,
    base_slug,
    page_html,
    write_record_pages,
)

NS = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}


def _github(source_id, date="2026-11-10", **extra):
    return {
        "observation_kind": "evidence",
        "source": "GitHub",
        "source_id": source_id,
        "title": source_id,
        "url": f"https://github.com/{source_id}",
        "snapshot_date": date,
        "discovered_at": f"{date}T13:00:00+00:00",
        **extra,
    }


def test_github_record_slug_matches_the_repository_path():
    assert base_slug(_github("STU-4202626/EdgeAI-Performance-Analysis")) == (
        "github/stu-4202626/edgeai-performance-analysis"
    )


def test_unsafe_id_characters_never_reach_the_path():
    slug = base_slug({"source": "First-party feed", "source_id": "../a b:<x>/?p=1"})
    assert ".." not in slug
    assert all(char.isalnum() or char in "-._/" for char in slug)


def test_a_record_seen_once_more_keeps_one_page():
    rows = [
        _github("o/r", "2026-11-01", summary="old"),
        _github("o/r", "2026-11-10", summary="new"),
    ]
    assigned = assign_slugs(rows)
    assert len(assigned) == 1
    assert assigned[0][1]["summary"] == "new"


def test_a_later_case_variant_cannot_take_an_earlier_address():
    earlier = _github("Owner/Repo", "2026-08-01")
    later = _github("owner/repo", "2026-09-01")
    slugs = dict((item["source_id"], slug) for slug, item in assign_slugs([later, earlier]))
    assert slugs["Owner/Repo"] == "github/owner/repo"
    assert slugs["owner/repo"] != "github/owner/repo"


def test_page_links_the_record_and_a_prefilled_correction():
    slug = "github/o/r"
    html = page_html(slug, _github("o/r", summary="A <b>bench</b>", total_score=26.66))
    assert f'<link rel="canonical" href="{SITE_URL}/records/{slug}/">' in html
    # Markup in a summary never renders: the page shows it as the card does,
    # with named tags removed (plainSummary, #1626), and escapes the rest.
    assert '<p class="lede">A bench</p>' in html
    assert "<b>" not in html
    correction = next(part.split('"')[0] for part in html.split('href="') if "issues/new" in part)
    query = parse_qs(urlsplit(correction.replace("&amp;", "&")).query)
    assert query["template"] == ["report.yml"]
    assert query["where"] == [f"{SITE_URL}/records/{slug}/"]


def test_missing_values_are_left_out():
    html = page_html("github/o/r", _github("o/r"))
    assert "Radar score" not in html
    assert "Authors" not in html


def test_written_pages_and_sitemap_cover_every_record(tmp_path):
    rows = [_github(f"o/r{n}") for n in range(3)]
    report = write_record_pages(rows, tmp_path)
    assert report["page_count"] == 3
    index = ET.parse(tmp_path / "sitemap-records.xml").getroot()
    parts = [node.text for node in index.findall("sm:sitemap/sm:loc", NS)]
    assert parts == [f"{SITE_URL}/sitemap-records-1.xml"]
    urls = [
        node.text
        for node in ET.parse(tmp_path / "sitemap-records-1.xml")
        .getroot()
        .findall("sm:url/sm:loc", NS)
    ]
    # Three records, the /records/ directory, the GitHub listing and owner "o".
    assert len(urls) == 6
    assert f"{SITE_URL}/records/" in urls
    assert f"{SITE_URL}/records/github/" in urls
    for url in urls:
        path = url.removeprefix(SITE_URL).strip("/")
        assert (tmp_path / path / "index.html").is_file()


def test_empty_population_never_wipes_published_pages(tmp_path):
    write_record_pages([_github("o/r")], tmp_path)
    assert write_record_pages([], tmp_path)["page_count"] == 0
    assert (tmp_path / "records/github/o/r/index.html").is_file()


def test_a_deposit_date_is_not_shown_as_a_plain_publication_date():
    item = _github("o/r", published_at="2026-11-07T00:00:00+00:00")
    item.update(published_basis="created", published_source_value="2020-12")
    assert "source publication_date was 2020-12" in page_html("github/o/r", item)


def test_an_inferred_deposit_date_claims_no_source_value():
    # #1166: a sighting committed before #1151 has its basis read from the
    # date, and the depositor's value was never stored.
    plain = _github("o/r", published_at="2026-11-05T12:14:02.254619+00:00")
    unsupplied = {**plain, "published_basis": "created"}
    inferred = {**unsupplied, "published_basis_inferred": True}
    # The inferred page carries a note, and not the one that says the
    # depositor supplied no date.
    assert page_html("github/o/r", inferred) != page_html("github/o/r", plain)
    assert page_html("github/o/r", inferred) != page_html("github/o/r", unsupplied)


def test_every_page_loads_the_shared_site_chrome(tmp_path):
    write_record_pages([_github("o/r")], tmp_path)
    script = (tmp_path / "records/chrome.js").read_text(encoding="utf-8")
    assert 'class=\\"masthead\\"' in script
    for page in (
        "records/index.html",
        "records/github/index.html",
        "records/github/o/r/index.html",
    ):
        assert '<script src="/records/chrome.js"></script>' in (tmp_path / page).read_text(
            encoding="utf-8"
        )


def test_trimming_a_record_url_reaches_its_owner_listing(tmp_path):
    write_record_pages([_github("o/r"), _github("o/s")], tmp_path)
    owner = (tmp_path / "records/github/o/index.html").read_text(encoding="utf-8")
    assert 'href="/records/github/o/r/"' in owner
    assert 'href="/records/github/o/s/"' in owner


def test_feed_listing_uses_the_display_name_from_a_url_based_id(tmp_path):
    name = "Ai2"
    url = "https://allenai.org/blog/xybench"
    row = {"source": "First-party feed", "source_id": f"{name}:{url}", "url": url}
    write_record_pages([row], tmp_path)
    slug = base_slug(row)
    for depth in range(2, len(slug.split("/"))):
        prefix = "/".join(slug.split("/")[:depth])
        listing = (tmp_path / "records" / prefix / "index.html").read_text(encoding="utf-8")
        heading = listing.split("<h1>", 1)[1].split("</h1>", 1)[0]
        assert heading.split()[0] == name
        assert f'href="/records/{slug}/"' in listing
