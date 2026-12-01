import pytest

from benchmark_radar.corpus import exact_artifact_key
from benchmark_radar.related_work import _arxiv_id
from benchmark_radar.url_hosts import url_host, url_on_host


@pytest.mark.parametrize(
    ("url", "host"),
    [
        ("https://www.arxiv.org/abs/2401.00001", "arxiv.org"),
        ("HTTPS://GitHub.com/owner/repo", "github.com"),
        ("arxiv.org/abs/2401.00001", "arxiv.org"),
        ("https://user@export.arxiv.org:443/abs/x", "export.arxiv.org"),
        ("", ""),
    ],
)
def test_url_host_reads_the_parsed_hostname(url, host):
    assert url_host(url) == host


@pytest.mark.parametrize(
    "url",
    [
        "https://arxiv.org/abs/2401.00001",
        "https://export.arxiv.org/abs/2401.00001",
        "arxiv.org/abs/2401.00001",
    ],
)
def test_url_on_host_accepts_the_domain_and_its_subdomains(url):
    assert url_on_host(url, "arxiv.org")


@pytest.mark.parametrize(
    "url",
    [
        "https://arxiv.org.example.com/abs/2401.00001",
        "https://notarxiv.org/abs/2401.00001",
        "https://example.com/?next=https://arxiv.org/abs/2401.00001",
        "https://example.com/arxiv.org/abs/2401.00001",
    ],
)
def test_url_on_host_rejects_lookalike_hosts_and_mentions(url):
    assert not url_on_host(url, "arxiv.org")


def test_url_on_host_checks_the_path_prefix():
    assert url_on_host("https://huggingface.co/datasets/org/name", "huggingface.co", "/datasets/")
    assert not url_on_host("https://huggingface.co/org/model", "huggingface.co", "/datasets/")
    assert not url_on_host(
        "https://example.com/huggingface.co/datasets/org/name", "huggingface.co", "/datasets/"
    )


def test_exact_artifact_key_ignores_lookalike_arxiv_hosts():
    real = {"url": "https://arxiv.org/abs/2401.00001"}
    fake = {"url": "https://evilarxiv.org/abs/2401.00001"}
    assert exact_artifact_key(real) == "artifact:arxiv:2401.00001"
    assert exact_artifact_key(fake) != "artifact:arxiv:2401.00001"


def test_related_work_arxiv_id_ignores_urls_that_only_mention_arxiv():
    record = {"url": "https://example.com/?ref=arxiv.org/abs/2401.00001"}
    assert _arxiv_id(record, []) is None
    assert _arxiv_id({"url": "https://arxiv.org/abs/2401.00001"}, []) == "2401.00001"
    assert _arxiv_id({"url": "https://huggingface.co/papers/2401.00001"}, []) == "2401.00001"
