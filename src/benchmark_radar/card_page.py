"""/card/: paste a benchmark's link, get its share card (#1018).

Every catalog benchmark already has a share card at /cards/<slug>.png (#671),
but an author holding only their paper, repository or dataset link had no way
to reach it: catalog search indexes names and descriptions, not links. This
writes a lookup from each benchmark's own paper, repository and dataset links
to its slug, and the page that resolves a pasted link through it
(site/assets/card-lookup.js).

Keys are `catalog.artifact_identifier` spellings (arxiv:<id>, gh:<owner>/<repo>,
hf:<owner>/<dataset>), computed from each artifact's URL rather than read from
its stored id, which is not always in that spelling. Only a benchmark's own
artifacts count, never evidence links, so a link resolves to the benchmark it
belongs to. One link can belong to several benchmarks (a suite paper, a
monorepo), and the page shows all of them.

A link that is not in the catalog gets no card: the page points to the
add-a-benchmark form instead of drawing one for a record nobody has reviewed.
"""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any

from .catalog import artifact_identifier

CARD_PAGE_PATH = "/card/"
LOOKUP_PATH = "data/card-lookup.json"
SUBMIT_URL = "https://github.com/ktwu01/benchmark-radar/issues/new?template=submit-benchmark.yml"
_OWN_ARTIFACT_KINDS = frozenset({"paper", "repo", "dataset"})
_DESCRIPTION = (
    "Paste your benchmark's arXiv, Hugging Face or GitHub link and get its "
    "Benchmark Radar share card, ready to download or post."
)


def card_lookup(loaded: list[tuple[str, dict[str, Any]]]) -> dict[str, Any]:
    """Map each benchmark's own link keys to the slugs that cite them."""
    keys: dict[str, list[str]] = {}
    names: dict[str, str] = {}
    for slug, shard in loaded:
        record = shard.get("record") or {}
        mine = {
            key
            for artifact in record.get("artifacts") or []
            if artifact.get("kind") in _OWN_ARTIFACT_KINDS
            and (key := artifact_identifier(str(artifact.get("url") or "")))
        }
        if not mine:
            continue
        names[slug] = str(record.get("name") or slug)
        for key in mine:
            keys.setdefault(key, []).append(slug)
    for slugs in keys.values():
        slugs.sort(key=lambda slug: (names[slug].lower(), slug))
    return {
        "schema_version": 1,
        "keys": dict(sorted(keys.items())),
        "names": dict(sorted(names.items())),
    }


def card_page_html(header: str, footer: str, site_url: str) -> str:
    canonical = f"{site_url}{CARD_PAGE_PATH}"
    title = "Get your benchmark's share card · Benchmark Radar"
    esc = html.escape
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="description" content="{esc(_DESCRIPTION)}">
<meta name="robots" content="index,follow,max-image-preview:large">
<title>{esc(title)}</title>
<link rel="canonical" href="{canonical}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="Benchmark Radar">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(_DESCRIPTION)}">
<meta property="og:url" content="{canonical}">
<link rel="stylesheet" href="/assets/styles.css">
<link rel="stylesheet" href="/assets/design-system.css">
<style>
  .card-lookup-form {{ display: flex; flex-wrap: wrap; gap: 0.5rem; margin: 1rem 0; }}
  .card-lookup-form input {{ flex: 1 1 22rem; min-width: 0; padding: 0.5rem 0.75rem; }}
  .card-lookup-results {{ list-style: none; padding: 0; display: grid; gap: 1.5rem; }}
  .card-lookup-results img {{ display: block; width: 100%; max-width: 600px; height: auto;
    border: 1px solid var(--border, #ddd); border-radius: 8px; }}
</style>
</head>
<body class="record-page">
<a class="skip-link" href="#main-content">Skip to content</a>
{header}
<main id="main-content" tabindex="-1">
  <h1>Get your benchmark's share card</h1>
  <p class="lede">Paste the arXiv paper, Hugging Face dataset or GitHub repository
    of a benchmark in the catalog to get its card, ready to download or post.</p>
  <form class="card-lookup-form" data-card-lookup hidden>
    <label class="visually-hidden" for="card-link">Benchmark link</label>
    <input id="card-link" name="link" type="text" inputmode="url" autocomplete="off"
      placeholder="https://arxiv.org/abs/2602.16763" required>
    <button type="submit" class="secondary-link">Find card</button>
  </form>
  <p data-card-status role="status" aria-live="polite"></p>
  <ul class="card-lookup-results" data-card-results></ul>
  <noscript><p>This page needs JavaScript. Every benchmark page in the
    <a href="/benchmarks/">benchmark directory</a> has its card too.</p></noscript>
  <p>Not in the catalog yet? <a href="{SUBMIT_URL}">Submit your benchmark</a>,
    and its card appears once it is added.</p>
</main>
{footer}
<script src="/assets/card-lookup.js" type="module"></script>
</body>
</html>
"""


def write_card_page(
    loaded: list[tuple[str, dict[str, Any]]],
    site_dir: Path,
    header: str,
    footer: str,
    site_url: str,
) -> dict[str, Any]:
    """Write site/data/card-lookup.json and site/card/index.html."""
    lookup = card_lookup(loaded)
    lookup_path = site_dir / LOOKUP_PATH
    lookup_path.parent.mkdir(parents=True, exist_ok=True)
    lookup_path.write_text(
        json.dumps(lookup, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )
    page = site_dir / CARD_PAGE_PATH.strip("/") / "index.html"
    page.parent.mkdir(parents=True, exist_ok=True)
    page.write_text(card_page_html(header, footer, site_url), encoding="utf-8")
    return {
        "key_count": len(lookup["keys"]),
        "benchmark_count": len(lookup["names"]),
        "lookup_path": lookup_path,
        "page_path": page,
    }
