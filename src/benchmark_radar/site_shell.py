"""Shared HTML escaping and schema helpers for generated app pages."""

from __future__ import annotations

import html
import json
from collections.abc import Iterable
from typing import Any

from .catalog import ARTIFACT_KEYED_SOURCES
from .feed import SITE_URL

# The reader-facing name of every score source. Shared because the dashboard
# seeds and the static benchmark pages both label the same partitions, and a
# page that calls a source `opencompass_hub` while the dashboard calls it
# OpenCompass Hub reads as two different catalogs.
SOURCE_LABELS = {
    "model_reports": "Model reports",
    "llm_stats": "LLM Stats",
    "artificial_analysis": "Artificial Analysis",
    "opencompass_hub": "OpenCompass Hub",
    # A snapshot of github.com/Claire1217/benchmark-radar, named for what it
    # indexes (#1661). One record names its own origin: see `artifact_origin`.
    "claire_radar": "arXiv/GitHub/HF index (snapshot)",
    "benchmark_saturation": "Benchmark Saturation",
    "aider": "Aider",
    "mteb": "MTEB",
    "harbor_hub": "Harbor Hub",
    "evalscope": "EvalScope",
    "huggingface_bench": "Hugging Face Hub",
    "huggingface_hub_stats": "Hugging Face Hub (benchmark tags)",
}

_ARTIFACT_ORIGINS = {"arxiv": "arXiv", "github": "GitHub", "huggingface": "Hugging Face"}


def artifact_origin(record: dict[str, Any]) -> str | None:
    """Where a record named after its own link comes from (#1589).

    A record keyed by its arXiv paper, GitHub repository or Hugging Face
    dataset names that origin rather than the feed that found it.
    """
    if record.get("source") not in ARTIFACT_KEYED_SOURCES:
        return None
    return _ARTIFACT_ORIGINS.get(str(record.get("key") or "").partition(":")[0])


def record_source_label(record: dict[str, Any]) -> str:
    """The source printed beside one record: its own origin, else its importer.

    Mirrors catalogSourceName in site/assets/app.js.
    """
    source = str(record.get("source") or "")
    return artifact_origin(record) or SOURCE_LABELS.get(source, source)


# The share card every generated page declares, the same tags site/index.html
# ships (issue #891). The size lets a consumer reserve the large preview on
# first fetch instead of falling back to a thumbnail, and twitter:image mirrors
# og:image for consumers that skip the og: namespace.
SHARE_CARD_URL = f"{SITE_URL}/assets/og-card.png"


def share_card_meta(image: str) -> str:
    """The share-card block for ``image``; a benchmark page passes its own card."""
    return f"""\
<meta property="og:image" content="{image}">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:image" content="{image}">"""


SHARE_CARD_META = share_card_meta(SHARE_CARD_URL)


def esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def json_ld(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True).replace("</", "<\\/")


def website_reference() -> dict[str, Any]:
    """Self-describing `WebSite` node for `isPartOf`.

    A bare `{"@id": ...}` only resolves where that node is defined. Only the
    homepage defines `#website`, so Search Console reports
    `Invalid object type for field "isPartOf"` on every generated page that
    links to it. Carrying the type inline makes the reference valid anywhere.
    """
    return {
        "@type": "WebSite",
        "@id": f"{SITE_URL}/#website",
        "name": "Benchmark Radar",
        "url": f"{SITE_URL}/",
    }


def organization_reference() -> dict[str, Any]:
    """Self-describing `Organization` node, for the same reason as above."""
    return {
        "@type": "Organization",
        "@id": f"{SITE_URL}/#organization",
        "name": "Benchmark Radar",
        "url": f"{SITE_URL}/",
    }


def breadcrumb_schema(*items: tuple[str, str], canonical: str) -> dict[str, Any]:
    return {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "@id": f"{canonical}#breadcrumb",
        "itemListElement": [
            {
                "@type": "ListItem",
                "position": position,
                "name": name,
                "item": url,
            }
            for position, (name, url) in enumerate(items, start=1)
        ],
    }


def webpage_schema(
    *, title: str, description: str, canonical: str, languages: Iterable[str] = ("en",)
) -> dict[str, Any]:
    return {
        "@context": "https://schema.org",
        "@type": "WebPage",
        "@id": canonical,
        "name": title,
        "url": canonical,
        "description": description,
        "inLanguage": list(languages),
        "isPartOf": website_reference(),
    }
