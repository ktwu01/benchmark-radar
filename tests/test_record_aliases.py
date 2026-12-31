from xml.etree import ElementTree as ET

from benchmark_radar.feed import SITE_URL
from benchmark_radar.record_aliases import github_repo
from benchmark_radar.record_pages import write_record_pages


def _paper(arxiv_id, *artifact_urls, date="2026-11-10"):
    return {
        "observation_kind": "evidence",
        "source": "Hugging Face Papers",
        "source_id": arxiv_id,
        "title": f"Paper {arxiv_id}",
        "url": f"https://huggingface.co/papers/{arxiv_id}",
        "artifact_urls": list(artifact_urls),
        "snapshot_date": date,
        "discovered_at": f"{date}T13:00:00+00:00",
    }


def _github(source_id, date="2026-11-10"):
    return {
        "observation_kind": "evidence",
        "source": "GitHub",
        "source_id": source_id,
        "title": f"Repo {source_id}",
        "url": f"https://github.com/{source_id}",
        "snapshot_date": date,
        "discovered_at": f"{date}T13:00:00+00:00",
    }


def _page(site, slug):
    return (site / "records" / slug / "index.html").read_text(encoding="utf-8")


def _sitemap_locs(site):
    index = ET.parse(site / "sitemap-records.xml").getroot()
    ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    locs = []
    for part in index.findall("sm:sitemap/sm:loc", ns):
        name = part.text.rsplit("/", 1)[-1]
        locs += [node.text for node in ET.parse(site / name).getroot().findall("sm:url/sm:loc", ns)]
    return locs


def test_github_repo_reads_only_repository_links():
    assert github_repo("https://github.com/franciscoliu/SAFI") == "franciscoliu/SAFI"
    assert github_repo("https://www.github.com/o/r.git") == "o/r"
    assert github_repo("https://github.com/o/r/tree/main/bench") == "o/r"
    assert github_repo("https://github.com/orgs/naver-ai/repositories") is None
    assert github_repo("https://github.com/topics/benchmark") is None
    assert github_repo("https://github.com/franciscoliu") is None
    assert github_repo("https://gist.github.com/o/abc123") is None
    assert github_repo("https://huggingface.co/o/r") is None
    assert github_repo(None) is None


def test_a_paper_citing_a_repo_is_reachable_at_the_repo_address(tmp_path):
    report = write_record_pages(
        [_paper("2611.26239", "https://github.com/franciscoliu/SAFI")], tmp_path
    )
    assert report["page_count"] == 1
    assert report["alias_count"] == 1
    target = "/records/hugging-face-papers/2611.26239/"
    alias = _page(tmp_path, "github/franciscoliu/safi")
    assert f'<meta http-equiv="refresh" content="0; url={target}">' in alias
    assert '<meta name="robots" content="noindex">' in alias
    assert f'<link rel="canonical" href="{SITE_URL}{target}">' in alias
    assert "Paper 2611.26239" in _page(tmp_path, "hugging-face-papers/2611.26239")


def test_aliases_stay_out_of_the_sitemap(tmp_path):
    write_record_pages([_paper("2611.26239", "https://github.com/o/r")], tmp_path)
    locs = _sitemap_locs(tmp_path)
    assert f"{SITE_URL}/records/hugging-face-papers/2611.26239/" in locs
    assert not any("/records/github/o/r/" in loc for loc in locs)


def test_a_genuine_github_record_keeps_its_own_page(tmp_path):
    report = write_record_pages(
        [_github("o/r"), _paper("2611.00001", "https://github.com/o/r")], tmp_path
    )
    assert report["alias_count"] == 0
    page = _page(tmp_path, "github/o/r")
    assert "Repo o/r" in page
    assert "noindex" not in page


def test_several_papers_citing_one_repo_share_a_listing(tmp_path):
    rows = [
        _paper("2611.00001", "https://github.com/Lab/Shared"),
        _paper("2611.00002", "https://github.com/lab/shared/tree/main"),
    ]
    report = write_record_pages(rows, tmp_path)
    assert report["alias_count"] == 1
    listing = _page(tmp_path, "github/lab/shared")
    assert "http-equiv" not in listing
    assert '<meta name="robots" content="noindex">' in listing
    assert 'href="/records/hugging-face-papers/2611.00001/"' in listing
    assert 'href="/records/hugging-face-papers/2611.00002/"' in listing
    assert not list((tmp_path / "records" / "github" / "lab").glob("shared-*"))


def test_a_version_folded_into_another_keeps_its_address(tmp_path):
    # #1367: two same-day passes saw two versions of one Zenodo deposit and
    # merged them into the newer one. The older version's page address still
    # leads to the record, without a second page in the sitemap.
    newer = {
        "observation_kind": "evidence",
        "source": "DataCite",
        "source_id": "10.5281/zenodo.23882695",
        "title": "SigNest benchmark dataset",
        "url": "https://doi.org/10.5281/zenodo.23882695",
        "absorbed_source_ids": ["10.5281/zenodo.20965124"],
        "snapshot_date": "2026-11-10",
        "discovered_at": "2026-11-10T13:00:00+00:00",
    }
    report = write_record_pages([newer], tmp_path)
    assert report["page_count"] == 1
    old = _page(tmp_path, "datacite/10.5281/zenodo.20965124")
    assert 'url=/records/datacite/10.5281/zenodo.23882695/"' in old
    assert "noindex" in old
    assert "10.5281/zenodo.20965124" in old
    locs = _sitemap_locs(tmp_path)
    assert f"{SITE_URL}/records/datacite/10.5281/zenodo.20965124/" not in locs


def test_a_folded_version_seen_on_its_own_keeps_its_own_page(tmp_path):
    older = {
        "observation_kind": "evidence",
        "source": "DataCite",
        "source_id": "10.5281/zenodo.20965124",
        "title": "SigNest, first version",
        "url": "https://doi.org/10.5281/zenodo.20965124",
        "snapshot_date": "2026-11-03",
        "discovered_at": "2026-11-03T13:00:00+00:00",
    }
    newer = {
        **older,
        "source_id": "10.5281/zenodo.23882695",
        "title": "SigNest, second version",
        "url": "https://doi.org/10.5281/zenodo.23882695",
        "absorbed_source_ids": ["10.5281/zenodo.20965124"],
        "snapshot_date": "2026-11-10",
        "discovered_at": "2026-11-10T13:00:00+00:00",
    }
    write_record_pages([older, newer], tmp_path)
    page = _page(tmp_path, "datacite/10.5281/zenodo.20965124")
    assert "SigNest, first version" in page
    assert "noindex" not in page


def _release(repo, tag, date):
    return {
        "observation_kind": "evidence",
        "source": "GitHub Release",
        "source_id": f"{repo}@{tag}",
        "title": f"{repo} {tag}",
        "url": f"https://github.com/{repo}/releases/tag/{tag}",
        "published_at": f"{date}T08:00:00+00:00",
        "snapshot_date": date,
        "discovered_at": f"{date}T13:00:00+00:00",
    }


def test_a_repositorys_releases_share_one_page_that_lists_every_version(tmp_path):
    # #599: MTEB tags a release every few days, and each release had its own
    # page. One page per repository lists every version; each version's old
    # address leads there and stays out of the sitemap.
    rows = [
        _release("embeddings-benchmark/mteb", "2.20.11", "2026-10-02"),
        _release("embeddings-benchmark/mteb", "2.28.20", "2026-12-20"),
        _release("embeddings-benchmark/mteb", "2.26.30", "2026-11-28"),
        _release("other/tool", "1.0.0", "2026-11-01"),
    ]
    report = write_record_pages(rows, tmp_path)
    assert report["page_count"] == 2
    page = _page(tmp_path, "github-release/embeddings-benchmark/mteb")
    tags = [
        tag
        for tag in ("2.28.20", "2.26.30", "2.20.11")
        if f'href="https://github.com/embeddings-benchmark/mteb/releases/tag/{tag}"' in page
    ]
    assert tags == ["2.28.20", "2.26.30", "2.20.11"]
    assert page.index("2.28.20") < page.index("2.26.30") < page.index("2.20.11")
    # One release's notes are not shown as the project's description.
    assert "embeddings-benchmark/mteb 2.28.20" not in page
    for tag in ("2.20.11", "2.26.30", "2.28.20"):
        old = _page(tmp_path, f"github-release/embeddings-benchmark/mteb-{tag}")
        assert 'url=/records/github-release/embeddings-benchmark/mteb/"' in old
        assert "noindex" in old
    locs = _sitemap_locs(tmp_path)
    assert f"{SITE_URL}/records/github-release/embeddings-benchmark/mteb/" in locs
    assert not [loc for loc in locs if "/mteb-2." in loc]
    # Repositories never merge: the other one keeps a page of its own.
    assert "other/tool releases" in _page(tmp_path, "github-release/other/tool")


def test_search_rows_for_every_release_link_to_the_repository_page():
    from benchmark_radar.snapshots import link_record_pages

    rows = [
        _release("embeddings-benchmark/mteb", "2.20.11", "2026-10-02"),
        _release("embeddings-benchmark/mteb", "2.28.20", "2026-12-20"),
    ]
    link_record_pages({"days": []}, rows)
    assert {row["record_path"] for row in rows} == {
        "/records/github-release/embeddings-benchmark/mteb/"
    }


def test_releases_carried_only_as_links_stay_listed(tmp_path):
    # Ingest folds a batch of releases into one row, and the others survive
    # only as release links (MTEB 2.18.17 to 2.18.19 in the 2026-08-14 snapshot).
    row = _release("embeddings-benchmark/mteb", "2.18.16", "2026-08-14")
    row["artifact_urls"] = [
        "https://github.com/embeddings-benchmark/mteb",
        "https://github.com/embeddings-benchmark/mteb/releases/tag/2.18.19",
        "https://github.com/embeddings-benchmark/mteb/releases/tag/2.18.18",
    ]
    rows = [row, _release("embeddings-benchmark/mteb", "2.20.11", "2026-10-02")]
    write_record_pages(rows, tmp_path)
    page = _page(tmp_path, "github-release/embeddings-benchmark/mteb")
    for tag in ("2.20.11", "2.18.16", "2.18.19", "2.18.18"):
        assert f'href="https://github.com/embeddings-benchmark/mteb/releases/tag/{tag}"' in page
    # The row's other links stay on the page.
    assert 'href="https://github.com/embeddings-benchmark/mteb"' in page


def test_a_release_address_that_carried_a_hash_still_redirects(tmp_path):
    # v1.0+cpu and v1.0-cpu share a readable slug, so before folding the one
    # seen second had a hashed address; that exact address must still lead to
    # the repository page instead of a 404.
    from benchmark_radar.record_pages import _assign_slugs

    rows = [
        _release("lab/tool", "v1.0-cpu", "2026-11-01"),
        _release("lab/tool", "v1.0+cpu", "2026-11-02"),
    ]
    before = {item["source_id"]: slug for slug, item in _assign_slugs(rows)}
    assert before["lab/tool@v1.0+cpu"] != before["lab/tool@v1.0-cpu"]

    write_record_pages(rows, tmp_path)
    for old in before.values():
        assert 'url=/records/github-release/lab/tool/"' in _page(tmp_path, old)


def test_release_tags_that_differ_only_in_case_are_two_versions(tmp_path):
    # GitHub tag names are case-sensitive: a row for v1.0 carrying a link to
    # V1.0 stands for two releases.
    row = _release("lab/tool", "v1.0", "2026-11-01")
    row["artifact_urls"] = ["https://github.com/Lab/Tool/releases/tag/V1.0"]
    write_record_pages([row, _release("lab/tool", "v2.0", "2026-12-01")], tmp_path)
    page = _page(tmp_path, "github-release/lab/tool")
    assert 'href="https://github.com/lab/tool/releases/tag/v1.0"' in page
    assert 'href="https://github.com/lab/tool/releases/tag/V1.0"' in page
