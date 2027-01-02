"""Static per-benchmark pages: one crawlable URL per benchmark (issue #424).

The dashboard provides collection-level views, while each catalog benchmark
still needs its own crawlable URL. Each per-benchmark shard already answers the
reader's questions about one benchmark, but only as JSON consumed by
JavaScript. This module renders that same evidence as plain HTML, one page per
slug, readable with JavaScript disabled. Every benchmark gets its own title,
description, and structured data. Each page is its own canonical URL and is
listed in the sitemap, except where several sources' pages are one reviewed
benchmark: those name one primary page as canonical and only it is listed
(#1105). A page with nothing of its own (no description, paper, code, or
score) is built, served, and linked like any other, but asks search engines
not to index it and stays out of the sitemap until it gains one (#1910).

The pages derive from the shards exactly as the shards derive from the crawl
CSVs, so they are generated and gitignored, never committed. The build calls
this right after `normalize-catalog` writes the shards, and the sitemap build
scans the same shard directory for the URLs to list. A page never invents
values: missing fields are omitted from the HTML, never shown as a zero, an
empty string, or the literal word for a missing value. Scores stay partitioned
by the source that reported them, the same rule the shards enforce in JSON.
"""

from __future__ import annotations

import html
import json
import re
import shutil
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .bfe import (
    BFE_PAPER_URL,
    BFE_PATH,
    LABELLER_DISPLAY,
    LABELS_PATH,
    LEVEL_NAMES,
    UNCLASSIFIED,
    labels_by_record,
)
from .cards import benchmark_card_url
from .catalog import slugify
from .catalog_related import NON_TOPICAL_CATEGORIES as _NON_TOPICAL_CATEGORIES
from .catalog_related import RELATED_LIMIT as _RELATED_LIMIT
from .catalog_related import (
    RelatedIndex,
    build_related_index,
    related_for_record,
    relation_label,
    topical_categories,
)
from .catalog_related import http_url as _http_url
from .catalog_slugs import legacy_benchmark_slugs
from .citation import RECORD_CITE_LEAD, citation_json_script, cite_box, record_sentence
from .feed import SITE_URL
from .site_links import resource_link
from .site_shell import (
    SHARE_CARD_META,
    SOURCE_LABELS,
    artifact_origin,
    share_card_meta,
    website_reference,
)

DEFAULT_SHARD_DIR = Path("site/data/benchmarks")
DEFAULT_PAGES_DIR = Path("site/benchmarks")
SITE_SOURCE_DIR = Path(__file__).resolve().parents[2] / "site"
SWE_GUIDE_PATH = "/guides/swe/"

# Lowercase, digits, and the two separators the shard writers use. Nothing
# else has ever appeared in a slug, and nothing else is safe in a URL.
_SAFE_SLUG = re.compile(r"[a-z0-9][a-z0-9_-]*")


def benchmark_page_path(slug: Any) -> str | None:
    """The path of `slug`'s benchmark page, or None when no page is written for it.

    For views that link to benchmark pages (#1109): a page exists only for a
    slug this module accepts, so a link is never made to one it would refuse.
    """
    if isinstance(slug, str) and _SAFE_SLUG.fullmatch(slug):
        return f"/benchmarks/{slug}/"
    return None


_DESCRIPTION_LIMIT = 160

# A reader looking for a benchmark rarely searches the catalog's name for it.
# They search the benchmark plus the artifact they need: "GPQA paper", "SWE-bench
# dataset", "OSWorld results". These are the artifact kinds the records carry,
# in the order a title lists them, with the words those searches actually use.
_ARTIFACT_ORDER = ("paper", "repo", "dataset", "website")
_ARTIFACT_LABELS = {
    "paper": "Paper",
    "repo": "Code",
    "dataset": "Dataset",
    "website": "Website",
}
# A website link is a real artifact but not a search intent of its own, so it is
# listed on the page and left out of the title.
_TITLE_FACETS = ("paper", "repo", "dataset")
_DOCUMENT_LIMIT = 12
# 95% of the records that carry authors list 16 or fewer; the longest lists 379.
# Past the limit the fact names how many more the paper lists (#1108).
_AUTHOR_LIMIT = 16

_DIR_DESCRIPTION = (
    "Every benchmark in the Benchmark Radar catalog, each with its own page "
    "covering what it tests, who published it, and which scores are on record."
)

_BENCH_CSS = """\
:root { color-scheme: light; --ink: #15242a; --muted: #5f7078; --line: #bdc9ce; }
body { margin: 0; font-family: Avenir Next, Avenir, Segoe UI, sans-serif;
  color: var(--ink); line-height: 1.55; }
main { max-width: 900px; margin: 0 auto; padding: 1.5rem 1rem; }
h1 { font-size: 2rem; margin: 0.25rem 0 0.5rem; }
.lede { color: var(--muted); font-size: 1.05rem; }
dl { display: grid; grid-template-columns: max-content 1fr; gap: 0.4rem 1rem;
  margin: 1.5rem 0; }
dt { font-weight: 600; }
table { width: 100%; border-collapse: collapse; margin: 0.75rem 0 1.5rem;
  font-size: 0.95rem; }
th, td { text-align: left; padding: 0.4rem 0.5rem; border-bottom: 1px solid var(--line); }
th { font-size: 0.8rem; text-transform: uppercase; letter-spacing: 0.05em;
  color: var(--muted); }
.caveat { color: var(--muted); font-size: 0.9rem; }
.record-status { margin: 0.25rem 0 0.5rem; font-size: 0.9rem; color: var(--muted); }
.record-status-badge { display: inline-block; margin-right: 0.4rem; padding: 0.1rem 0.6rem;
  border: 1px solid var(--line); border-radius: 999px; color: var(--ink); }
h2 { font-size: 1.25rem; margin: 2rem 0 0.5rem; }
h3 { font-size: 1rem; margin: 1.25rem 0 0.25rem; }
ul.links { list-style: none; padding: 0; }
ul.links li { padding: 0.3rem 0; border-bottom: 1px solid var(--line); word-break: break-word; }
.artifact-kind { display: inline-block; min-width: 5rem; font-weight: 600; }
"""

_DIR_CSS = """\
:root { color-scheme: light; --ink: #15242a; --line: #bdc9ce; }
body { margin: 0; font-family: Avenir Next, Avenir, Segoe UI, sans-serif;
  color: var(--ink); line-height: 1.55; }
main { max-width: 900px; margin: 0 auto; padding: 1.5rem 1rem; }
main > ul { columns: 3; gap: 0.5rem 2rem; padding: 0; list-style: none; }
main > ul > li { break-inside: avoid; margin: 0.2rem 0; }
@media (max-width: 700px) { main > ul { columns: 1; } }
"""


def _esc(value: str) -> str:
    return html.escape(value, quote=True)


def _text(record: dict[str, Any], key: str) -> str | None:
    value = record.get(key)
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


# The same role labels the dynamic site prints (`publisherRoleLabel` in
# site/assets/app.js). OpenCompass `publishOrg` names whoever published the hub
# card, which is frequently not the benchmark's creator, so a hub publisher is
# never written as "published by".
_PUBLISHER_ROLE_LABELS = {
    "hub_publisher": "published the hub card",
    "paper_org": "organization behind the paper",
    "maintainer": "maintainer",
}


def _publisher(record: dict[str, Any]) -> tuple[str, str | None] | None:
    """The publisher's name and role, whether stored as an object or a string.

    Shards store the publisher as {"name", "role", "locator"}; a plain string
    is accepted too so a hand-built record still says who published it.
    """
    raw_publisher = record.get("publisher")
    if isinstance(raw_publisher, dict):
        name = _text(raw_publisher, "name")
        role = raw_publisher.get("role")
        return (name, role if isinstance(role, str) else None) if name else None
    name = _text(record, "publisher")
    return (name, None) if name else None


def _publisher_name(record: dict[str, Any]) -> str | None:
    publisher = _publisher(record)
    return publisher[0] if publisher else None


def _creator_publisher(record: dict[str, Any]) -> str | None:
    """The publisher only when it can be read as who published the benchmark."""
    publisher = _publisher(record)
    if not publisher or publisher[1] == "hub_publisher":
        return None
    return publisher[0]


def _publisher_fact(record: dict[str, Any]) -> str | None:
    """`name (role)`, as the dynamic site shows it, so attribution never overstates."""
    publisher = _publisher(record)
    if not publisher:
        return None
    name, role = publisher
    label = _PUBLISHER_ROLE_LABELS.get(role, role) if role else None
    return f"{name} ({label})" if label else name


@dataclass(frozen=True)
class CatalogContext:
    """What one page can only know by looking at the whole catalog.

    A page cannot link to its neighbours without knowing who they are, which
    is the internal linking that lets a crawler reach a benchmark nobody links
    to from outside. (Titles no longer carry the source for a shared name:
    #1101 keeps the importer on the page instead; `primary_by_slug` points the
    pages of one reviewed benchmark at one canonical page, #1105.)
    """

    related_index: RelatedIndex = field(default_factory=RelatedIndex)
    categories_by_slug: dict[str, list[str]] = field(default_factory=dict)
    # BFE 1.0 labels keyed by exact record key (bfe.labels_by_record).
    bfe_labels: dict[str, dict[str, Any]] = field(default_factory=dict)
    # Every page of a consolidated `equivalent` group -> its group's primary page.
    primary_by_slug: dict[str, str] = field(default_factory=dict)
    # Primary slugs that have a /saturation/<slug>/ page (#635).
    saturation_slugs: frozenset[str] = frozenset()


def _source_label(record: dict[str, Any]) -> str | None:
    source = _text(record, "source")
    if not source:
        return None
    return SOURCE_LABELS.get(source, source.replace("_", " "))


def _category_words(record: dict[str, Any]) -> str:
    """Category slugs as words, because `coding_agent` is not a search term."""
    categories = [
        str(item).replace("_", " ").strip()
        for item in (record.get("categories") or [])
        if str(item) not in _NON_TOPICAL_CATEGORIES
    ]
    return ", ".join(item for item in categories if item)


def _artifacts(record: dict[str, Any]) -> list[tuple[str, str, str]]:
    """(kind, label, url) for every artifact link, in title order, deduplicated."""
    found: list[tuple[str, str, str]] = []
    seen: set[str] = set()
    for kind in _ARTIFACT_ORDER:
        for artifact in record.get("artifacts") or []:
            if not isinstance(artifact, dict) or artifact.get("kind") != kind:
                continue
            url = _http_url(artifact.get("url"))
            if not url or url in seen:
                continue
            seen.add(url)
            found.append((kind, _ARTIFACT_LABELS[kind], url))
    return found


def _facet_kinds(artifacts: list[tuple[str, str, str]]) -> list[str]:
    """The artifact kinds a title and a heading may name, in their listing order."""
    present = {kind for kind, _, _ in artifacts}
    return [kind for kind in _TITLE_FACETS if kind in present]


def _score_count(scores_by_source: dict[str, Any]) -> int:
    return sum(len(source.get("rows") or []) for source in scores_by_source.values())


def _join_words(items: list[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return f"{', '.join(items[:-1])} & {items[-1]}"


def _heading_phrase(name: str) -> str:
    """The page's visible heading: the catalog name, with "Benchmark" added only
    when the name holds neither "bench" nor "eval".

    The title rule (#1101) is for search; applied to the heading it renamed
    benchmarks on the first screen, such as "LegalBench: A Collaboratively
    Built Benchmark for ... Language Models Benchmark" (Codex on #1436).
    """
    lowered = name.lower()
    if "bench" in lowered or "eval" in lowered:
        return name
    return f"{name} Benchmark"


def _benchmark_phrase(name: str) -> str:
    """`GPQA` becomes `GPQA Benchmark`; `MVBench` is left alone (#1101).

    The word people type is almost always the name plus "benchmark" ("GPQA
    benchmark", "AGIEval benchmark"), so every title starts with exactly that.
    Only a name that already ends in "bench", "benchmark" or "benchmarks"
    keeps its own form: "MVBench Benchmark" or "ChemE ML Benchmarks
    Benchmark" reads as a mistake and matches nothing extra.
    """
    # Closing punctuation is outside the suffix: "MGSM (Multilingual Grade
    # School Math (MGSM) benchmark)" already ends in the word (Codex on #1436).
    if name.lower().rstrip(" \t)]}\"'.,;:!?").endswith(("bench", "benchmark", "benchmarks")):
        return name
    return f"{name} Benchmark"


def _title(
    name: str,
    record: dict[str, Any],
    artifacts: list[tuple[str, str, str]],
    scores_by_source: dict[str, Any],
) -> str:
    """One title covering every search intent the page can actually answer.

    The facet list is built from what this page holds, never from a template:
    promising a dataset link on a page that has none is the kind of title a
    search engine rewrites and a reader resents.
    """
    # The source label, such as "(Model reports)", is provenance a searcher
    # never types, and it pushed the useful words past the ~60-character cut;
    # it stays on the page (#1101).
    base = _benchmark_phrase(name)
    facets = [_ARTIFACT_LABELS[kind] for kind in _facet_kinds(artifacts)]
    if _score_count(scores_by_source):
        facets.append("Model Scores")
    detail = _join_words(facets) if facets else "What It Tests"
    return f"{base}: {detail} | Benchmark Radar"


def _own_description(record: dict[str, Any]) -> str | None:
    raw = record.get("description") or {}
    own = raw.get("en")
    if isinstance(own, str) and own.strip():
        return " ".join(own.split())
    return None


def _evidence_sentence(
    name: str, record: dict[str, Any], artifacts: list[tuple[str, str, str]], score_count: int
) -> str:
    """What Benchmark Radar itself adds, stated only where it is true."""
    if score_count:
        opening = f"Benchmark Radar tracks {score_count} reported scores for {name}"
    else:
        opening = f"Benchmark Radar tracks {name}"
    documents = record.get("documents") or []
    if documents:
        opening += f", cited by {len(documents)} source documents"
    links = [_ARTIFACT_LABELS[kind].lower() for kind in _facet_kinds(artifacts)]
    if links:
        opening += f", with links to its {_join_words(links).replace(' & ', ' and ')}"
    return f"{opening}."


def _summary_sentence(name: str, record: dict[str, Any]) -> str:
    """A first sentence for a record that carries no description of its own."""
    categories = _category_words(record)
    publisher = _creator_publisher(record)
    if categories and publisher:
        return f"{name} is a {categories} benchmark published by {publisher}."
    if categories:
        return f"{name} is an AI benchmark covering {categories}."
    if publisher:
        return f"{name} is an AI benchmark published by {publisher}."
    return f"{name} is an AI benchmark in the Benchmark Radar catalog."


def _description(
    record: dict[str, Any],
    scores_by_source: dict[str, Any] | None = None,
) -> str:
    """A human summary for the page, never empty, at most one line.

    The record's own sentence leads when it has one. A short sentence, or none
    at all, is padded with what the page actually holds rather than left as the
    two-word categories some sources publish: `Coding` describes nothing and
    reads identically on forty other pages.
    """
    scores_by_source = scores_by_source or {}
    name = _text(record, "name") or "This benchmark"
    own = _own_description(record)
    lead = own or _summary_sentence(name, record)
    tail = _evidence_sentence(name, record, _artifacts(record), _score_count(scores_by_source))
    stop = "" if lead.endswith((".", "!", "?")) else "."
    composed = f"{lead}{stop} {tail}"
    if len(composed) <= _DESCRIPTION_LIMIT:
        return composed
    # The padding exists for records whose own sentence says almost nothing.
    # When the record already carries a real sentence, half of it plus half of
    # ours reads worse than all of its own, so the padding is dropped instead.
    if own and len(own) >= 110:
        return _clip(own)
    return _clip(composed)


def _clip(text: str) -> str:
    if len(text) <= _DESCRIPTION_LIMIT:
        return text
    return text[:_DESCRIPTION_LIMIT].rsplit(" ", 1)[0].rstrip(".,;:") + "…"


def _canonical(slug: str) -> str:
    return f"{SITE_URL}/benchmarks/{slug}/"


def _equivalent_siblings(shard: dict[str, Any]) -> list[dict[str, Any]]:
    """The other records of this record's reviewed `equivalent` group."""
    return [
        sibling
        for sibling in shard.get("siblings") or []
        if sibling.get("relation") == "equivalent" and isinstance(sibling.get("slug"), str)
    ]


def primary_slugs(loaded: Iterable[tuple[str, dict[str, Any]]]) -> dict[str, str]:
    """Each page of a reviewed `equivalent` group -> the group's primary page (#1105).

    One benchmark reported by several sources has one page per source record,
    and when every page named itself canonical, search engines saw the pages
    compete for one query. Only a reviewed `equivalent` group in identity.yml
    proves the pages describe one benchmark; a shared name does not, and
    `variants` never do, so nothing else consolidates. The primary is the most
    complete page: the most linked artifacts, then the most reported scores,
    then the lowest record key, so the choice holds still between builds.
    Every page stays served, linked and holding its own source's data; only
    the primary is canonical and listed in the sitemap.
    """
    rank: dict[str, tuple[int, int, str]] = {}
    groups: dict[str, set[str]] = {}
    for slug, shard in loaded:
        record = shard.get("record") or {}
        rank[slug] = (
            -len(_artifacts(record)),
            -_score_count(shard.get("scores_by_source") or {}),
            str(record.get("key") or slug),
        )
        siblings = _equivalent_siblings(shard)
        if siblings:
            groups[slug] = {slug, *(sibling["slug"] for sibling in siblings)}
    primaries: dict[str, str] = {}
    for slug, members in groups.items():
        # A member without a page of its own cannot be canonical for anyone.
        present = [member for member in members if member in rank]
        if len(present) > 1:
            primaries[slug] = min(present, key=rank.__getitem__)
    return primaries


def _forward_html(slug: str, name: str, canonical_slug: str | None = None) -> str:
    """A page at a record's former address that sends the reader to the record.

    Its canonical names the record's own canonical page, which for a
    non-primary member of a reviewed group is the group's primary (#1105), so a
    crawler is not sent through a second hop.
    """
    target = f"/benchmarks/{slug}/"
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="robots" content="noindex">
<meta http-equiv="refresh" content="0; url={html.escape(target)}">
<link rel="canonical" href="{html.escape(_canonical(canonical_slug or slug))}">
<title>{html.escape(name)} · Benchmark Radar</title>
</head>
<body>
<p>This record has moved to <a href="{html.escape(target)}">{html.escape(name)}</a>.</p>
<script>window.location.replace({json.dumps(target)});</script>
</body>
</html>
"""


def _saturation_index_fact(record: dict[str, Any]) -> tuple[str, str] | None:
    """The Benchmark Saturation study's stated index, as stated (#1085).

    The value and its label come from the study's own annotation in
    ``source_metadata``; nothing here recomputes, ranks, filters, or colours
    by it, and it is labelled as the study's value.
    """
    metadata = record.get("source_metadata") or {}
    stated = metadata.get("benchmark_saturation") or {}
    index = _text(stated, "saturation_index")
    if not index:
        return None
    label = _text(stated, "saturation_index_interpreted")
    value = f"{index} ({label})" if label else index
    return (
        "Saturation index (study)",
        f"{value} — Benchmark Saturation study (arXiv:2602.16763)",
    )


def _names(record: dict[str, Any], key: str) -> list[str]:
    return [str(item).strip() for item in record.get(key) or [] if str(item).strip()]


def _name_list(names: list[str], limit: int) -> str:
    """The first `limit` names, then how many more there are."""
    shown = ", ".join(names[:limit])
    rest = len(names) - limit
    return f"{shown} and {rest} more" if rest > 0 else shown


def _donor(record: dict[str, Any], field_name: str) -> str:
    """The source whose card gave this record `field_name`, or "".

    A record with no identity of its own can take one from a reviewed
    equivalent (`identity_inheritance`, #262), so a borrowed value must never
    read as this source's.
    """
    inheritance = record.get("identity_inheritance") or {}
    if field_name not in (inheritance.get("fields") or []):
        return ""
    source = str(inheritance.get("donor_source") or "")
    return SOURCE_LABELS.get(source, source.replace("_", " "))


def _facts(record: dict[str, Any]) -> list[tuple[str, str]]:
    facts: list[tuple[str, str]] = []
    publisher = _publisher_fact(record)
    if publisher:
        facts.append(("Publisher", publisher))
    released = _text(record, "released")
    if released:
        facts.append(("Released", released))
    saturation = _saturation_index_fact(record)
    if saturation:
        facts.append(saturation)
    modality = _text(record, "modality")
    if modality:
        facts.append(("Modality", modality))
    # OpenAlex's linked institutions for the record's own paper (#933, #1120),
    # the first three, the same as the Library card and the release ranking.
    institutions = [str(name) for name in record.get("institutions") or [] if str(name).strip()]
    if institutions:
        facts.append(("Institutions", " · ".join(institutions[:3])))
    authors = _names(record, "authors")
    if authors:
        listed = _name_list(authors, _AUTHOR_LIMIT)
        more = " (the paper lists them all)" if len(authors) > _AUTHOR_LIMIT else ""
        facts.append(("Authors", f"{listed}{more}"))
    categories = _category_words(record)
    if categories:
        facts.append(("Evaluates", categories))
    openness = record.get("openness") or {}
    status = openness.get("status")
    if isinstance(status, str) and status:
        facts.append(("Openness", status))
    origin = artifact_origin(record)
    label = _source_label(record)
    if origin:
        facts.append(("Source", origin))
    elif label:
        facts.append(("Importer", label))
    provenance = record.get("provenance") or {}
    review_state = provenance.get("review_state")
    if isinstance(review_state, str) and review_state.strip():
        facts.append(("Review status", review_state.strip()))
    return facts


def _json_ld(payload: dict[str, Any]) -> str:
    """Serialize structured data for a <script> block.

    JSON may legally contain `<`, and `</script` or `<!--` would end or bend the
    script block no matter how valid the JSON is. Escaping every `<` keeps the
    block intact, leaves no markup-shaped text in the page, and is valid JSON
    for every consumer.
    """
    return json.dumps(payload, ensure_ascii=False, sort_keys=True).replace("<", "\\u003c")


def _benchmark_entity(
    slug: str,
    name: str,
    description: str,
    record: dict[str, Any],
    artifacts: list[tuple[str, str, str]],
) -> dict[str, Any]:
    """The benchmark itself as a schema.org Dataset, built only from shard fields.

    A bare `Thing` told search and answer engines nothing but a name. The paper
    is what a citing engine needs, so it goes in `citation`; the code, dataset
    and website identify the same benchmark elsewhere, so they go in `sameAs`.
    A field the record lacks is left out rather than guessed.
    """
    entity: dict[str, Any] = {
        "@type": "Dataset",
        "@id": f"{_canonical(slug)}#benchmark",
        "name": name,
        "description": description,
        "url": _canonical(slug),
        "includedInDataCatalog": {
            "@type": "DataCatalog",
            "name": "Benchmark Radar",
            "url": f"{SITE_URL}/benchmarks/",
        },
    }
    papers = [url for kind, _, url in artifacts if kind == "paper" and _http_url(url)]
    if papers:
        entity["citation"] = papers
    same_as = [url for kind, _, url in artifacts if kind != "paper" and _http_url(url)]
    if same_as:
        entity["sameAs"] = same_as
    publisher = _publisher_name(record)
    if publisher:
        entity["publisher"] = {"@type": "Organization", "name": publisher}
    released = _text(record, "released")
    if released and _is_calendar_date(released):
        entity["datePublished"] = released
    keywords = [word.strip() for word in _category_words(record).split(",") if word.strip()]
    if keywords:
        entity["keywords"] = keywords
    return entity


def _webpage_jsonld(
    slug: str,
    name: str,
    description: str,
    title: str,
    record: dict[str, Any] | None = None,
    artifacts: list[tuple[str, str, str]] | None = None,
) -> str:
    entity = _benchmark_entity(slug, name, description, record or {}, artifacts or [])
    payload = {
        "@context": "https://schema.org",
        "@type": "WebPage",
        "@id": _canonical(slug),
        "name": title,
        "url": _canonical(slug),
        "description": description,
        "inLanguage": ["en", "zh-Hans"],
        "isPartOf": website_reference(),
        "about": entity,
        "mainEntity": {"@type": "Dataset", "@id": entity["@id"]},
    }
    return _json_ld(payload)


def _breadcrumb_jsonld(slug: str, name: str) -> str:
    payload = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "@id": f"{_canonical(slug)}#breadcrumb",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Benchmark Radar", "item": f"{SITE_URL}/"},
            {
                "@type": "ListItem",
                "position": 2,
                "name": "Benchmark directory",
                "item": f"{SITE_URL}/benchmarks/",
            },
            {"@type": "ListItem", "position": 3, "name": name, "item": _canonical(slug)},
        ],
    }
    return _json_ld(payload)


def _cell(*candidates: Any) -> str:
    for candidate in candidates:
        if candidate is not None and candidate != "":
            return _esc(str(candidate))
    return "—"


def _scores_sections(scores_by_source: dict[str, Any]) -> str:
    sections: list[str] = []
    for source in sorted(scores_by_source):
        rows = sorted(
            (scores_by_source[source].get("rows") or []),
            key=lambda row: (
                str(row.get("model_name") or "").lower(),
                str(row.get("reported_date") or ""),
            ),
        )
        body = "".join(
            "<tr>"
            f"<td>{_cell(row.get('model_name'), row.get('model_id'))}</td>"
            f"<td>{_cell(row.get('organization'))}</td>"
            f"<td>{_cell(row.get('raw_value'), row.get('value'))}</td>"
            f"<td>{_cell(row.get('reported_date'))}</td>"
            f'<td><a href="{_esc(str(row.get("source_url") or SITE_URL))}">evidence</a></td>'
            "</tr>"
            for row in rows
        )
        if not body:
            continue
        sections.append(
            '<details class="record-scores">'
            "<summary><h3>Reported benchmark scores · "
            f"{_esc(SOURCE_LABELS.get(source, source))}</h3></summary>"
            f'<p class="caveat">Reported scores: {len(rows)}</p>'
            "<table><thead><tr><th>Model</th><th>Organization</th>"
            "<th>Reported value</th><th>Reported</th><th>Evidence</th></tr></thead>"
            f"<tbody>{body}</tbody></table></details>"
        )
    return "".join(sections)


def _provenance_section(record: dict[str, Any]) -> str:
    provenance = record.get("provenance") or {}
    clean = _http_url(provenance.get("source_url"))
    if not clean or any(url == clean for _, _, url in _artifacts(record)):
        return ""
    return (
        '<section><h2>Source provenance</h2><ul class="links benchmark-resources"><li>'
        f"{resource_link(clean, 'Original evidence')}"
        "</li></ul></section>"
    )


def _artifacts_section(name: str, artifacts: list[tuple[str, str, str]]) -> str:
    """The paper, code and dataset links, under the heading people search for.

    Every one of these URLs was already in the shard and reachable nowhere but
    the dashboard's JavaScript. A page about a benchmark that does not link to
    the benchmark is the thinnest kind of catalog page there is.
    """
    if not artifacts:
        return ""
    labels = [_ARTIFACT_LABELS[kind].lower() for kind in _facet_kinds(artifacts)]
    heading = f"{name} {_join_words(labels).replace(' & ', ' and ')}" if labels else f"{name} links"
    groups = Counter(
        (label, (urlsplit(url).hostname or "").removeprefix("www.")) for _, label, url in artifacts
    )
    links = (
        resource_link(
            url,
            label,
            distinguish=groups[label, (urlsplit(url).hostname or "").removeprefix("www.")] > 1,
        )
        for _, label, url in artifacts
    )
    items = "".join(f"<li>{link}</li>" for link in links)
    return (
        f"<section><h2>{_esc(heading)}</h2>"
        f'<ul class="links benchmark-resources">{items}</ul></section>'
    )


def _documents_section(name: str, record: dict[str, Any]) -> str:
    """Which model reports and registry pages cite this benchmark."""
    documents = [item for item in (record.get("documents") or []) if isinstance(item, dict)]
    if not documents:
        return ""
    ordered = sorted(
        documents,
        key=lambda item: (str(item.get("published") or ""), str(item.get("title") or "")),
        reverse=True,
    )
    items = []
    for document in ordered[:_DOCUMENT_LIMIT]:
        title = _text(document, "title") or _text(document, "model_name") or "Source document"
        url = _text(document, "source_url")
        label = _esc(title)
        if url:
            label = f'<a href="{_esc(url)}" rel="nofollow noopener">{label}</a>'
        meta = ", ".join(
            part for part in (_text(document, "organization"), _text(document, "published")) if part
        )
        suffix = f' <span class="caveat">{_esc(meta)}</span>' if meta else ""
        items.append(f"<li>{label}{suffix}</li>")
    more = ""
    if len(ordered) > _DOCUMENT_LIMIT:
        more = f'<p class="caveat">{len(ordered)} source documents cite this benchmark.</p>'
    return (
        f"<section><h2>Which sources cite {_esc(name)}?</h2>"
        f'<ul class="links">{"".join(items)}</ul>{more}</section>'
    )


def _audits_section(name: str, record: dict[str, Any]) -> str:
    """Independent audits of this benchmark, with the receipts to check them.

    An audit is third-party evidence about what a benchmark's reported
    numbers actually settle. It is recorded in the registry beside the
    caveat; publishing the caveat without the audit would show the warning
    and hide the evidence behind it.
    """
    audits = [item for item in (record.get("audits") or []) if isinstance(item, dict)]
    if not audits:
        return ""
    items = []
    for audit in audits:
        auditor = _text(audit, "auditor") or "Independent audit"
        url = _http_url(audit.get("audit_url"))
        label = _esc(auditor)
        if url:
            label = f'<a href="{_esc(url)}" rel="nofollow noopener">{label}</a>'
        audit_date = _text(audit, "audit_date")
        suffix = f' <span class="caveat">{_esc(audit_date)}</span>' if audit_date else ""
        finding = _text(audit, "finding")
        finding_html = f"<p>{_esc(finding)}</p>" if finding else ""
        receipts = [
            clean for clean in (_http_url(item) for item in audit.get("receipts") or []) if clean
        ]
        receipts_html = ""
        if receipts:
            links = " · ".join(
                f'<a href="{_esc(clean)}" rel="nofollow noopener">Receipt {index}</a>'
                for index, clean in enumerate(receipts, start=1)
            )
            receipts_html = f'<p class="caveat">{links}</p>'
        items.append(f"<li>{label}{suffix}{finding_html}{receipts_html}</li>")
    return (
        f'<section id="audits"><h2>Independent audits of {_esc(name)}</h2>'
        f'<ul class="links">{"".join(items)}</ul></section>'
    )


def _bfe_section(record: dict[str, Any], context: CatalogContext) -> str:
    """The benchmark's BFE level, or an honest non-level, with who labelled it and why.

    Joined by the record's exact key, so a same-named record from another source gets no
    label it was never given.
    """
    label = context.bfe_labels.get(str(record.get("key") or ""))
    if not label:
        return ""
    level = label["level"]
    if level in LEVEL_NAMES:
        badge = f"BFE {level} · {LEVEL_NAMES[level]}"
        badge_class = "record-bfe-badge"
    elif level == UNCLASSIFIED:
        badge = "BFE: not enough evidence to level"
        badge_class = "record-bfe-badge is-none"
    else:
        badge = "BFE: composite index"
        badge_class = "record-bfe-badge is-none"
    # The source the level was read from sits beside the level, not inside the
    # collapsed rationale: it is how a reader checks the label (#1506).
    evidence = _http_url(label.get("evidence_url"))
    source = (
        f'<p class="record-bfe-evidence">Evidence: <a href="{_esc(evidence)}" rel="noopener">'
        f"{_esc(label.get('evidence_title') or evidence)}</a></p>"
        if evidence
        else ""
    )
    return (
        '<section class="record-bfe" aria-label="Benchmarks\' First Exam level">'
        f'<a class="{badge_class}" href="{BFE_PAPER_URL}" rel="noopener">{_esc(badge)}</a> '
        f'<a class="record-bfe-more" href="{BFE_PATH}">See the model-card benchmarks on the '
        "BFE scale</a>"
        f"{source}"
        f'<p class="record-bfe-note">Labelled by {_esc(LABELLER_DISPLAY)} from the '
        "benchmark's own source; not human-audited.</p>"
        f"<details><summary>Why this level</summary><p>{_esc(label['rationale'])}</p>"
        "</details></section>"
    )


# The fixed opening of the caveat scripts/import_jason_wei_matrix.py writes on
# every benchmark it adds. No curation flag is stored, so this is how a page
# names where an uncurated entry came from.
_MATRIX_IMPORT_CAVEAT = "Added from Jason Wei's 2026 release-eval matrix"


def _curation_status(record: dict[str, Any], context: CatalogContext) -> str:
    """A status marker and provenance line for an entry still on its placeholder domain.

    The placeholder itself is never printed (#1506). A BFE label means someone
    read the benchmark's own source, so the entry is partially verified.
    """
    if "uncategorized" not in {str(item) for item in record.get("categories") or []}:
        return ""
    labelled = bool(context.bfe_labels.get(str(record.get("key") or "")))
    status = "Partially verified" if labelled else "Not yet curated"
    caveat = str((record.get("description") or {}).get("en") or "")
    origin = (
        "Imported from Jason Wei's 2026 release-eval matrix"
        if caveat.startswith(_MATRIX_IMPORT_CAVEAT)
        else "Imported from a model-card registry"
    )
    return (
        f'<p class="record-status"><strong class="record-status-badge">{status}</strong> '
        f"{_esc(origin)}; curation pending.</p>"
    )


def _evidence_link(url: str | None, label: str) -> str:
    if not url:
        return ""
    return f' <a href="{_esc(url)}" rel="nofollow noopener">{_esc(label)}</a>'


def _counted(count: int, noun: str) -> str:
    return f"{count:,} {noun}" if count == 1 else f"{count:,} {noun}s"


def _makers_answer(record: dict[str, Any]) -> str | None:
    sentences: list[str] = []
    authors = _names(record, "authors")
    if authors:
        on_arxiv = (record.get("authors_reference") or {}).get("basis") == "arxiv_metadata"
        lead = "Its paper lists" if on_arxiv else "The record lists"
        where = " on arXiv" if on_arxiv else ""
        reference = record.get("authors_reference") or {}
        sentences.append(
            f"{lead} {_counted(len(authors), 'author')}{where}: {_esc(_name_list(authors, 3))}."
            + _evidence_link(_http_url(reference.get("source_url")), "Author list")
        )
    institutions = _names(record, "institutions")
    if institutions:
        reference = record.get("institutions_reference") or {}
        listed = _esc(_name_list(institutions, 3))
        if reference.get("basis") == "openalex_linked_institutions":
            sentence = f"OpenAlex links the paper to {listed}."
        else:
            sentence = f"Institutions on record: {listed}."
        sentences.append(
            sentence + _evidence_link(_http_url(reference.get("source_url")), "Institution source")
        )
    # A hub card's publisher is often not the benchmark's creator (#982), so it
    # stays in the facts with its role and does not answer "who made it".
    if _creator_publisher(record):
        sentence = f"Publisher on record: {_esc(_publisher_fact(record) or '')}."
        if not _donor(record, "publisher"):
            sentence += _url_list(
                "Reviewed evidence",
                [
                    _http_url(item.get("url"))
                    for item in (record.get("identity_override") or {}).get("evidence") or []
                    if isinstance(item, dict)
                ],
            )
        sentences.append(sentence)
    return " ".join(sentences) or None


def _scores_answer(
    name: str, record: dict[str, Any], scores_by_source: dict[str, Any]
) -> str | None:
    """How much score evidence is on record, counted, never ranked.

    The model count is the catalog's own (`evidence_summary`, counted by source
    model id): two configurations of one model are two entries, and a count
    the catalog records as unknown is not stated. No date is given, because a
    row's date is often the model's announcement, not the score's.
    """
    rows = _score_count(scores_by_source)
    sources = sorted(source for source in scores_by_source if scores_by_source[source].get("rows"))
    if not rows:
        return None
    answer = f"Benchmark Radar has {_counted(rows, 'reported score')} for {_esc(name)}"
    models = (record.get("evidence_summary") or {}).get("model_count")
    if isinstance(models, int) and not isinstance(models, bool) and models > 0:
        answer += f", for {_counted(models, 'model')}"
    answer += f", from {_esc(_join_words([SOURCE_LABELS.get(s, s) for s in sources]))}."
    return f"{answer} Each one is listed above with a link to its evidence."


def _shown_url(url: str) -> str:
    """A URL without its scheme, so the reader sees what it points at."""
    parts = urlsplit(url)
    return (parts.hostname or "").removeprefix("www.") + parts.path.rstrip("/")


def _url_list(label: str, urls: list[str | None]) -> str:
    unique = [url for index, url in enumerate(urls) if url and url not in urls[:index]]
    if not unique:
        return ""
    links = ", ".join(
        f'<a href="{_esc(url)}" rel="nofollow noopener">{_esc(_shown_url(url))}</a>'
        for url in unique
    )
    return f" {_esc(label)}: {links}."


def _questions_section(name: str, record: dict[str, Any], scores_by_source: dict[str, Any]) -> str:
    """The questions people search a benchmark for, answered from the record (#1108).

    Every answer is a fact the shard holds, with the evidence link the shard
    holds for it. A question the record cannot answer is left out, so a page
    never says that something is unknown, and nothing here is written prose
    about the benchmark. Where the paper, code and dataset are is already
    answered by the links section, which lists each destination once.

    A benchmark's size, languages, licence and release date are not asked. The
    imported sizes, languages and licences can describe another dataset or
    repository, and many dates are a repository's or a dataset upload's
    creation, an update's paper, or a registry entry with no source; the facts
    list shows the date as before, and none of these is answered as this
    benchmark's until a review settles it (#1638).
    """
    candidates = (
        (f"Who made {name}?", _makers_answer(record)),
        (
            f"How many scores are on record for {name}?",
            _scores_answer(name, record, scores_by_source),
        ),
    )
    answered = "".join(
        f"<h3>{_esc(question)}</h3><p>{answer}</p>" for question, answer in candidates if answer
    )
    if not answered:
        return ""
    return (
        f'<section class="record-questions"><h2>Questions about {_esc(name)}</h2>'
        f"{answered}</section>"
    )


def _related_section(slug: str, shard: dict[str, Any], context: CatalogContext) -> str:
    """Unified related benchmarks: reviewed variants first, then automatic suggestions (#1507).

    Reads the shard's precomputed ``related`` list (written by ``write_shards``
    via ``catalog_related``) when present, and falls back to the same resolver
    over ``context.related_index`` for hand-constructed shards without one.
    """
    record = shard.get("record") or {}
    precomputed = shard.get("related")
    if isinstance(precomputed, list):
        entries = [
            entry
            for entry in precomputed
            if isinstance(entry, dict)
            and isinstance(entry.get("slug"), str)
            and _SAFE_SLUG.fullmatch(entry["slug"])
            and entry["slug"] != slug
        ]
    else:
        entries = related_for_record(
            {**record, "slug": slug},
            shard.get("siblings") or [],
            context.related_index,
            limit=_RELATED_LIMIT,
        )
    if not entries:
        return ""

    items: list[str] = []
    for entry in entries:
        other = entry["slug"]
        label_name = _esc(str(entry.get("name") or other))
        link = f'<a href="{_canonical(other)}">{label_name}</a>'
        if entry.get("basis") == "reviewed":
            rel = relation_label(str(entry.get("relation") or "variant:related"))
            meta_parts = [rel, "reviewed"]
            reviewed_by = _text(entry, "reviewed_by")
            reviewed_at = _text(entry, "reviewed_at")
            if reviewed_by and reviewed_at:
                meta_parts[-1] = f"reviewed by {reviewed_by}, {reviewed_at}"
            elif reviewed_at:
                meta_parts[-1] = f"reviewed {reviewed_at}"
            meta = f' <span class="caveat">· {_esc(" · ".join(meta_parts))}</span>'
            note = _text(entry, "note")
            note_html = f'<p class="caveat">{_esc(note)}</p>' if note else ""
            items.append(f'<li class="related-reviewed">{link}{meta}{note_html}</li>')
        else:
            items.append(f"<li>{link}</li>")

    # Name the categories only when the first benchmark listed shares one.
    first = context.categories_by_slug.get(entries[0]["slug"], [])
    shares_category = not set(first).isdisjoint(topical_categories(record))
    words = _category_words(record) if shares_category else ""
    heading = f"Related {words} benchmarks" if words else "Related benchmarks"
    return (
        f'<section class="record-related"><h2>{_esc(heading)}</h2>'
        f'<ul class="links">{"".join(items)}</ul></section>'
    )


def _reported_by_section(slug: str, shard: dict[str, Any], context: CatalogContext) -> str:
    """Every source's record of this one benchmark, each with a link (#1105).

    Search engines are pointed at the group's primary page, so a reader who
    arrives there, or anywhere else in the group, needs a way to every other
    source's record. Scores stay on the page of the source that reported them.
    """
    primary = context.primary_by_slug.get(slug)
    if primary is None:
        return ""
    record = shard.get("record") or {}
    own = {**record, "slug": slug, "name": _text(record, "name") or slug}
    members = [own] + [
        sibling
        for sibling in _equivalent_siblings(shard)
        if context.primary_by_slug.get(sibling["slug"]) == primary
    ]
    members.sort(key=lambda member: (member["slug"] != primary, member["slug"]))
    items = []
    for member in members:
        label = artifact_origin(member) or _source_label(member)
        suffix = f" · {_esc(label)}" if label else ""
        name = _esc(str(member.get("name") or member["slug"]))
        if member["slug"] == slug:
            items.append(f'<li aria-current="page">{name}{suffix} (this page)</li>')
        else:
            items.append(f'<li><a href="{_canonical(member["slug"])}">{name}</a>{suffix}</li>')
    return (
        '<section id="reported-by"><h2>Reported by</h2>'
        '<p class="caveat">The same benchmark as each source records it. '
        "Each page keeps its own source's scores.</p>"
        f'<ul class="links">{"".join(items)}</ul></section>'
    )


def _benchmark_cite_box(name: str, canonical: str, snapshot: str | None) -> str:
    """Cite this record (#1548), beside the scores a reader is most likely to quote."""
    return cite_box(
        RECORD_CITE_LEAD,
        snapshot,
        heading="Cite this record:",
        sentence=record_sentence(name, canonical, snapshot),
    )


def _page_html(
    slug: str,
    shard: dict[str, Any],
    context: CatalogContext | None = None,
    header: str = "",
    footer: str = "",
    snapshot: str | None = None,
) -> str:
    context = context or CatalogContext()
    record = shard.get("record") or {}
    scores_by_source = shard.get("scores_by_source") or {}
    name = _text(record, "name") or slug
    description = _description(record, scores_by_source)
    # Search snippets are clipped; the visible explanation must remain complete.
    overview = _own_description(record) or _summary_sentence(name, record)
    canonical = _canonical(slug)
    artifacts = _artifacts(record)
    title = _title(name, record, artifacts, scores_by_source)
    facts = "".join(
        f"<dt>{_esc(label)}</dt><dd>{_esc(value)}</dd>" for label, value in _facts(record)
    )
    scores = _scores_sections(scores_by_source)
    saturation_link = (
        f'<p><a href="{saturation_page_path(context.primary_by_slug.get(slug, slug))}">'
        f"{_esc(_benchmark_phrase(name))} saturation</a>: "
        "how close the best reported scores are to its ceiling.</p>"
        if context.primary_by_slug.get(slug, slug) in context.saturation_slugs
        else ""
    )
    if scores:
        scores_html = (
            f"<section><h2>{_esc(name)} results and reported scores</h2>{saturation_link}{scores}"
            '<p class="caveat">Scores are partitioned by the source that reported '
            "them and are never merged into a single cross-source ranking, because "
            "the sources measure different things and say so.</p></section>"
        )
    else:
        # An unscored page of a group still links to the group's saturation
        # page, so the canonical page is reachable both ways (Codex on #1917).
        scores_html = (
            f"{saturation_link}"
            '<p class="caveat">No reported scores are on record for this benchmark yet.</p>'
        )
    body = (
        # The h1 already names the benchmark, so the overview needs no heading.
        f"<section>{_curation_status(record, context)}"
        f'<p class="lede">{_esc(overview)}</p>'
        f"<dl>{facts}</dl></section>"
        f"{_reported_by_section(slug, shard, context)}"
        f"{_bfe_section(record, context)}"
        f"{_provenance_section(record)}"
        f"{_artifacts_section(name, artifacts)}"
        f"{scores_html}"
        f"{_benchmark_cite_box(name, canonical, snapshot)}"
        f"{_documents_section(name, record)}"
        f"{_audits_section(name, record)}"
        f"{_questions_section(name, record, scores_by_source)}"
        f"{_related_section(slug, shard, context)}"
    )
    body = re.sub(
        r"(<table\b.*?</table>)",
        r'<div class="record-table-scroll" tabindex="0" role="region" aria-label="Reported scores">'
        r"\1</div>",
        body,
        flags=re.S,
    )
    jsonld = _webpage_jsonld(slug, name, description, title, record, artifacts)
    robots = "index,follow,max-image-preview:large" if is_indexable(shard) else "noindex,follow"
    interactive = f"{SITE_URL}/saturation/?lfrontier={slug}"
    bfe_css = '<link rel="stylesheet" href="/assets/bfe.css">\n' if "record-bfe" in body else ""
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="description" content="{_esc(description)}">
<meta name="robots" content="{robots}">
<title>{_esc(title)}</title>
<link rel="canonical" href="{_canonical(context.primary_by_slug.get(slug, slug))}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="Benchmark Radar">
<meta property="og:title" content="{_esc(title)}">
<meta property="og:description" content="{_esc(description)}">
<meta property="og:url" content="{canonical}">
{share_card_meta(benchmark_card_url(slug))}
<link rel="alternate" type="application/json" href="{SITE_URL}/data/benchmarks/{slug}.json">
<script type="application/ld+json">{jsonld}</script>
<script type="application/ld+json">{_breadcrumb_jsonld(slug, name)}</script>
<style>@layer legacy {{{_BENCH_CSS}}}</style>
<link rel="stylesheet" href="/assets/styles.css">
<link rel="stylesheet" href="/assets/design-system.css">
{bfe_css}</head>
<body class="record-page">
<a class="skip-link" href="#main-content">Skip to content</a>
{header}
<main id="main-content" tabindex="-1">
  <div class="record-heading">
    <h1>{_esc(_heading_phrase(name))}</h1>
    <a class="record-history-link" href="{interactive}">Explore score history ↗</a>
    <button type="button" class="secondary-link benchmark-share" data-share-benchmark="{slug}"
      data-name="{_esc(name)}" hidden>Share card</button>
  </div>
  {body}
</main>
{footer}
<script src="/assets/share-card.js" type="module"></script>
</body>
</html>
"""


def _directory_html(entries: list[tuple[str, str]], header: str = "", footer: str = "") -> str:
    """Directory page: title, canonical, schema, and the full listing."""
    canonical = f"{SITE_URL}/benchmarks/"
    payload = {
        "@context": "https://schema.org",
        "@type": "WebPage",
        "@id": canonical,
        "name": "Benchmark directory · Benchmark Radar",
        "url": canonical,
        "description": _DIR_DESCRIPTION,
        "inLanguage": ["en", "zh-Hans"],
        "isPartOf": website_reference(),
    }
    breadcrumb = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "@id": f"{canonical}#breadcrumb",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Benchmark Radar", "item": f"{SITE_URL}/"},
            {"@type": "ListItem", "position": 2, "name": "Benchmark directory", "item": canonical},
        ],
    }
    links = "".join(f'<li><a href="{_esc(url)}">{_esc(name)}</a></li>' for name, url in entries)
    count = f"{len(entries)} benchmarks"
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="description" content="{_esc(_DIR_DESCRIPTION)}">
<meta name="robots" content="index,follow,max-image-preview:large">
<title>Benchmark directory · Benchmark Radar</title>
<link rel="canonical" href="{canonical}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="Benchmark Radar">
<meta property="og:title" content="Benchmark directory · Benchmark Radar">
<meta property="og:description" content="{_esc(_DIR_DESCRIPTION)}">
<meta property="og:url" content="{canonical}">
{SHARE_CARD_META}
<link rel="alternate" type="application/json" href="{SITE_URL}/data/benchmark-index.json">
<script type="application/ld+json">{_json_ld(payload)}</script>
<script type="application/ld+json">{_json_ld(breadcrumb)}</script>
<style>@layer legacy {{{_DIR_CSS}}}</style>
<link rel="stylesheet" href="/assets/styles.css">
<link rel="stylesheet" href="/assets/design-system.css">
</head>
<body class="record-page">
<a class="skip-link" href="#main-content">Skip to content</a>
{header}
<main id="main-content" tabindex="-1">
  <h1>Benchmark directory</h1>
  <p class="lede">Every benchmark in the catalog, each with its own page covering
    what it tests, who published it, and which scores are on record. The
    interactive dashboard is <a href="{SITE_URL}/saturation/">here</a>.</p>
  <p><a href="{SWE_GUIDE_PATH}">Software engineering benchmark guide</a></p>
  <p><a href="/card/">Get your benchmark's share card from its link</a></p>
  <p class="count">{count}</p>
  <ul>{links}</ul>
</main>
{footer}
</body>
</html>
"""


def _load_shard(path: Path) -> tuple[str, dict[str, Any]]:
    shard = json.loads(path.read_text(encoding="utf-8"))
    record = shard.get("record") or {}
    slug = record.get("slug")
    # The slug becomes a directory name, a canonical URL, and a query argument
    # on the dashboard link, so it is held to the slug alphabet rather than
    # only to the characters that would escape the output directory. Anything
    # else means the shard was not written by this project, and a page built
    # from it could carry markup straight into an attribute.
    if not isinstance(slug, str) or not _SAFE_SLUG.fullmatch(slug):
        raise ValueError(f"unsafe slug in {path.name}")
    return slug, shard


# --- Saturation pages (#635) -------------------------------------------------
#
# Someone who searches "<name> benchmark saturation" should land on a page with
# that title. A benchmark gets one when a single source holds at least
# SATURATION_MIN_SCORES numeric scores, so every page has a real score history
# behind it rather than a near-empty shell. Each source keeps its own block, as
# on the benchmark page: its series summary is shown as the shard states it
# (the highest or lowest reported value, the stated ceiling, the dates), never
# merged across sources or recomputed.

SATURATION_MIN_SCORES = 5
SATURATION_TOP_MODELS = 5


def _scored_sources(
    shard: dict[str, Any], minimum: int = 1
) -> list[tuple[str, dict[str, Any], list[dict]]]:
    """Each source whose series holds at least `minimum` numeric scores."""
    found = []
    for source in sorted(shard.get("scores_by_source") or {}):
        entry = (shard.get("scores_by_source") or {})[source] or {}
        series = entry.get("series") or {}
        count = (series.get("score_summary") or {}).get("numeric_count")
        if isinstance(count, int) and count >= minimum:
            found.append((source, series, entry.get("rows") or []))
    return found


def saturation_sources(shard: dict[str, Any]) -> list[tuple[str, dict[str, Any], list[dict]]]:
    """Each source long enough to qualify a page. The five-score bar only decides
    whether a page exists; once it does, every source with a score is shown."""
    return _scored_sources(shard, SATURATION_MIN_SCORES)


def saturation_page_path(slug: str) -> str:
    return f"/saturation/{slug}/"


def _saturation_canonical(slug: str) -> str:
    return f"{SITE_URL}{saturation_page_path(slug)}"


def saturation_groups(
    loaded: Iterable[tuple[str, dict[str, Any]]], primary_by_slug: dict[str, str]
) -> dict[str, list[tuple[str, dict[str, Any]]]]:
    """Primary slug -> every page of its group that holds a numeric score.

    A reviewed `equivalent` group (#1105) is one benchmark, so it gets one
    saturation page, at its primary's address, when any member has a long
    enough series (TriviaQA's primary has the paper links, while its long
    series comes from another source's record). Once the group qualifies,
    every member's scored sources are shown, short ones included, so no
    source's results are left off (Codex on #1917). The primary comes first,
    then the other members by slug.
    """
    loaded = list(loaded)
    qualified = {
        primary_by_slug.get(slug, slug) for slug, shard in loaded if saturation_sources(shard)
    }
    groups: dict[str, list[tuple[str, dict[str, Any]]]] = {}
    for slug, shard in loaded:
        primary = primary_by_slug.get(slug, slug)
        if primary in qualified and _scored_sources(shard):
            groups.setdefault(primary, []).append((slug, shard))
    for primary, members in groups.items():
        members.sort(key=lambda item: (item[0] != primary, item[0]))
    return groups


def _shown(value: Any) -> str | None:
    """A value as the source reported it, without float noise digits. Values are
    never rescaled here: a Brier score of 0.08 stays 0.08, not 8 (Codex on
    #1917), so the page, its description and the source agree."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return f"{round(value, 6):g}"


# What a row's date is the date of (`date_precision` in the shards). Only the
# first two date a score; an aggregator's rows carry the model's announcement
# date as a proxy, which can precede the benchmark itself (Codex on #1917),
# so those are labelled as model dates and never called score dates.
_DATE_KINDS = {
    "measurement": "measured",
    "document_publication": "published",
    "model_announcement": "model announced",
}
_SCORE_DATE_KINDS = {"measurement", "document_publication"}


def _dated(row: dict[str, Any], date: Any = None) -> str:
    """`published 2026-04-27`, or "" when the date or what it dates is unknown."""
    value = str(date or row.get("reported_date") or "").strip()
    kind = _DATE_KINDS.get(str(row.get("date_precision") or ""))
    return f"{kind} {value}" if value and kind else ""


def _reference_row(rows: list[dict], reference: dict[str, Any]) -> dict[str, Any]:
    wanted = reference.get("obs_id") or reference.get("observation_id")
    return next((row for row in rows if wanted and row.get("obs_id") == wanted), {})


def _saturation_block(source: str, series: dict[str, Any], rows: list[dict]) -> tuple[str, str]:
    """One source's block, and a short phrase about its extreme for the snippet."""
    summary = series.get("score_summary") or {}
    lower = series.get("direction") == "lower_is_better"
    reference = (
        summary.get("minimum_source_reference") if lower else summary.get("source_reference")
    ) or {}
    raw_best = summary.get("raw_min") if lower else summary.get("raw_max")
    best = _shown(raw_best)
    row = _reference_row(rows, reference)
    facts: list[tuple[str, str]] = [
        ("Scores on record", str(summary.get("numeric_count"))),
    ]
    if isinstance(summary.get("model_count"), int):
        facts.append(("Models", str(summary["model_count"])))
    if best is not None:
        who = ", ".join(
            part
            for part in (
                str(row.get("model_name") or "").strip(),
                _dated(row, reference.get("reported_date") or reference.get("reported_at")),
            )
            if part
        )
        facts.append(
            (
                "Lowest reported value" if lower else "Highest reported value",
                f"{best}" + (f" ({who})" if who else ""),
            )
        )
    ceiling = None
    if not lower and not series.get("max_score_contradicted"):
        ceiling = _shown(series.get("declared_max"))
        if ceiling is not None:
            facts.append(("Stated ceiling", ceiling))
            gap = _shown(series["declared_max"] - raw_best) if best is not None else None
            if gap is not None:
                facts.append(("Headroom left", gap))
    for kinds, first_label, latest_label in (
        (_SCORE_DATE_KINDS, "First score", "Latest score"),
        ({"model_announcement"}, "Earliest model announced", "Latest model announced"),
    ):
        dates = sorted(
            str(item.get("reported_date"))
            for item in rows
            if item.get("reported_date") and item.get("date_precision") in kinds
        )
        if dates:
            facts.append((first_label, dates[0]))
            facts.append((latest_label, dates[-1]))
    unit = str(series.get("unit") or summary.get("unit") or "").strip()
    if unit and unit != "score":
        facts.append(("Unit", unit))
    label = SOURCE_LABELS.get(source, source.replace("_", " "))
    numeric = [
        item
        for item in rows
        if isinstance(item.get("value"), int | float) and not isinstance(item.get("value"), bool)
    ]
    leaders = sorted(numeric, key=lambda item: item["value"], reverse=not lower)[
        :SATURATION_TOP_MODELS
    ]
    leaders_html = (
        '<div class="record-table-scroll" tabindex="0" role="region" '
        'aria-label="Top reported scores"><table><thead><tr><th>Model</th>'
        "<th>Organization</th><th>Score</th><th>Date</th></tr></thead><tbody>"
        + "".join(
            f"<tr><td>{_cell(item.get('model_name'))}</td><td>{_cell(item.get('organization'))}</td>"
            f"<td>{_cell(_shown(item['value']))}</td>"
            f"<td>{_cell(_dated(item))}</td></tr>"
            for item in leaders
        )
        + "</tbody></table></div>"
        if leaders
        else ""
    )
    evidence = reference.get("source_url")
    evidence_html = (
        f'<p><a href="{_esc(str(evidence))}" rel="noopener">Evidence for the '
        f"{'lowest' if lower else 'highest'} reported value</a></p>"
        if evidence and str(evidence).startswith(("https://", "http://"))
        else ""
    )
    block = (
        f"<section><h2>{_esc(label)}</h2>"
        "<dl>" + "".join(f"<dt>{_esc(k)}</dt><dd>{_esc(v)}</dd>" for k, v in facts) + "</dl>"
        f"{evidence_html}{leaders_html}"
        '<p class="caveat">Runs in this source can differ in protocol, so the '
        f"{'lowest' if lower else 'highest'} value is the most extreme reported, "
        "not a like-for-like ranking. Each run and its protocol is on the benchmark page.</p>"
        "</section>"
    )
    count = summary.get("numeric_count")
    extreme = "lowest" if lower else "highest"
    if best is None:
        phrase = ""
    elif ceiling is not None:
        phrase = (
            f"the highest of {count} reported scores is {best} "
            f"against a stated ceiling of {ceiling} ({label})"
        )
    else:
        phrase = f"the {extreme} of {count} reported scores is {best} ({label})"
    return block, phrase


def _saturation_breadcrumb_jsonld(slug: str, name: str) -> str:
    return _json_ld(
        {
            "@context": "https://schema.org",
            "@type": "BreadcrumbList",
            "@id": f"{_saturation_canonical(slug)}#breadcrumb",
            "itemListElement": [
                {
                    "@type": "ListItem",
                    "position": 1,
                    "name": "Benchmark Radar",
                    "item": f"{SITE_URL}/",
                },
                {
                    "@type": "ListItem",
                    "position": 2,
                    "name": "Saturation",
                    "item": f"{SITE_URL}/saturation/",
                },
                {
                    "@type": "ListItem",
                    "position": 3,
                    "name": name,
                    "item": _saturation_canonical(slug),
                },
            ],
        }
    )


def _saturation_page_html(
    slug: str,
    shard: dict[str, Any],
    members: list[tuple[str, dict[str, Any]]],
    header: str = "",
    footer: str = "",
    group: list[tuple[str, dict[str, Any]]] | None = None,
) -> str:
    """`members` are the group's scored pages, for the score blocks and the
    history link. `group` is every page of the group, scored or not, so facts a
    record holds without scores (the Benchmark Saturation study's index) are
    still found (Codex on #1917)."""
    record = shard.get("record") or {}
    name = _text(record, "name") or slug
    phrase = _benchmark_phrase(name)
    sources = [
        (source, series, rows)
        for _, member in members
        for source, series, rows in _scored_sources(member)
    ]
    blocks = [_saturation_block(source, series, rows) for source, series, rows in sources]
    # The snippet leads with the longest series, the one that qualified the page.
    counts = [
        (series.get("score_summary") or {}).get("numeric_count") or 0 for _, series, _ in sources
    ]
    lead = next(
        (
            phrase_
            for (_, phrase_), _count in sorted(
                zip(blocks, counts, strict=True), key=lambda item: -item[1]
            )
            if phrase_
        ),
        "",
    )
    description = _clip(
        f"{phrase} saturation: {lead}. Scores, dates and evidence links, kept apart by source."
        if lead
        else f"{phrase} saturation: reported scores, dates and evidence links, "
        "kept apart by source."
    )
    title = f"{phrase} Saturation | Benchmark Radar"
    # The interactive history loads one record's shard, so it opens on the
    # first member that holds scores, which is not always the primary (#1917).
    history = f"{SITE_URL}/saturation/?lfrontier={members[0][0] if members else slug}"
    study = next(
        (
            fact
            for fact in (
                _saturation_index_fact(m.get("record") or {})
                for _, m in [(slug, shard), *(group or members)]
            )
            if fact
        ),
        None,
    )
    study_html = f"<dl><dt>{_esc(study[0])}</dt><dd>{_esc(study[1])}</dd></dl>" if study else ""
    canonical = _saturation_canonical(slug)
    webpage = _json_ld(
        {
            "@context": "https://schema.org",
            "@type": "WebPage",
            "@id": canonical,
            "name": title,
            "url": canonical,
            "description": description,
            "inLanguage": ["en", "zh-Hans"],
            "isPartOf": website_reference(),
            "about": {"@type": "Dataset", "@id": f"{_canonical(slug)}#dataset", "name": name},
        }
    )
    body = (
        f'<section><p class="lede">How close reported scores on {_esc(name)} are to the '
        "benchmark's ceiling, from the score history on record. A benchmark nears "
        "saturation when its best reported scores approach the highest score it allows.</p>"
        f"{study_html}"
        f'<p><a href="{_canonical(slug)}">{_esc(_heading_phrase(name))}: '
        "what it tests, every run and its protocol</a></p>"
        "</section>" + "".join(block for block, _ in blocks)
    )
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="description" content="{_esc(description)}">
<meta name="robots" content="index,follow,max-image-preview:large">
<title>{_esc(title)}</title>
<link rel="canonical" href="{canonical}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="Benchmark Radar">
<meta property="og:title" content="{_esc(title)}">
<meta property="og:description" content="{_esc(description)}">
<meta property="og:url" content="{canonical}">
<script type="application/ld+json">{webpage}</script>
<script type="application/ld+json">{_saturation_breadcrumb_jsonld(slug, name)}</script>
<style>@layer legacy {{{_BENCH_CSS}}}</style>
<link rel="stylesheet" href="/assets/styles.css">
<link rel="stylesheet" href="/assets/design-system.css">
</head>
<body class="record-page">
<a class="skip-link" href="#main-content">Skip to content</a>
{header}
<main id="main-content" tabindex="-1">
  <div class="record-heading">
    <h1>{_esc(phrase)} Saturation</h1>
    <a class="record-history-link" href="{history}">Explore score history ↗</a>
  </div>
  {body}
</main>
{footer}
</body>
</html>
"""


def write_saturation_pages(
    loaded: list[tuple[str, dict[str, Any]]],
    site_dir: Path,
    primary_by_slug: dict[str, str],
    header: str = "",
    footer: str = "",
) -> int:
    """Write /saturation/<slug>/ for each eligible benchmark, replacing the last
    build's pages. /saturation/index.html, the dashboard view, is left alone."""
    out = site_dir / "saturation"
    out.mkdir(parents=True, exist_ok=True)
    for child in out.iterdir():
        if child.is_dir():
            shutil.rmtree(child)
    shards = dict(loaded)
    groups = saturation_groups(loaded, primary_by_slug)
    whole: dict[str, list[tuple[str, dict[str, Any]]]] = {}
    for slug, shard in loaded:
        primary = primary_by_slug.get(slug, slug)
        if primary in groups:
            whole.setdefault(primary, []).append((slug, shard))
    for primary in sorted(groups):
        group = sorted(whole[primary], key=lambda item: (item[0] != primary, item[0]))
        (out / primary).mkdir(parents=True)
        (out / primary / "index.html").write_text(
            _saturation_page_html(
                primary, shards[primary], groups[primary], header, footer, group=group
            ),
            encoding="utf-8",
        )
    return len(groups)


def saturation_sitemap_entries(shard_dir: Path) -> list[tuple[str, str | None]]:
    """Saturation page paths for the sitemap, from the same rule that writes them."""
    if not shard_dir.is_dir():
        return []
    loaded = [
        (path.stem, json.loads(path.read_text(encoding="utf-8")))
        for path in sorted(shard_dir.glob("*.json"))
    ]
    return [
        (saturation_page_path(slug), None)
        for slug in sorted(saturation_groups(loaded, primary_slugs(loaded)))
    ]


def is_indexable(shard: dict[str, Any]) -> bool:
    """True when a benchmark page has something of its own for a searcher (#1910).

    That is its own description, a paper or code link, or a reported score. A
    page with only a name and a dataset link is still built, served, linked,
    searchable, and exported; it only asks search engines not to index it, so
    thousands of near-empty pages do not count against the pages that answer
    a query. The first build after it gains any of the four lists it again.
    """
    record = shard.get("record") or {}
    if _own_description(record):
        return True
    if any(kind in ("paper", "repo") for kind, _, _ in _artifacts(record)):
        return True
    return _score_count(shard.get("scores_by_source") or {}) > 0


def _primary_shards(shard_dir: Path) -> list[tuple[str, dict[str, Any]]]:
    """(slug, shard) for every page that is its own canonical, in slug order.

    That is every shard except the non-primary pages of a consolidated
    `equivalent` group (#1105), which name their primary as canonical.
    """
    if not shard_dir.is_dir():
        return []
    # Only the sibling list and the indexability fields matter here, so a
    # shard is not validated as a page would be; one without siblings simply
    # joins no group.
    loaded = [
        (path.stem, json.loads(path.read_text(encoding="utf-8")))
        for path in sorted(shard_dir.glob("*.json"))
    ]
    primaries = primary_slugs(loaded)
    # Sorted by slug, not by file name: `a-b.json` sorts before `a.json`.
    return sorted(
        ((slug, shard) for slug, shard in loaded if primaries.get(slug, slug) == slug),
        key=lambda item: item[0],
    )


def benchmark_slugs(shard_dir: Path) -> list[str]:
    """Stable sorted slugs of every page that is its own canonical."""
    return [slug for slug, _ in _primary_shards(shard_dir)]


def _is_calendar_date(value: str) -> bool:
    """True only for a real `YYYY-MM-DD` day or `YYYY-MM` month.

    Shape alone is not enough: `2023-02-29` matches the pattern and would reach
    structured data as an invalid `datePublished`. The round trip also rejects the forms
    `date.fromisoformat` accepts but our date fields do not, such as
    `20230101`.
    """
    try:
        if date.fromisoformat(value).isoformat() == value:
            return True
    except ValueError:
        pass
    if len(value) == 7 and value[4] == "-":
        try:
            return date.fromisoformat(f"{value}-01").isoformat()[:7] == value
        except ValueError:
            return False
    return False


def benchmark_sitemap_entries(shard_dir: Path) -> list[tuple[str, str | None]]:
    """Indexable canonical benchmark paths, without lastmod.

    Only pages that pass `is_indexable` are listed (#1910); a sitemap entry for
    a page marked noindex would contradict the page. Release and score dates
    describe the evidence, not the page's last significant change, and a
    rebuild timestamp does not establish that either, so no lastmod is given.
    """
    return [
        (f"/benchmarks/{slug}/", None)
        for slug, shard in _primary_shards(shard_dir)
        if is_indexable(shard)
    ]


def benchmark_page_urls(shard_dir: Path) -> list[str]:
    """Canonical benchmark page URLs in stable slug order."""
    return [_canonical(slug) for slug in benchmark_slugs(shard_dir)]


def _catalog_context(loaded: list[tuple[str, dict[str, Any]]]) -> CatalogContext:
    """Build cross-page suggestion context in one pass over the already-read shards.

    ``write_shards`` stores each shard's related list, so only shards made without
    one need the index.
    """
    records = [{**(shard.get("record") or {}), "slug": slug} for slug, shard in loaded]
    stored = all(isinstance(shard.get("related"), list) for _, shard in loaded)
    siblings = {
        str((shard.get("record") or {}).get("key") or ""): shard.get("siblings") or []
        for _, shard in loaded
    }
    return CatalogContext(
        related_index=RelatedIndex() if stored else build_related_index(records, siblings),
        categories_by_slug={record["slug"]: topical_categories(record) for record in records},
    )


def write_benchmark_pages(
    shard_dir: Path = DEFAULT_SHARD_DIR,
    output_dir: Path = DEFAULT_PAGES_DIR,
    bfe_labels_path: Path = LABELS_PATH,
    card_site_dir: Path | None = None,
) -> dict[str, Any]:
    """Render one static page per shard plus the directory page, atomically.

    With card_site_dir, also write /card/ and its link lookup there (#1018),
    from the shards and site chrome already loaded here.

    Fails loudly when the shard directory is missing or empty: an empty build
    must never silently wipe the published benchmark pages.
    """
    if not shard_dir.is_dir():
        raise FileNotFoundError(
            f"{shard_dir} holds no benchmark shards; run `benchmark-radar normalize-catalog` first"
        )
    shard_paths = sorted(shard_dir.glob("*.json"))
    if not shard_paths:
        raise ValueError(f"{shard_dir} holds no benchmark shards; refusing to write empty pages")

    staging = output_dir.with_name(output_dir.name + ".staging")
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)

    loaded = [_load_shard(path) for path in shard_paths]
    context = _catalog_context(loaded)
    context = CatalogContext(
        related_index=context.related_index,
        categories_by_slug=context.categories_by_slug,
        bfe_labels=labels_by_record(bfe_labels_path),
        primary_by_slug=primary_slugs(loaded),
    )
    context = replace(
        context,
        saturation_slugs=frozenset(saturation_groups(loaded, context.primary_by_slug)),
    )

    from .blog_shell import chrome_i18n_table, extract_site_chrome

    dashboard_html = (SITE_SOURCE_DIR / "index.html").read_text(encoding="utf-8")
    app_js = (SITE_SOURCE_DIR / "assets/app.js").read_text(encoding="utf-8")

    def page_chrome(active_path: str | None) -> tuple[str, str]:
        chrome = extract_site_chrome(dashboard_html, active_path=active_path)
        translations = chrome_i18n_table(chrome, app_js)
        header = (
            chrome.header
            + '<script id="chrome-i18n" type="application/json">'
            + json.dumps(translations, ensure_ascii=False).replace("<", "\\u003c")
            + '</script><script src="/assets/clarity.js" defer></script>'
            + '<script src="/assets/blog.js" defer></script>'
            + citation_json_script()
        )
        return header, chrome.footer

    header, footer = page_chrome("/saturation/")
    # The pages are rebuilt from fresh shards on every deploy, so the build
    # day is the snapshot their cite box names.
    snapshot = datetime.now(UTC).date().isoformat()
    entries: list[tuple[str, str]] = []
    for slug, shard in loaded:
        page_dir = staging / slug
        page_dir.mkdir(parents=True)
        (page_dir / "index.html").write_text(
            _page_html(slug, shard, context, header, footer, snapshot), encoding="utf-8"
        )
        name = _text(shard.get("record") or {}, "name") or slug
        entries.append((name, _canonical(slug)))

    # A record renamed from its importer's key (#1589) keeps its old address
    # as a forward, so links and search results that used it still arrive.
    live = {slug for slug, _ in loaded}
    for slug, shard in loaded:
        for former_key in (shard.get("record") or {}).get("former_keys") or []:
            former = slugify(str(former_key))
            if former in live or (staging / former).exists():
                continue
            (staging / former).mkdir(parents=True)
            (staging / former / "index.html").write_text(
                _forward_html(
                    slug,
                    _text(shard.get("record") or {}, "name") or slug,
                    context.primary_by_slug.get(slug),
                ),
                encoding="utf-8",
            )
    # Addresses from before the name-based slugs (#1537) forward too (#1106).
    pages = [{**(shard.get("record") or {}), "slug": slug} for slug, shard in loaded]
    current = {str(page["key"]): (page["slug"], page) for page in pages if page.get("key")}
    for former, key in sorted(legacy_benchmark_slugs(pages).items()):
        slug, record = current[key]
        if (staging / former).exists():
            continue
        (staging / former).mkdir(parents=True)
        (staging / former / "index.html").write_text(
            _forward_html(slug, _text(record, "name") or slug, context.primary_by_slug.get(slug)),
            encoding="utf-8",
        )

    entries.sort(key=lambda item: (item[0].lower(), item[1]))
    (staging / "index.html").write_text(_directory_html(entries, header, footer), encoding="utf-8")
    saturation_count = write_saturation_pages(
        loaded, output_dir.parent, context.primary_by_slug, *page_chrome("/saturation/")
    )

    if output_dir.exists():
        shutil.rmtree(output_dir)
    staging.rename(output_dir)
    report: dict[str, Any] = {
        "page_count": len(shard_paths),
        # Built and served, but noindex and left out of the sitemap (#1910).
        "noindex_count": sum(1 for _, shard in loaded if not is_indexable(shard)),
        "output_dir": output_dir,
        "saturation_page_count": saturation_count,
    }
    if card_site_dir is not None:
        from .card_page import write_card_page

        # /card/ belongs to no nav section, so none is marked current.
        card_header, card_footer = page_chrome(None)
        report["card"] = write_card_page(loaded, card_site_dir, card_header, card_footer, SITE_URL)
    return report
