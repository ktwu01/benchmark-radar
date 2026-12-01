"""Classify a URL by its parsed host rather than by substring.

A substring test such as ``"arxiv.org" in url`` also accepts
``https://arxiv.org.example.com/`` or ``https://example.com/?next=arxiv.org``,
which labels an unrelated link as a paper, repository, or dataset.
"""

from __future__ import annotations

from urllib.parse import SplitResult, urlsplit


def _split(url: str) -> SplitResult:
    # Scheme-less values such as ``arxiv.org/abs/2401.00001`` parse as a path,
    # so read them again as a network location.
    text = str(url or "").strip()
    parsed = urlsplit(text)
    if not parsed.netloc and not parsed.scheme:
        parsed = urlsplit(f"//{text}")
    return parsed


def url_host(url: str) -> str:
    """Return the lowercased hostname without a leading ``www.``."""
    return (_split(url).hostname or "").removeprefix("www.")


def url_on_host(url: str, domain: str, path_prefix: str = "") -> bool:
    """Return whether ``url`` is on ``domain`` or one of its subdomains.

    ``path_prefix`` also requires the path to start with that prefix, for
    example ``/datasets/`` on ``huggingface.co``.
    """
    parsed = _split(url)
    host = (parsed.hostname or "").removeprefix("www.")
    if host != domain and not host.endswith(f".{domain}"):
        return False
    return parsed.path.startswith(path_prefix)
