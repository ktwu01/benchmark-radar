"""/card/: paste a benchmark's link, get its share card (#1018).

Every catalog benchmark already has a share card at /cards/<slug>.png (#671),
but an author holding only their paper, repository or dataset link had no way
to reach it: catalog search indexes names and descriptions, not links. This
writes a lookup from each benchmark's own paper, repository and dataset links
to its slug, and the page that resolves a pasted link through it
(site/assets/card-lookup.js).

Keys are arxiv:<id>, gh:<owner>/<repo> and hf:<owner>/<dataset>, computed by
lookup_key from each artifact's URL rather than read from its stored id, which
is not always in that spelling. lookup_key and linkKey in card-lookup.js are
one rule on both sides, so whatever spelling a benchmark's own link uses, the
same paper, repository or dataset pasted any other way finds it. It is looser
than catalog.artifact_identifier on purpose: that parser decides identity, and
rejects a path inside a repository, while a lookup only has to recognise a
link. Every artifact a record lists is looked up, whatever kind the importer
gave it (model-report importers call a Hugging Face dataset a website).
link_groups labels each as the record's own or as one it only lists, such as
a paper an OpenCompass README cites, and the page shows both, its own first,
so no listed link is hidden. Evidence links live elsewhere in the record and
never count. One link can belong to several benchmarks (a suite paper, a
monorepo), and the page shows all of them.

A link that is not in the catalog gets no card: the page points to the
add-a-benchmark form instead of drawing one for a record nobody has reviewed.
"""

from __future__ import annotations

import html
import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

CARD_PAGE_PATH = "/card/"
LOOKUP_PATH = "data/card-lookup.json"
SUBMIT_URL = "https://github.com/ktwu01/benchmark-radar/issues/new?template=submit-benchmark.yml"
_ARXIV_ID = re.compile(r"(\d{4}\.\d{4,5})(?:v\d+)?")
_SCHEME = re.compile(r"[a-z][a-z0-9+.-]*://", re.IGNORECASE)
# Pages under a Hugging Face dataset. After datasets/<name>, one of these
# means a legacy one-part name (squad/viewer), not an owner and a name.
HF_DATASET_PAGES = frozenset(
    {"viewer", "tree", "blob", "resolve", "raw", "discussions", "commits", "edit", "settings"}
)
_DESCRIPTION = (
    "Paste your benchmark's arXiv, Hugging Face or GitHub link and get its "
    "Benchmark Radar share card, ready to download or post."
)


def lookup_key(link: str) -> str | None:
    """The lookup key of a paper, repository or dataset link; linkKey in JS."""
    text = str(link or "").strip()
    bare = re.sub(r"^arxiv:\s*", "", text, flags=re.IGNORECASE)
    if match := _ARXIV_ID.fullmatch(bare):
        return f"arxiv:{match.group(1)}"
    try:
        parsed = urlsplit(text if _SCHEME.match(text) else f"https://{text}")
        host = (parsed.hostname or "").lower().removeprefix("www.")
    except ValueError:
        return None
    parts = [part for part in parsed.path.split("/") if part]
    if host in ("arxiv.org", "export.arxiv.org"):
        if len(parts) < 2 or parts[0] not in ("abs", "pdf", "html"):
            return None
        match = _ARXIV_ID.fullmatch(re.sub(r"\.pdf$", "", parts[1], flags=re.IGNORECASE))
        return f"arxiv:{match.group(1)}" if match else None
    if host in ("huggingface.co", "hf.co"):  # hf.co is its short domain
        if len(parts) >= 2 and parts[0] == "papers":
            match = _ARXIV_ID.fullmatch(parts[1])
            return f"arxiv:{match.group(1)}" if match else None
        if len(parts) >= 2 and parts[0] == "datasets":
            # Legacy datasets have one-part names (squad, financial_phrasebank).
            if len(parts) == 2 or parts[2] in HF_DATASET_PAGES:
                return f"hf:{parts[1]}".lower()
            return f"hf:{parts[1]}/{parts[2]}".lower()
        return None
    if host == "github.com" and len(parts) >= 2:
        repo = re.sub(r"\.git$", "", parts[1], flags=re.IGNORECASE)
        return f"gh:{parts[0]}/{repo}".lower()
    return None


def _artifact_key(artifact: dict[str, Any]) -> str | None:
    """An artifact's key from its URL, else from its stored id.

    A few URLs are evidence locators rather than the link itself (a shields.io
    badge, identifiers.org, a trailing full stop) while the id still names the
    paper, as in VKnowU's arxiv:2511.20272.
    """
    if key := lookup_key(str(artifact.get("url") or "")):
        return key
    identifier = str(artifact.get("id") or "").strip()
    if identifier.lower().startswith("arxiv:"):
        return lookup_key(identifier)
    if re.fullmatch(r"(?:gh|hf):[^/\s]+/[^/\s]+", identifier, flags=re.IGNORECASE):
        return identifier.lower()
    return None


def link_groups(record: dict[str, Any]) -> tuple[set[str], set[str]]:
    """A record's link keys, split into its own and the others it lists.

    Nothing is dropped: every link a record lists is in one group or the
    other, and the page shows both, its own first. The split only decides the
    label. Each kind (paper, repository, dataset) is judged on its own. If the
    importer marked any artifact of a kind as ``declared`` (an OpenCompass hub
    card links to it), the declared ones are its own and the rest are listed:
    a README can cite GPT-3, or an older paper of the same benchmark. Without
    a mark, one artifact is its own, and so are several repositories or
    datasets (LiveBench's eight datasets). Of several unmarked papers, the one
    the release date was read from is its own and the rest are listed.
    """
    by_kind: dict[str, list[tuple[dict[str, Any], str]]] = {}
    for artifact in record.get("artifacts") or []:
        if key := _artifact_key(artifact):
            by_kind.setdefault(str(artifact.get("kind") or ""), []).append((artifact, key))
    released = lookup_key(str((record.get("released_reference") or {}).get("source_url") or ""))
    own: set[str] = set()
    every: set[str] = set()
    for kind, entries in by_kind.items():
        every.update(key for _, key in entries)
        if any(artifact.get("declared") for artifact, _ in entries):
            own.update(key for artifact, key in entries if artifact.get("declared"))
        elif kind == "paper" and len({key for _, key in entries}) > 1:
            own.update(key for _, key in entries if key == released)
        else:
            own.update(key for _, key in entries)
    return own, every - own


def card_lookup(loaded: list[tuple[str, dict[str, Any]]]) -> dict[str, Any]:
    """Map each link key to the benchmarks that name it as their own
    (``keys``) and to those that only list it (``linked``)."""
    own_by_key: dict[str, list[str]] = {}
    linked_by_key: dict[str, list[str]] = {}
    names: dict[str, str] = {}
    for slug, shard in loaded:
        record = shard.get("record") or {}
        own, linked = link_groups(record)
        if not own and not linked:
            continue
        names[slug] = str(record.get("name") or slug)
        for key in own:
            own_by_key.setdefault(key, []).append(slug)
        for key in linked:
            linked_by_key.setdefault(key, []).append(slug)

    def ordered(groups: dict[str, list[str]]) -> dict[str, list[str]]:
        return {
            key: sorted(slugs, key=lambda slug: (names[slug].lower(), slug))
            for key, slugs in sorted(groups.items())
        }

    return {
        "schema_version": 2,
        "keys": ordered(own_by_key),
        "linked": ordered(linked_by_key),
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
        "key_count": len(set(lookup["keys"]) | set(lookup["linked"])),
        "benchmark_count": len(lookup["names"]),
        "lookup_path": lookup_path,
        "page_path": page,
    }
