"""Static pages for discovery records: one URL per record that search can find.

A repository owner who hears about their record needs one address to check it
and one click to correct it. Search already holds every discovery record as
the newest sighting of each source record (`dashboard_search_index`), so the
pages cover exactly that population. A record that leaves the daily radar keeps
its page, because the population is the whole archive, not the latest day.

The Pages site is close to its 1 GB cap, and there are tens of thousands of
these pages, so each one carries a small header and no shared site footer. The
pages are generated and gitignored, never committed. A page never invents a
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

from .feed import SITE_URL
from .search_index import record_key
from .site_seo import SITEMAP_NAMESPACE
from .site_shell import website_reference

RECORDS_PATH = "/records/"
RECORDS_SITEMAP = "sitemap-records.xml"
REPORT_ISSUE_URL = "https://github.com/ktwu01/benchmark-radar/issues/new"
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
        parts = [hashlib.sha256(record_key(item).encode("utf-8")).hexdigest()[:12]]
    return "/".join([source, *parts])


def newest_per_record(observations: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """One row per source record: the newest sighting.

    Search keeps a row for each title or summary a record has carried, so one
    record can appear more than once there. A page shows the record as the
    radar last saw it.
    """
    newest: dict[str, dict[str, Any]] = {}
    for item in observations:
        key = record_key(item)
        rank = (str(item.get("snapshot_date") or ""), json.dumps(item, sort_keys=True, default=str))
        current = newest.get(key)
        if current is None or rank > (
            str(current.get("snapshot_date") or ""),
            json.dumps(current, sort_keys=True, default=str),
        ):
            newest[key] = item
    return list(newest.values())


def assign_slugs(observations: Iterable[dict[str, Any]]) -> list[tuple[str, dict[str, Any]]]:
    """Give every record a unique slug that stays the same as the archive grows.

    Lowercasing can make two ids share a slug. The record seen first keeps the
    readable slug, and later ones get a hash of their own record key. A record
    that arrives later therefore never takes an address that was already given out.
    """
    ordered = sorted(
        newest_per_record(observations),
        key=lambda item: (
            str(item.get("discovered_at") or item.get("snapshot_date") or ""),
            record_key(item),
        ),
    )
    taken: set[str] = set()
    assigned: list[tuple[str, dict[str, Any]]] = []
    for item in ordered:
        slug = base_slug(item)
        if slug in taken:
            digest = hashlib.sha256(record_key(item).encode("utf-8")).hexdigest()[:8]
            slug = f"{slug}-{digest}"
        taken.add(slug)
        assigned.append((slug, item))
    return assigned


def canonical_url(slug: str) -> str:
    return f"{SITE_URL}{RECORDS_PATH}{slug}/"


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
        facts.append(("Found by", _esc(item["source"])))
    authors = [str(name) for name in item.get("authors") or [] if name]
    if authors:
        facts.append(("Authors", _esc(", ".join(authors))))
    organizations = [str(name) for name in item.get("organizations") or [] if name]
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
            published += (
                f" (dated by deposition created; source publication_date was {source_value})"
                if source_value
                else " (dated by deposition created; no publication_date supplied)"
            )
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


def page_html(slug: str, item: dict[str, Any]) -> str:
    title = str(item.get("title") or item.get("source_id") or slug)
    summary = str(item.get("summary") or "").strip()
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
    jsonld = json.dumps(payload, ensure_ascii=False, sort_keys=True).replace("<", "\\u003c")
    lede = f'<p class="lede">{_esc(summary)}</p>' if summary else ""
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_esc(title)} · Benchmark Radar</title>
<meta name="description" content="{_esc(description)}">
<link rel="canonical" href="{canonical}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="Benchmark Radar">
<meta property="og:title" content="{_esc(title)}">
<meta property="og:description" content="{_esc(description)}">
<meta property="og:url" content="{canonical}">
<script type="application/ld+json">{jsonld}</script>
<link rel="stylesheet" href="/assets/record-page.css">
</head>
<body>
<header><a href="/">Benchmark Radar</a> · the open index of AI benchmarks</header>
<main>
<h1>{_esc(title)}</h1>
{lede}
<dl>{facts}</dl>
<section class="correct">
<strong>Is this record right?</strong>
If you made this work and something here is wrong or missing,
<a href="{_esc(_correction_url(slug, title))}">tell us what to fix</a>.
</section>
<p><a href="/">Explore every benchmark on Benchmark Radar</a></p>
</main>
</body>
</html>
"""


def _sitemap_xml(slugs: Sequence[tuple[str, str | None]]) -> ET.ElementTree:
    root = ET.Element(f"{{{SITEMAP_NAMESPACE}}}urlset")
    for slug, lastmod in slugs:
        url = ET.SubElement(root, f"{{{SITEMAP_NAMESPACE}}}url")
        ET.SubElement(url, f"{{{SITEMAP_NAMESPACE}}}loc").text = canonical_url(slug)
        if lastmod:
            ET.SubElement(url, f"{{{SITEMAP_NAMESPACE}}}lastmod").text = lastmod
    return ET.ElementTree(root)


def write_record_pages(observations: Iterable[dict[str, Any]], site_dir: Path) -> dict[str, Any]:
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
    if output_dir.exists():
        shutil.rmtree(output_dir)
    staging.rename(output_dir)

    sitemap = write_records_sitemap(
        sorted((slug, _day(item.get("snapshot_date"))) for slug, item in assigned), site_dir
    )
    return {"page_count": len(assigned), "output_dir": output_dir, "sitemap": sitemap}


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
