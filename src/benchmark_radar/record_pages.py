"""Static pages for discovery records: one URL per record that search can find.

A repository owner who hears about their record needs one address to check it
and one click to correct it. Search already holds every discovery record as
the newest sighting of each source record (`dashboard_search_index`), so the
pages cover exactly that population. A record that leaves the daily radar keeps
its page, because the population is the whole archive, not the latest day.

The Pages site is close to its 1 GB cap, and the site masthead and footer are
about 17 KB, so tens of thousands of copies would add hundreds of megabytes.
Each page instead loads them from one shared script (`/records/chrome.js`),
which the browser caches once. The pages are generated and gitignored, never
committed. A page never invents a
value: a missing field is left out, never shown as zero or an empty string.
"""

from __future__ import annotations

import hashlib
import html
import json
import re
import shutil
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any
from urllib.parse import urlencode, urlsplit
from xml.etree import ElementTree as ET

from .citation import RECORD_CITE_LEAD, citation_json_script, cite_box, record_sentence
from .describe import decode_entities, plain_summary
from .feed import SITE_URL
from .search_index import source_record_key
from .site_seo import SITEMAP_NAMESPACE
from .site_shell import website_reference

RECORDS_PATH = "/records/"
RECORDS_SITEMAP = "sitemap-records.xml"
REPORT_ISSUE_URL = "https://github.com/ktwu01/benchmark-radar/issues/new"
CHROME_SCRIPT = f"{RECORDS_PATH}chrome.js"
SITE_SOURCE_DIR = Path(__file__).resolve().parents[2] / "site"
# Below the 50,000-URL limit of one sitemap file.
SITEMAP_PART_SIZE = 40_000

# A path segment longer than this is cut and given a hash, so one very long
# source id (a feed URL, an OpenAIRE id) cannot make an unwieldy address.
_SEGMENT_LIMIT = 80
_DESCRIPTION_LIMIT = 160


def _esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def _slug_segment(value: str) -> str:
    text = re.sub(r"[^a-z0-9._-]+", "-", value.lower()).strip("-.")
    text = re.sub(r"-{2,}", "-", text)
    if len(text) > _SEGMENT_LIMIT:
        digest = hashlib.sha256(value.encode("utf-8")).hexdigest()[:8]
        text = f"{text[:_SEGMENT_LIMIT].rstrip('-.')}-{digest}"
    return text


def base_slug(item: dict[str, Any]) -> str:
    """Readable path below /records/: source, then the source's own id.

    A GitHub record becomes ``github/owner/repo``. The id keeps its slashes so
    the address matches what the owner already knows.
    """
    source = _slug_segment(str(item.get("source") or "")) or "record"
    raw_id = str(item.get("source_id") or item.get("observation_id") or item.get("url") or "")
    parts = [_slug_segment(part) for part in raw_id.split("/")]
    parts = [part for part in parts if part]
    if not parts:
        parts = [hashlib.sha256(source_record_key(item).encode("utf-8")).hexdigest()[:12]]
    return "/".join([source, *parts])


def newest_per_record(observations: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """One row per source record: the newest sighting.

    Search keeps a row for each title or summary a record has carried, so one
    record can appear more than once there. A page shows the record as the
    radar last saw it.
    """
    newest: dict[str, dict[str, Any]] = {}
    for item in observations:
        key = source_record_key(item)
        rank = (str(item.get("snapshot_date") or ""), json.dumps(item, sort_keys=True, default=str))
        current = newest.get(key)
        if current is None or rank > (
            str(current.get("snapshot_date") or ""),
            json.dumps(current, sort_keys=True, default=str),
        ):
            newest[key] = item
    return list(newest.values())


_RELEASE_SOURCE = "github release"


def _release_repo(item: dict[str, Any]) -> str | None:
    """``owner/repo`` of a GitHub Release record (``owner/repo@tag``), else None."""
    if str(item.get("source") or "").casefold() != _RELEASE_SOURCE:
        return None
    repo, separator, tag = str(item.get("source_id") or "").partition("@")
    return repo if separator and tag and "/" in repo else None


def _carried_release_tags(item: dict[str, Any], repo: str) -> list[str]:
    """Release tags a row carries only as links (#599).

    Ingest keeps one row per repository release batch, and the releases it
    folded in survive only as ``/releases/tag/<tag>`` entries in
    ``artifact_urls``: MTEB 2.18.17 to 2.18.19 are links on one row.
    """
    prefix = f"https://github.com/{repo}/releases/tag/".casefold()
    tags: list[str] = []
    for value in item.get("artifact_urls") or []:
        link = str(value or "")
        if link.casefold().startswith(prefix):
            tag = link[len(prefix) :].strip("/")
            if tag and "/" not in tag:
                tags.append(tag)
    return tags


_RELEASE_TAG_LINK = re.compile(
    r"https://github\.com/(?P<repo>[^/]+/[^/]+)/releases/tag/(?P<tag>[^/]+)/?", re.IGNORECASE
)


def _link_identity(link: str) -> str:
    """A link for comparison: a release link's repository is case-blind, as
    GitHub's is, but its tag is not (``v1.0`` and ``V1.0`` are two tags)."""
    match = _RELEASE_TAG_LINK.fullmatch(link)
    if match is None:
        return link
    return f"release:{match['repo'].casefold()}@{match['tag']}"


def fold_release_versions(
    rows: list[dict[str, Any]], legacy_slugs: dict[str, str] | None = None
) -> list[dict[str, Any]]:
    """One record per repository's releases instead of one per release (#599).

    Every tagged release of a repository arrives as its own GitHub Release
    record, so MTEB, which tags a release every few days, had about 80 record
    pages, one per version. The corpus already joins them to one repository
    (``corpus.exact_artifact_key`` drops the tag); this does the same for the
    pages. The newest release supplies the page's facts, every version stays
    listed with its date and release notes, and each version's old address is
    kept as a redirect through ``absorbed_source_ids``. Only the exact
    ``owner/repo`` before the ``@`` is compared, so no two repositories merge.

    A release a row carries only as a link is listed too, without a date, and
    the row's other links stay on the page. ``legacy_slugs`` maps each record
    key to the address it had before folding; a release whose address carried a
    collision hash (``v1.0+cpu`` beside ``v1.0-cpu``) keeps that exact address
    as a redirect through ``absorbed_slugs``, since its source id alone would
    rebuild only the shared readable slug.
    """
    groups: dict[str, list[dict[str, Any]]] = {}
    folded: list[dict[str, Any]] = []
    for row in rows:
        repo = _release_repo(row)
        if repo is None:
            folded.append(row)
        else:
            groups.setdefault(repo.casefold(), []).append(row)
    for releases in groups.values():
        releases.sort(
            key=lambda item: (
                str(item.get("published_at") or item.get("snapshot_date") or ""),
                str(item.get("snapshot_date") or ""),
                str(item.get("source_id") or ""),
            ),
            reverse=True,
        )
        newest = releases[0]
        repo = _release_repo(newest) or ""
        absorbed = {str(item["source_id"]) for item in releases}
        for item in releases:
            absorbed |= {str(value) for value in item.get("absorbed_source_ids") or []}
        versions: list[dict[str, Any]] = []
        # Tags compare exactly: GitHub tag names are case-sensitive.
        seen_tags = {str(item["source_id"]).partition("@")[2] for item in releases}
        for item in releases:
            versions.append(
                {
                    "tag": str(item["source_id"]).partition("@")[2],
                    "published_at": item.get("published_at"),
                    "url": item.get("url"),
                }
            )
            for tag in _carried_release_tags(item, repo):
                if tag in seen_tags:
                    continue
                seen_tags.add(tag)
                # Ingest kept no date for a release it folded into a link.
                versions.append(
                    {
                        "tag": tag,
                        "published_at": None,
                        "url": f"https://github.com/{repo}/releases/tag/{tag}",
                    }
                )
        release_links = {_link_identity(str(version["url"])) for version in versions}
        related: list[str] = []
        for item in releases:
            for value in item.get("artifact_urls") or []:
                link = str(value or "")
                if link and _link_identity(link) not in release_links and link not in related:
                    related.append(link)
        old_slugs = sorted(
            {
                (legacy_slugs[key], str(item["source_id"]))
                for item in releases
                if legacy_slugs and (key := source_record_key(item)) in legacy_slugs
            }
        )
        folded.append(
            {
                **newest,
                "source_id": repo,
                "title": f"{repo} releases",
                # One release's notes describe that release, not the project.
                "summary": (
                    f"Every release of {repo} that Benchmark Radar has seen, newest first. "
                    f"The newest is {str(newest['source_id']).partition('@')[2]}."
                ),
                "url": f"https://github.com/{repo}/releases",
                # The earliest sighting, so the page's slug order stays fixed
                # as later releases arrive.
                "discovered_at": min(
                    str(item.get("discovered_at") or item.get("snapshot_date") or "")
                    for item in releases
                ),
                "release_versions": versions,
                "artifact_urls": related,
                "absorbed_source_ids": sorted(absorbed),
                "absorbed_slugs": [list(pair) for pair in old_slugs],
                "folded_record_keys": [source_record_key(item) for item in releases],
            }
        )
    return folded


def assign_slugs(observations: Iterable[dict[str, Any]]) -> list[tuple[str, dict[str, Any]]]:
    """Give every record a unique slug that stays the same as the archive grows.

    Lowercasing can make two ids share a slug. The record seen first keeps the
    readable slug, and later ones get a hash of their own record key. A record
    that arrives later therefore never takes an address that was already given out.
    """
    rows = newest_per_record(observations)
    # The addresses records had before a repository's releases were folded
    # into one page (#599), so each release's exact old address redirects.
    legacy = {source_record_key(item): slug for slug, item in _assign_slugs(rows)}
    return _assign_slugs(fold_release_versions(rows, legacy))


def _assign_slugs(rows: Iterable[dict[str, Any]]) -> list[tuple[str, dict[str, Any]]]:
    ordered = sorted(
        rows,
        key=lambda item: (
            str(item.get("discovered_at") or item.get("snapshot_date") or ""),
            source_record_key(item),
        ),
    )
    taken: set[str] = set()
    assigned: list[tuple[str, dict[str, Any]]] = []
    for item in ordered:
        slug = base_slug(item)
        if slug in taken:
            digest = hashlib.sha256(source_record_key(item).encode("utf-8")).hexdigest()[:8]
            slug = f"{slug}-{digest}"
        taken.add(slug)
        assigned.append((slug, item))
    return assigned


def canonical_url(slug: str) -> str:
    return f"{SITE_URL}{RECORDS_PATH}{slug}/" if slug else f"{SITE_URL}{RECORDS_PATH}"


def _http_url(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    return value if urlsplit(value).scheme in {"http", "https"} else None


def _number(value: Any) -> str:
    number = float(value)
    return f"{int(number):,}" if number.is_integer() else f"{number:,.2f}"


def _day(value: Any) -> str | None:
    text = str(value or "")
    return text[:10] if re.fullmatch(r"\d{4}-\d{2}-\d{2}.*", text) else None


def _facts(item: dict[str, Any]) -> list[tuple[str, str]]:
    """(label, already-escaped HTML) pairs, only for fields the record has."""
    facts: list[tuple[str, str]] = []
    url = _http_url(item.get("url"))
    if url:
        facts.append(("Link", f'<a href="{_esc(url)}" rel="nofollow">{_esc(url)}</a>'))
    if item.get("source"):
        facts.append(("Found on", _esc(item["source"])))
    # Names decoded as the card's compactNames decodes them (#1626).
    authors = [decode_entities(name).strip() for name in item.get("authors") or [] if name]
    authors = [name for name in authors if name]
    if authors:
        facts.append(("Authors", _esc(", ".join(authors))))
    organizations = [
        decode_entities(name).strip() for name in item.get("organizations") or [] if name
    ]
    organizations = [name for name in organizations if name]
    if organizations:
        facts.append(("Organizations", _esc(", ".join(organizations))))
    categories = [str(name) for name in item.get("categories") or [] if name]
    if categories:
        facts.append(("Categories", _esc(", ".join(categories))))
    published = _day(item.get("published_at"))
    if published:
        # Same wording as publishedDateNote in app.js: a deposit's creation
        # date is not the date the work was published.
        if item.get("published_basis") == "created":
            source_value = item.get("published_source_value")
            if source_value:
                published += (
                    f" (dated by deposition created; source publication_date was {source_value})"
                )
            elif item.get("published_basis_inferred"):
                # A sighting committed before #1151: the basis is read from
                # the date itself, and the depositor's value was not stored.
                published += " (dated by deposition created; source publication_date not recorded)"
            else:
                published += " (dated by deposition created; no publication_date supplied)"
        elif item.get("published_basis") == "activity":
            source_value = item.get("published_source_value")
            published += (
                f" (dated by latest activity; source date was {source_value})"
                if source_value
                else " (dated by latest activity; no publication date supplied)"
            )
        elif item.get("published_basis") == "month":
            published += f" (month only; source date was {item.get('published_source_value')})"
        facts.append(("Published", _esc(published)))
    seen = _day(item.get("snapshot_date"))
    if seen:
        facts.append(("Last seen by the radar", seen))
    for name, value in sorted((item.get("metrics") or {}).items()):
        if isinstance(value, int | float):
            facts.append((str(name).replace("_", " ").capitalize(), _number(value)))
    score = item.get("total_score")
    if isinstance(score, int | float):
        top = item.get("score_max")
        out_of = f" / {_number(top)}" if isinstance(top, int | float) else ""
        facts.append(
            ("Radar score", f'{_number(score)}{out_of} (<a href="/rubric/">how it is scored</a>)')
        )
    reasons = [str(reason) for reason in item.get("rationale") or [] if reason]
    if reasons:
        facts.append(("Why it scored so", "; ".join(_esc(reason) for reason in reasons)))
    other_links = [
        link
        for link in (_http_url(value) for value in item.get("artifact_urls") or [])
        if link and link != url
    ]
    if other_links:
        facts.append(
            (
                "Related links",
                "<br>".join(
                    f'<a href="{_esc(link)}" rel="nofollow">{_esc(link)}</a>'
                    for link in other_links
                ),
            )
        )
    # Links the record's author asked to add (#1465), under their own labels.
    author_links = [
        (str(link.get("label") or ""), _http_url(link.get("url")))
        for link in item.get("author_links") or []
    ]
    author_links = [(text, link) for text, link in author_links if text and link]
    if author_links:
        facts.append(
            (
                "Links from the author",
                "<br>".join(
                    f'<a href="{_esc(link)}" rel="nofollow">{_esc(text)}</a>'
                    for text, link in author_links
                ),
            )
        )
    # Licences the record's author gave, one per file or subset (#1464).
    licences = [
        (str(entry.get("applies_to") or ""), str(entry.get("license") or ""), entry.get("note"))
        for entry in item.get("author_licenses") or []
    ]
    licences = [(where, name, note) for where, name, note in licences if where and name]
    if licences:
        lines = [
            f"{_esc(where)}: {_esc(name)}" + (f" ({_esc(note)})" if note else "")
            for where, name, note in licences
        ]
        terms = _http_url(item.get("author_licenses_source"))
        if terms:
            lines.append(
                f'<a href="{_esc(terms)}" rel="nofollow">Licence terms from the author</a>'
            )
        facts.append(("Data licences", "<br>".join(lines)))
    if item.get("title_corrected"):
        facts.append(("Title", "Corrected at the author's request"))
    if item.get("authors_corrected"):
        facts.append(("Author list", "Given by the authors"))
    if item.get("summary_corrected"):
        facts.append(("Description", "Corrected at the author's request"))
    return facts


def _clip(text: str) -> str:
    text = " ".join(text.split())
    if len(text) <= _DESCRIPTION_LIMIT:
        return text
    return text[: _DESCRIPTION_LIMIT - 1].rsplit(" ", 1)[0] + "…"


def _correction_url(slug: str, title: str) -> str:
    query = urlencode(
        {
            "template": "report.yml",
            "title": f"Record correction: {title}",
            "where": canonical_url(slug),
        }
    )
    return f"{REPORT_ISSUE_URL}?{query}"


def _record_cite_box(title: str, canonical: str, snapshot: str | None) -> str:
    """Cite this record (#1548). The BibTeX and APA come from /records/chrome.js."""
    return cite_box(
        RECORD_CITE_LEAD,
        snapshot,
        heading="Cite this record:",
        sentence=record_sentence(title, canonical, snapshot),
    )


def _versions_html(item: dict[str, Any]) -> str:
    """Every release a folded repository page stands for, newest first (#599)."""
    versions = item.get("release_versions") or []
    if not versions:
        return ""
    rows = []
    for version in versions:
        tag = _esc(version.get("tag") or "")
        link = _http_url(version.get("url"))
        name = f'<a href="{_esc(link)}" rel="nofollow">{tag}</a>' if link else tag
        day = _day(version.get("published_at"))
        rows.append(f"<li>{name}" + (f" ({day})" if day else "") + "</li>")
    count = len(versions)
    noun = "release" if count == 1 else "releases"
    return (
        f'<section class="versions"><h2>{count:,} {noun} seen by the radar</h2>'
        f'<ul class="links">{"".join(rows)}</ul></section>\n'
    )


def page_html(slug: str, item: dict[str, Any]) -> str:
    # Decoded as the browser decodes the same record's card (#1626).
    title = decode_entities(item.get("title") or item.get("source_id") or slug)
    summary = plain_summary(item.get("summary"))
    source = str(item.get("source") or "a discovery source")
    description = _clip(summary or f"{title}, found by {source}. Indexed by Benchmark Radar.")
    canonical = canonical_url(slug)
    facts = "".join(f"<dt>{_esc(label)}</dt><dd>{value}</dd>" for label, value in _facts(item))
    payload = {
        "@context": "https://schema.org",
        "@type": "WebPage",
        "@id": canonical,
        "name": title,
        "url": canonical,
        "description": description,
        "isPartOf": website_reference(),
    }
    target = _http_url(item.get("url"))
    if target:
        payload["about"] = {"@type": "CreativeWork", "name": title, "url": target}
    lede = f'<p class="lede">{_esc(summary)}</p>' if summary else ""
    source_slug = slug.split("/", 1)[0]
    body = f"""<div class="record-heading"><h1>{_esc(title)}</h1></div>
{lede}
<dl>{facts}</dl>
{_versions_html(item)}{_record_cite_box(title, canonical, _day(item.get("snapshot_date")))}
<section class="correct">
<strong>Is this record right?</strong>
If you made this work and something here is wrong or missing,
<a href="{_esc(_correction_url(slug, title))}">tell us what to fix</a>.
</section>
<p><a href="{RECORDS_PATH}{source_slug}/">More records found on {_esc(source)}</a></p>"""
    return _shell(title, description, canonical, body, payload)


def _shell(
    title: str,
    description: str,
    canonical: str,
    body: str,
    payload: dict[str, Any],
    extra_head: str = "",
) -> str:
    """The page frame every record page shares, styled like the rest of the site."""
    jsonld = json.dumps(payload, ensure_ascii=False, sort_keys=True).replace("<", "\\u003c")
    extra = f"\n{extra_head}" if extra_head else ""
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_esc(title)} · Benchmark Radar</title>
<meta name="description" content="{_esc(description)}">
<link rel="canonical" href="{canonical}">{extra}
<meta property="og:type" content="website">
<meta property="og:site_name" content="Benchmark Radar">
<meta property="og:title" content="{_esc(title)}">
<meta property="og:description" content="{_esc(description)}">
<meta property="og:url" content="{canonical}">
<script type="application/ld+json">{jsonld}</script>
<link rel="stylesheet" href="/assets/record-page.css">
<link rel="stylesheet" href="/assets/styles.css">
<link rel="stylesheet" href="/assets/design-system.css">
</head>
<body class="record-page">
<script src="{CHROME_SCRIPT}"></script>
<main id="main-content" tabindex="-1">
{body}
</main>
</body>
</html>
"""


def chrome_script(site_source_dir: Path) -> str:
    """JavaScript that puts the site masthead and footer on a record page.

    Built from the same `site/index.html` chrome the benchmark and blog pages
    use, with the zh translations they bake in, so the header matches theirs.
    It runs at the top of <body>, so the masthead appears before the content.
    """
    from .blog_shell import chrome_i18n_table, extract_site_chrome

    chrome = extract_site_chrome(
        (site_source_dir / "index.html").read_text(encoding="utf-8"), active_path="/"
    )
    translations = chrome_i18n_table(
        chrome, (site_source_dir / "assets/app.js").read_text(encoding="utf-8")
    )
    header = (
        '<a class="skip-link" href="#main-content">Skip to content</a>'
        + chrome.header
        + '<script id="chrome-i18n" type="application/json">'
        + json.dumps(translations, ensure_ascii=False).replace("<", "\\u003c")
        + "</script>"
        # Once here rather than on each of the tens of thousands of pages.
        + citation_json_script()
    )

    def literal(value: str) -> str:
        return json.dumps(value, ensure_ascii=False).replace("</", "<\\/")

    return f"""// Generated by record_pages.py. Shared by every /records/ page.
(() => {{
  document.body.insertAdjacentHTML("afterbegin", {literal(header)});
  const finish = () => {{
    document.body.insertAdjacentHTML("beforeend", {literal(chrome.footer)});
    for (const src of ["/assets/clarity.js", "/assets/blog.js"]) {{
      const script = document.createElement("script");
      script.src = src;
      script.async = false;
      document.body.appendChild(script);
    }}
  }};
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", finish);
  else finish();
}})();
"""


def _listing_html(
    slug: str, title: str, description: str, intro: str, links: list[tuple[str, str]]
) -> str:
    canonical = canonical_url(slug)
    items = "".join(f'<li><a href="{_esc(url)}">{_esc(text)}</a></li>' for text, url in links)
    body = (
        f'<div class="record-heading"><h1>{_esc(title)}</h1></div>'
        f'<p class="lede">{intro}</p><ul class="links">{items}</ul>'
    )
    payload = {
        "@context": "https://schema.org",
        "@type": "CollectionPage",
        "@id": canonical,
        "name": title,
        "url": canonical,
        "description": description,
        "isPartOf": website_reference(),
    }
    return _shell(title, description, canonical, body, payload)


def _directory_pages(assigned: list[tuple[str, dict[str, Any]]]) -> list[tuple[str, str]]:
    """(slug, html) for /records/ and one listing per source."""
    by_source: dict[str, list[tuple[str, str]]] = {}
    names: dict[str, str] = {}
    for slug, item in assigned:
        source_slug = slug.split("/", 1)[0]
        names.setdefault(source_slug, str(item.get("source") or source_slug))
        title = decode_entities(item.get("title") or item.get("source_id") or slug)
        by_source.setdefault(source_slug, []).append((title, f"{RECORDS_PATH}{slug}/"))
    pages: list[tuple[str, str]] = []
    sources = sorted(by_source, key=lambda key: (-len(by_source[key]), key))
    total = f"{len(assigned):,}"
    pages.append(
        (
            "",
            _listing_html(
                "",
                "Everything Benchmark Radar has found",
                f"{total} AI benchmark papers, code repositories and datasets, "
                "grouped by the website they were found on.",
                f"Every day Benchmark Radar looks for new AI benchmarks: papers, code and "
                f"datasets. So far it has found {total}. Pick a website to see what was "
                "found there. Each item has its own page.",
                [
                    (f"{names[key]} ({len(by_source[key]):,})", f"{RECORDS_PATH}{key}/")
                    for key in sources
                ],
            ),
        )
    )
    for key in sources:
        links = sorted(by_source[key], key=lambda link: (link[0].lower(), link[1]))
        count = _count(len(links), key)
        pages.append(
            (
                key,
                _listing_html(
                    key,
                    f"Found on {names[key]}",
                    f"{count} Benchmark Radar found on {names[key]}.",
                    f"Benchmark Radar found these {count} on {_esc(names[key])}. Click one "
                    "to see what we recorded about it. "
                    f'<a href="{RECORDS_PATH}">See the other websites we check</a>',
                    links,
                ),
            )
        )
    pages.extend(_prefix_pages(assigned, names))
    return pages


# Sources whose items are projects someone published, so "project" reads
# better than the generic "item".
_PROJECT_SOURCES = frozenset(
    {"github", "github-release", "github-organization", "hugging-face", "kaggle-dataset"}
)


def _count(number: int, source_slug: str) -> str:
    noun = "project" if source_slug in _PROJECT_SOURCES else "item"
    return f"{number:,} {noun}" + ("" if number == 1 else "s")


def _prefix_pages(
    assigned: list[tuple[str, dict[str, Any]]], names: dict[str, str]
) -> list[tuple[str, str]]:
    """(slug, html) for each level between a source and its items.

    A reader who trims ``/records/github/owner/repo/`` to ``/records/github/owner/``
    gets everything found under that owner instead of a 404. A level that is
    itself a record keeps its record page.
    """
    record_slugs = {slug for slug, _ in assigned}
    under: dict[str, list[tuple[str, str]]] = {}
    shown: dict[str, str] = {}
    for slug, item in assigned:
        parts = slug.split("/")
        title = decode_entities(item.get("title") or item.get("source_id") or slug)
        source_id = str(item.get("source_id") or "")
        id_parts = [part for part in source_id.split("/") if part]
        feed_name, separator, _ = source_id.partition(":")
        for depth in range(2, len(parts)):
            prefix = "/".join(parts[:depth])
            if prefix in record_slugs:
                continue
            under.setdefault(prefix, []).append((title, f"{RECORDS_PATH}{slug}/"))
            # The owner as the source writes it ("STU-4202626"), not the
            # lowercased path segment.
            if parts[0] == "first-party-feed" and separator and feed_name:
                shown.setdefault(prefix, feed_name)
            elif len(id_parts) == len(parts) - 1:
                shown.setdefault(prefix, "/".join(id_parts[: depth - 1]))
    pages: list[tuple[str, str]] = []
    for prefix in sorted(under):
        source_slug, _, rest = prefix.partition("/")
        source = names.get(source_slug, source_slug)
        owner = shown.get(prefix, rest)
        links = sorted(under[prefix], key=lambda link: (link[0].lower(), link[1]))
        count = _count(len(links), source_slug)
        which = "it" if len(links) == 1 else "one"
        doi_prefix, slash, _ = owner.partition("/")
        if source_slug in {"crossref", "datacite"} and re.fullmatch(r"10\.\d+", doi_prefix):
            doi_start = "DOIs starting with" if slash else "DOI prefix"
            title = f"{source} items with {doi_start} {owner}"
            found = (
                f"Benchmark Radar found {count} on {_esc(source)} whose DOI starts with "
                f"{_esc(owner)}."
            )
        else:
            title = f"{owner} on {source}"
            found = f"Benchmark Radar found {count} from {_esc(owner)} on {_esc(source)}."
        pages.append(
            (
                prefix,
                _listing_html(
                    prefix,
                    title,
                    html.unescape(found),
                    f"{found} Click {which} to see what we recorded and to fix anything "
                    f'that is wrong. <a href="{RECORDS_PATH}{source_slug}/">See everything '
                    f"found on {_esc(source)}</a>",
                    links,
                ),
            )
        )
    return pages


def _sitemap_xml(slugs: Sequence[tuple[str, str | None]]) -> ET.ElementTree:
    root = ET.Element(f"{{{SITEMAP_NAMESPACE}}}urlset")
    for slug, lastmod in slugs:
        url = ET.SubElement(root, f"{{{SITEMAP_NAMESPACE}}}url")
        ET.SubElement(url, f"{{{SITEMAP_NAMESPACE}}}loc").text = canonical_url(slug)
        if lastmod:
            ET.SubElement(url, f"{{{SITEMAP_NAMESPACE}}}lastmod").text = lastmod
    return ET.ElementTree(root)


def write_record_pages(
    observations: Iterable[dict[str, Any]],
    site_dir: Path,
    site_source_dir: Path = SITE_SOURCE_DIR,
) -> dict[str, Any]:
    """Write every record page and their sitemap, replacing the old pages at once.

    An empty population (a fresh history) writes nothing, so an empty build
    never wipes the published pages.
    """
    assigned = assign_slugs(observations)
    if not assigned:
        return {"page_count": 0, "output_dir": None, "sitemap": None}
    output_dir = site_dir / RECORDS_PATH.strip("/")
    staging = output_dir.with_name(output_dir.name + ".staging")
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    for slug, item in assigned:
        page_dir = staging / slug
        page_dir.mkdir(parents=True, exist_ok=True)
        (page_dir / "index.html").write_text(page_html(slug, item), encoding="utf-8")
    directories = _directory_pages(assigned)
    for slug, page in directories:
        page_dir = staging / slug
        page_dir.mkdir(parents=True, exist_ok=True)
        (page_dir / "index.html").write_text(page, encoding="utf-8")
    # Imported here because record_aliases builds on this module's page frame.
    from .record_aliases import absorbed_targets, alias_html, alias_targets

    written = {slug for slug, _ in assigned} | dict(directories).keys()
    aliases = alias_targets(assigned, written)
    for alias, records in aliases.items():
        page_dir = staging / alias
        page_dir.mkdir(parents=True, exist_ok=True)
        (page_dir / "index.html").write_text(alias_html(alias, records), encoding="utf-8")
    absorbed = absorbed_targets(assigned, written | aliases.keys())
    for alias, (label, records) in absorbed.items():
        page_dir = staging / alias
        page_dir.mkdir(parents=True, exist_ok=True)
        (page_dir / "index.html").write_text(
            alias_html(alias, records, label=label), encoding="utf-8"
        )
    (staging / CHROME_SCRIPT.removeprefix(RECORDS_PATH)).write_text(
        chrome_script(site_source_dir), encoding="utf-8"
    )
    if output_dir.exists():
        shutil.rmtree(output_dir)
    staging.rename(output_dir)

    sitemap = write_records_sitemap(
        sorted(
            [(slug, None) for slug, _ in directories]
            + [(slug, _day(item.get("snapshot_date"))) for slug, item in assigned]
        ),
        site_dir,
    )
    return {
        "page_count": len(assigned),
        "alias_count": len(aliases) + len(absorbed),
        "output_dir": output_dir,
        "sitemap": sitemap,
    }


def write_records_sitemap(entries: Sequence[tuple[str, str | None]], site_dir: Path) -> Path:
    """Write a sitemap index that robots.txt names, and one part file per chunk.

    A sitemap file may list at most 50,000 URLs, and the archive grows every
    day, so the records are split into parts from the start.
    """
    for old in site_dir.glob("sitemap-records-*.xml"):
        old.unlink()
    index = ET.Element(f"{{{SITEMAP_NAMESPACE}}}sitemapindex")
    for number, start in enumerate(range(0, len(entries), SITEMAP_PART_SIZE), start=1):
        name = f"sitemap-records-{number}.xml"
        part = _sitemap_xml(entries[start : start + SITEMAP_PART_SIZE])
        ET.indent(part, space="  ")
        part.write(site_dir / name, encoding="utf-8", xml_declaration=True)
        node = ET.SubElement(index, f"{{{SITEMAP_NAMESPACE}}}sitemap")
        ET.SubElement(node, f"{{{SITEMAP_NAMESPACE}}}loc").text = f"{SITE_URL}/{name}"
    tree = ET.ElementTree(index)
    ET.indent(tree, space="  ")
    path = site_dir / RECORDS_SITEMAP
    tree.write(path, encoding="utf-8", xml_declaration=True)
    return path
