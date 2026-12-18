"""Static per-benchmark pages: one crawlable URL per benchmark (issue #424).

The dashboard provides collection-level views, while each catalog benchmark
still needs its own crawlable URL. Each per-benchmark shard already answers the
reader's questions about one benchmark, but only as JSON consumed by
JavaScript. This module renders that same evidence as plain HTML, one page per
slug, readable with JavaScript disabled. Every benchmark gets its own title,
description, canonical URL, and structured data, and the sitemap publishes all
of them.

The pages derive from the shards exactly as the shards derive from the crawl
CSVs, so they are generated and gitignored, never committed. The build calls
this right after `normalize-catalog` writes the shards, and the sitemap build
scans the same shard directory for the URLs to list. A page never invents
values: missing fields are omitted from the HTML, never shown as a zero, an
empty string, or the literal word for a missing value. Scores stay partitioned
by the source that reported them, the same rule the shards enforce in JSON.
"""

from __future__ import annotations

import hashlib
import html
import json
import re
import shutil
from collections import Counter, defaultdict
from dataclasses import dataclass, field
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
from .catalog import ARTIFACT_KEYED_SOURCES, slugify
from .citation import RECORD_CITE_LEAD, citation_json_script, cite_box, record_sentence
from .feed import SITE_URL
from .site_links import resource_link
from .site_shell import SHARE_CARD_META, SOURCE_LABELS, share_card_meta, website_reference

DEFAULT_SHARD_DIR = Path("site/data/benchmarks")
DEFAULT_PAGES_DIR = Path("site/benchmarks")
SITE_SOURCE_DIR = Path(__file__).resolve().parents[2] / "site"
SWE_GUIDE_PATH = "/guides/swe/"

# Lowercase, digits, and the two separators the shard writers use. Nothing
# else has ever appeared in a slug, and nothing else is safe in a URL.
_SAFE_SLUG = re.compile(r"[a-z0-9][a-z0-9_-]*")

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
_RELATED_LIMIT = 8
# Tags that describe a record's status rather than what it tests. Two pages that
# are both "Unsupported" in OpenCompass share nothing a reader came looking for.
# "uncategorized" is the placeholder domain of not-yet-curated model-card imports
# (#1506): it is never printed as a label, and sharing it makes no two pages related.
_NON_TOPICAL_CATEGORIES = frozenset(
    {
        "uncategorized",
        "Unsupported",
        "不支持",
        "Open-Source",
        "开源收录",
        "Official",
        "官方自建",
        "Co-Built",
        "合作共建",
        "Supported",
        "支持",
    }
)
# Repository URLs that host multiple distinct benchmark projects. Sharing a
# container monorepo does not indicate that two benchmarks are related.
_CONTAINER_MONOREPOS = frozenset(
    {
        "https://github.com/google-research/google-research",
    }
)
_DOCUMENT_LIMIT = 12
# 95% of the records that carry authors list 16 or fewer; the longest lists 379.
# Past the limit the fact names how many more the paper lists (#1108).
_AUTHOR_LIMIT = 16
# How a release date was established, for the bases that say more than
# "released" does. The answer links the evidence whatever the basis.
_DATE_EVIDENCE_PHRASES = {
    "paper_first_version": "the date of its paper's first version",
    "paper_publication": "the date its introducing paper was published",
    "release_announcement": "the date of its release announcement",
    "dataset_published": "the date its dataset was published",
    "first_public": "the date it first became public",
    "repo_created": "the date its repository was created",
}

# Dates that stand for a release: the page says the benchmark was released
# then. Any other basis (a paper, a dataset upload, a repository) is a date
# the record gives for the benchmark, and the page says only that.
_RELEASE_BASES = frozenset({"benchmark_release", "release_announcement", "first_public"})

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
    #1101 keeps the importer on the page instead; #1105 tracks consolidating
    same-benchmark pages.)
    """

    by_category: dict[str, tuple[tuple[str, str], ...]] = field(default_factory=dict)
    by_artifact: dict[str, tuple[tuple[str, str], ...]] = field(default_factory=dict)
    # BFE 1.0 labels keyed by exact record key (bfe.labels_by_record).
    bfe_labels: dict[str, dict[str, Any]] = field(default_factory=dict)


def _source_label(record: dict[str, Any]) -> str | None:
    source = _text(record, "source")
    if not source:
        return None
    return SOURCE_LABELS.get(source, source.replace("_", " "))


_ARTIFACT_ORIGINS = {"arxiv": "arXiv", "github": "GitHub", "huggingface": "Hugging Face"}


def _artifact_origin(record: dict[str, Any]) -> str | None:
    """Where a record named after its own link comes from (#1589).

    A record keyed by its arXiv paper, GitHub repository or Hugging Face
    dataset names that origin rather than the feed that found it.
    """
    if _text(record, "source") not in ARTIFACT_KEYED_SOURCES:
        return None
    kind = (_text(record, "key") or "").partition(":")[0]
    return _ARTIFACT_ORIGINS.get(kind)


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


def _forward_html(slug: str, name: str) -> str:
    """A page at a record's former address that sends the reader to the record."""
    target = f"/benchmarks/{slug}/"
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="robots" content="noindex">
<meta http-equiv="refresh" content="0; url={html.escape(target)}">
<link rel="canonical" href="{html.escape(_canonical(slug))}">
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


def _other_names(record: dict[str, Any]) -> list[str]:
    """The record's aliases, without repeats of its own name.

    An alias written in TeX (`M$^3$R-Bench`) is the source's raw string, kept
    in the record so search finds it (#1476). The page does not print it: the
    record's name is its readable form.
    """
    seen = {(_text(record, "name") or "").casefold()}
    others: list[str] = []
    for alias in _names(record, "aliases"):
        if "$" in alias:
            continue
        if alias.casefold() not in seen:
            seen.add(alias.casefold())
            others.append(alias)
    return others


def _name_list(names: list[str], limit: int) -> str:
    """The first `limit` names, then how many more there are."""
    shown = ", ".join(names[:limit])
    rest = len(names) - limit
    return f"{shown} and {rest} more" if rest > 0 else shown


def _sizes(record: dict[str, Any]) -> list[tuple[str, str | None, tuple[str, ...]]]:
    """(count, evidence URL, what it counts) for each recorded size, worded as
    the dynamic site words it (`catalogSizesBlock` in site/assets/app.js)."""
    found: list[tuple[str, str | None, tuple[str, ...]]] = []
    for size in record.get("sizes") or []:
        if not isinstance(size, dict):
            continue
        value, unit = size.get("value"), _text(size, "unit")
        if isinstance(value, bool) or not isinstance(value, int | float) or not unit:
            continue
        text = f"{value:,} {unit}"
        split = _text(size, "split")
        if split:
            text += f" · {split} split"
        measures = _text(size, "measures")
        # A count with no idea what it counts is worse than no number, so
        # `unclear` is printed rather than smoothed over.
        if measures and measures != "unclear":
            text += f" · counts the {measures.replace('_', ' ')}"
        else:
            text += " · what it counts is unclear"
        counted = (unit, split or "", measures or "")
        found.append((text, _http_url(size.get("evidence_url")), counted))
    return found


def _licences(record: dict[str, Any]) -> list[tuple[str, str]]:
    openness = record.get("openness") or {}
    return [
        (label, value)
        for label, value in (
            ("Code licence", _text(openness, "code_license")),
            ("Data licence", _text(openness, "data_license")),
        )
        if value
    ]


def _donor(record: dict[str, Any], field_name: str) -> str:
    """The source whose card gave this record `field_name`, or "".

    A record with no identity of its own can take one from a reviewed
    equivalent (`identity_inheritance`, #262). The page then names that card,
    as the dashboard does, so a borrowed value never reads as this source's.
    """
    inheritance = record.get("identity_inheritance") or {}
    if field_name not in (inheritance.get("fields") or []):
        return ""
    source = str(inheritance.get("donor_source") or "")
    return SOURCE_LABELS.get(source, source.replace("_", " "))


def _from_donor(record: dict[str, Any], field_name: str) -> str:
    donor = _donor(record, field_name)
    if not donor:
        return ""
    return f" This comes from the {_esc(donor)} card, which a review matched to this benchmark."


def _facts(record: dict[str, Any]) -> list[tuple[str, str]]:
    facts: list[tuple[str, str]] = []
    other_names = _other_names(record)
    if other_names:
        facts.append(("Also known as", " · ".join(other_names)))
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
    languages = _names(record, "languages")
    if languages:
        facts.append(("Languages", ", ".join(languages)))
    licence_donor = _donor(record, "openness")
    facts.extend(
        (label, f"{value} (from the {licence_donor} card)" if licence_donor else value)
        for label, value in _licences(record)
    )
    openness = record.get("openness") or {}
    status = openness.get("status")
    if isinstance(status, str) and status:
        facts.append(("Openness", status))
    origin = _artifact_origin(record)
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


def _http_url(value: Any) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    clean = value.strip()
    try:
        parsed = urlsplit(clean)
    except ValueError:
        return None
    return clean if parsed.scheme in {"http", "https"} and parsed.netloc else None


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
        f"<section><h2>Independent audits of {_esc(name)}</h2>"
        f'<ul class="links">{"".join(items)}</ul></section>'
    )


def _tie_break(slug: str, other: str) -> str:
    """A stable per-page order among equally related neighbours.

    Sorting ties by name made every page in a category link to the same
    alphabetical head, so a few hundred pages took every link and over 90% of
    pages had none (issue #673). A digest of the pair is reproducible across
    builds yet spreads equal candidates evenly.
    """
    return hashlib.sha256(f"{slug}\x00{other}".encode()).hexdigest()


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


def _release_answer(name: str, record: dict[str, Any]) -> str | None:
    released = _text(record, "released")
    if not released:
        return None
    reference = record.get("released_reference") or {}
    # A reviewed override states its basis beside the date, not in a reference.
    basis = reference.get("basis") or record.get("released_basis")
    phrase = _DATE_EVIDENCE_PHRASES.get(basis)
    if basis and basis not in _RELEASE_BASES:
        answer = f"The record dates {_esc(name)} to {_esc(released)}"
    else:
        answer = f"{_esc(name)} was released on {_esc(released)}"
    answer += f", {phrase}." if phrase else "."
    # The reviewer's own note on the date, printed as written.
    note = _text(reference, "note")
    if note:
        answer += f" {_esc(note)}"
    answer += _from_donor(record, "released")
    return answer + _evidence_link(_http_url(reference.get("source_url")), "Date evidence")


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
        sentences.append(f"Publisher on record: {_esc(_publisher_fact(record) or '')}.")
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
    sources = sorted(source for source in scores_by_source if scores_by_source[source].get("rows"))
    rows = sum(len(scores_by_source[source]["rows"]) for source in sources)
    if not rows:
        return None
    answer = f"Benchmark Radar has {_counted(rows, 'reported score')} for {_esc(name)}"
    models = (record.get("evidence_summary") or {}).get("model_count")
    if isinstance(models, int) and not isinstance(models, bool) and models > 0:
        answer += f", for {_counted(models, 'model')}"
    answer += f", from {_esc(_join_words([SOURCE_LABELS.get(s, s) for s in sources]))}."
    return f"{answer} Each one is listed above with a link to its evidence."


def _licence_evidence(record: dict[str, Any]) -> tuple[list[str], list[str]]:
    """(data licence evidence, reviewed evidence) as URLs.

    Two builders fill `openness.evidence`. The OpenCompass one stores objects:
    where the data was found, and the data licence it read, the only one that
    carries a `value`. Neither is evidence of a code licence, and where the
    data was found is not evidence of any licence. A reviewed override stores
    plain URLs, the README or dataset card its reviewer read.
    """
    openness = record.get("openness") or {}
    data: list[str] = []
    reviewed: list[str] = []
    for item in openness.get("evidence") or []:
        if isinstance(item, dict):
            if not item.get("value") or not _text(openness, "data_license"):
                continue
            url, bucket = _http_url(item.get("evidence_url")), data
        else:
            url, bucket = _http_url(item), reviewed
        if url and url not in data + reviewed:
            bucket.append(url)
    return data, reviewed


def _host_link(url: str, label: str) -> str:
    return _evidence_link(url, f"{label} ({(urlsplit(url).hostname or '').removeprefix('www.')})")


def _licence_answer(record: dict[str, Any]) -> str | None:
    licences = _licences(record)
    if not licences:
        return None
    data_evidence, reviewed = _licence_evidence(record)
    sentences = []
    for label, value in licences:
        sentence = f"{label} on record: {_esc(value)}."
        if label == "Data licence":
            sentence += "".join(_host_link(url, "Data licence evidence") for url in data_evidence)
        sentences.append(sentence)
    answer = " ".join(sentences) + _from_donor(record, "openness")
    return answer + "".join(_host_link(url, "Reviewed evidence") for url in reviewed)


def _size_answer(slug: str, record: dict[str, Any]) -> str | None:
    sizes = _sizes(record)
    if not sizes:
        return None
    # A dataset with subsets can record one size per subset and split without
    # the subset's name, and a README can repeat a viewer count. Sizes that read
    # the same cannot be told apart in a list, so each such group is one line
    # that counts them and links the record's data, which holds every one. A
    # size that reads differently from every other is listed with its evidence.
    counted = Counter(what for _, _, what in sizes)
    data = f"{SITE_URL}/data/benchmarks/{slug}.json"
    items: list[str] = []
    grouped: set[tuple[str, ...]] = set()
    for text, url, what in sizes:
        if counted[what] == 1:
            items.append(f"<li>{_esc(text)}{_evidence_link(url, 'evidence')}</li>")
        elif what not in grouped:
            grouped.add(what)
            reads = text.split(" · ", 1)[1] if " · " in text else ""
            items.append(
                f"<li>{counted[what]:,} sizes in {_esc(what[0])}"
                + (f" · {_esc(reads)}" if reads else "")
                + "</li>"
            )
    notes: list[str] = []
    if grouped:
        notes.append(
            "Where several sizes read the same, the record does not say how they differ. "
            f'<a href="{_esc(data)}">This record\'s data</a> lists every one.'
        )
    donor = _from_donor(record, "sizes")
    if donor:
        notes.append(donor.strip())
    note = f"<p>{' '.join(notes)}</p>" if notes else ""
    return f'<ul class="links">{"".join(items)}</ul>{note}'


def _questions_section(
    slug: str, name: str, record: dict[str, Any], scores_by_source: dict[str, Any]
) -> str:
    """The questions people search a benchmark for, answered from the record (#1108).

    Every answer is a fact the shard holds, with the evidence link the shard
    holds for it. A question the record cannot answer is left out, so a page
    never says that something is unknown, and nothing here is written prose
    about the benchmark. Where the paper, code and dataset are is already
    answered by the links section, which lists each destination once.
    """
    candidates = (
        (f"When was {name} released?", _release_answer(name, record)),
        (f"Who made {name}?", _makers_answer(record)),
        (
            f"How many scores are on record for {name}?",
            _scores_answer(name, record, scores_by_source),
        ),
        (f"What licence is {name} under?", _licence_answer(record)),
        (f"How big is {name}?", _size_answer(slug, record)),
    )
    answered = "".join(
        f"<h3>{_esc(question)}</h3>{answer if answer.startswith('<ul') else f'<p>{answer}</p>'}"
        for question, answer in candidates
        if answer
    )
    if not answered:
        return ""
    return (
        f'<section class="record-questions"><h2>Questions about {_esc(name)}</h2>'
        f"{answered}</section>"
    )


def _related_section(slug: str, record: dict[str, Any], context: CatalogContext) -> str:
    """Neighbouring benchmarks, ranked by the evidence they share, as real links.

    Without this every benchmark page is a leaf: reachable from the directory
    and from nowhere else. A page that cites the same paper, repository or
    dataset ranks first; then pages sharing categories, where a rare category
    says more than a catch-all one. Status tags relate nothing.
    """
    shared_artifacts: dict[str, int] = defaultdict(int)
    names: dict[str, str] = {}
    for _, _, url in _artifacts(record):
        for name, other in context.by_artifact.get(url, ()):
            shared_artifacts[other] += 1
            names[other] = name
    overlap: dict[str, float] = defaultdict(float)
    has_category_overlap: dict[str, bool] = {}
    categories = sorted({str(item) for item in record.get("categories") or []})
    for category in categories:
        if category in _NON_TOPICAL_CATEGORIES:
            continue
        members = context.by_category.get(category, ())
        for name, other in members:
            overlap[other] += 1.0 / len(members)
            names[other] = name
            has_category_overlap[other] = True
    names.pop(slug, None)
    if not names:
        return ""
    ranked = sorted(
        names,
        key=lambda other: (
            -shared_artifacts.get(other, 0),
            -overlap.get(other, 0.0),
            _tie_break(slug, other),
        ),
    )
    items = "".join(
        f'<li><a href="{_canonical(other)}">{_esc(names[other])}</a></li>'
        for other in ranked[:_RELATED_LIMIT]
    )
    # Use a neutral heading when matches are artifact-only or mixed
    top_has_category = has_category_overlap.get(ranked[0], False) if ranked else False
    if top_has_category:
        words = _category_words(record)
        heading = f"Related {words} benchmarks" if words else "Related benchmarks"
    else:
        heading = "Related benchmarks"
    return f'<section><h2>{_esc(heading)}</h2><ul class="links">{items}</ul></section>'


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
    if scores:
        scores_html = (
            f"<section><h2>{_esc(name)} results and reported scores</h2>{scores}"
            '<p class="caveat">Scores are partitioned by the source that reported '
            "them and are never merged into a single cross-source ranking, because "
            "the sources measure different things and say so.</p></section>"
        )
    else:
        scores_html = (
            '<p class="caveat">No reported scores are on record for this benchmark yet.</p>'
        )
    body = (
        # The h1 already names the benchmark, so the overview needs no heading.
        f"<section>{_curation_status(record, context)}"
        f'<p class="lede">{_esc(overview)}</p>'
        f"<dl>{facts}</dl></section>"
        f"{_bfe_section(record, context)}"
        f"{_provenance_section(record)}"
        f"{_artifacts_section(name, artifacts)}"
        f"{scores_html}"
        f"{_benchmark_cite_box(name, canonical, snapshot)}"
        f"{_documents_section(name, record)}"
        f"{_audits_section(name, record)}"
        f"{_questions_section(slug, name, record, scores_by_source)}"
        f"{_related_section(slug, record, context)}"
    )
    body = re.sub(
        r"(<table\b.*?</table>)",
        r'<div class="record-table-scroll" tabindex="0" role="region" aria-label="Reported scores">'
        r"\1</div>",
        body,
        flags=re.S,
    )
    jsonld = _webpage_jsonld(slug, name, description, title, record, artifacts)
    interactive = f"{SITE_URL}/saturation/?lfrontier={slug}"
    bfe_css = '<link rel="stylesheet" href="/assets/bfe.css">\n' if "record-bfe" in body else ""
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


def benchmark_slugs(shard_dir: Path) -> list[str]:
    """Stable sorted slugs of every shard, for the sitemap."""
    if not shard_dir.is_dir():
        return []
    return sorted(path.stem for path in shard_dir.glob("*.json"))


def _is_calendar_date(value: str) -> bool:
    """True only for a real `YYYY-MM-DD` day.

    Shape alone is not enough: `2023-02-29` matches the pattern and would reach
    structured data as an invalid `datePublished`. The round trip also rejects the forms
    `date.fromisoformat` accepts but our date fields do not, such as
    `20230101`.
    """
    try:
        return date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def benchmark_sitemap_entries(shard_dir: Path) -> list[tuple[str, str | None]]:
    """Benchmark paths without lastmod until page-change dates are tracked.

    Release and score dates describe the evidence, not the page's last
    significant change. A rebuild timestamp does not establish that either.
    """
    return [(f"/benchmarks/{slug}/", None) for slug in benchmark_slugs(shard_dir)]


def benchmark_page_urls(shard_dir: Path) -> list[str]:
    """Canonical benchmark page URLs in stable slug order."""
    return [_canonical(slug) for slug in benchmark_slugs(shard_dir)]


def _catalog_context(loaded: list[tuple[str, dict[str, Any]]]) -> CatalogContext:
    """Collect the two cross-page facts, in one pass over the already-read shards."""
    by_category: dict[str, list[tuple[str, str]]] = defaultdict(list)
    by_artifact: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for slug, shard in loaded:
        record = shard.get("record") or {}
        name = _text(record, "name")
        if not name:
            continue
        for category in dict.fromkeys(str(item) for item in record.get("categories") or []):
            by_category[category].append((name, slug))
        for _, _, url in _artifacts(record):
            if url in _CONTAINER_MONOREPOS:
                continue
            by_artifact[url].append((name, slug))
    return CatalogContext(
        by_category={category: tuple(members) for category, members in by_category.items()},
        by_artifact={
            url: tuple(members) for url, members in by_artifact.items() if len(members) > 1
        },
    )


def write_benchmark_pages(
    shard_dir: Path = DEFAULT_SHARD_DIR,
    output_dir: Path = DEFAULT_PAGES_DIR,
    bfe_labels_path: Path = LABELS_PATH,
) -> dict[str, Any]:
    """Render one static page per shard plus the directory page, atomically.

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
        by_category=context.by_category,
        by_artifact=context.by_artifact,
        bfe_labels=labels_by_record(bfe_labels_path),
    )

    from .blog_shell import chrome_i18n_table, extract_site_chrome

    dashboard_path = SITE_SOURCE_DIR / "index.html"
    chrome = extract_site_chrome(
        dashboard_path.read_text(encoding="utf-8"), active_path="/saturation/"
    )
    translations = chrome_i18n_table(
        chrome, (SITE_SOURCE_DIR / "assets/app.js").read_text(encoding="utf-8")
    )
    header = (
        chrome.header
        + '<script id="chrome-i18n" type="application/json">'
        + json.dumps(translations, ensure_ascii=False).replace("<", "\\u003c")
        + '</script><script src="/assets/clarity.js" defer></script>'
        + '<script src="/assets/blog.js" defer></script>'
        + citation_json_script()
    )
    # The pages are rebuilt from fresh shards on every deploy, so the build
    # day is the snapshot their cite box names.
    snapshot = datetime.now(UTC).date().isoformat()
    entries: list[tuple[str, str]] = []
    for slug, shard in loaded:
        page_dir = staging / slug
        page_dir.mkdir(parents=True)
        (page_dir / "index.html").write_text(
            _page_html(slug, shard, context, header, chrome.footer, snapshot), encoding="utf-8"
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
                _forward_html(slug, _text(shard.get("record") or {}, "name") or slug),
                encoding="utf-8",
            )

    entries.sort(key=lambda item: (item[0].lower(), item[1]))
    (staging / "index.html").write_text(
        _directory_html(entries, header, chrome.footer), encoding="utf-8"
    )

    if output_dir.exists():
        shutil.rmtree(output_dir)
    staging.rename(output_dir)
    return {"page_count": len(shard_paths), "output_dir": output_dir}
