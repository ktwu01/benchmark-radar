"""GitHub repository addresses for records found on another source (#1462).

An author knows their work by its repository, so ``/records/github/owner/repo/``
is the address they try, even when the radar found the work through a paper
feed and gave it a page under that feed. An alias page at the repository
address sends them to the record's real page.

Aliases are built only from written pages and never enter search or the
sitemap: a synthetic GitHub record would show each paper twice in search and
inflate GitHub counts. Each alias is ``noindex`` with a canonical link to the
real page, so search engines still see one page per record.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any
from urllib.parse import urlsplit

from .record_pages import RECORDS_PATH, _esc, _shell, _slug_segment, canonical_url

# First path segments of github.com pages that are not repositories.
_NOT_OWNERS = frozenset(
    {
        "about",
        "apps",
        "collections",
        "contact",
        "customer-stories",
        "enterprise",
        "events",
        "explore",
        "features",
        "issues",
        "login",
        "marketplace",
        "new",
        "notifications",
        "orgs",
        "pricing",
        "pulls",
        "search",
        "security",
        "settings",
        "site",
        "sponsors",
        "topics",
        "trending",
        "users",
    }
)
_ROBOTS = '<meta name="robots" content="noindex">'


def github_repo(url: Any) -> str | None:
    """``owner/repo`` for a github.com URL inside a repository, else None."""
    if not isinstance(url, str):
        return None
    parts = urlsplit(url.strip())
    if parts.scheme not in {"http", "https"}:
        return None
    if (parts.hostname or "").lower() not in {"github.com", "www.github.com"}:
        return None
    segments = [segment for segment in parts.path.split("/") if segment]
    if len(segments) < 2 or segments[0].lower() in _NOT_OWNERS:
        return None
    owner, repo = segments[0], segments[1].removesuffix(".git")
    return f"{owner}/{repo}" if owner and repo else None


def _repos(item: dict[str, Any]) -> list[str]:
    urls = [item.get("url"), *(item.get("artifact_urls") or [])]
    return list(dict.fromkeys(repo for repo in map(github_repo, urls) if repo))


def alias_slug(repo: str) -> str:
    return "/".join(["github", *(_slug_segment(part) for part in repo.split("/"))])


def alias_targets(
    assigned: Iterable[tuple[str, dict[str, Any]]], taken: set[str]
) -> dict[str, list[tuple[str, dict[str, Any]]]]:
    """Alias slug -> the record pages that cite that repository.

    A slug already written as a page keeps that page, so a genuine GitHub
    record is never replaced. Records keep their ``assign_slugs`` order.
    """
    targets: dict[str, list[tuple[str, dict[str, Any]]]] = {}
    for slug, item in assigned:
        for repo in _repos(item):
            alias = alias_slug(repo)
            if alias in taken or alias.count("/") != 2:
                continue
            cited = targets.setdefault(alias, [])
            if all(existing != slug for existing, _ in cited):
                cited.append((slug, item))
    return targets


def _title(slug: str, item: dict[str, Any]) -> str:
    return str(item.get("title") or item.get("source_id") or slug)


def alias_html(alias: str, records: list[tuple[str, dict[str, Any]]]) -> str:
    """A redirect to the one record citing the repository, or a list of all."""
    repo = alias.removeprefix("github/")
    if len(records) == 1:
        slug, item = records[0]
        title = _title(slug, item)
        target = f"{RECORDS_PATH}{slug}/"
        canonical = canonical_url(slug)
        head = f'{_ROBOTS}\n<meta http-equiv="refresh" content="0; url={_esc(target)}">'
        body = (
            f'<div class="record-heading"><h1>{_esc(title)}</h1></div>'
            f'<p class="lede">Benchmark Radar lists {_esc(repo)} on '
            f'<a href="{_esc(target)}">this page</a>.</p>'
        )
        description = f"Benchmark Radar's record for {repo}."
        payload = {"@context": "https://schema.org", "@type": "WebPage", "url": canonical}
        return _shell(title, description, canonical, body, payload, head)
    title = f"{repo} on Benchmark Radar"
    description = f"{len(records)} Benchmark Radar records cite {repo}."
    items = "".join(
        f'<li><a href="{RECORDS_PATH}{_esc(slug)}/">{_esc(_title(slug, item))}</a></li>'
        for slug, item in records
    )
    body = (
        f'<div class="record-heading"><h1>{_esc(title)}</h1></div>'
        f'<p class="lede">{_esc(description)} Click one to see what we recorded and to fix '
        f'anything that is wrong.</p><ul class="links">{items}</ul>'
    )
    canonical = canonical_url(alias)
    payload = {"@context": "https://schema.org", "@type": "CollectionPage", "url": canonical}
    return _shell(title, description, canonical, body, payload, _ROBOTS)
