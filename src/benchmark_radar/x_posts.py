"""Public X (Twitter) benchmark attention collector with free and API backends.

X posts enter Benchmark Radar's public attention layer (`attention.x`), never
scored primary evidence (`sources:`), and never use behind-login session cookies
or browser scraping.

Supported `provider` modes:
- `auto` (default): picks the first configured search backend in order:
  `twitterapi_io` -> `socialdata` -> `x_api_v2` -> `rsshub` -> `free_public`.
- `free_public`: zero-cost two-stage pipeline requiring no X credentials:
  discovers public `x.com/<handle>/status/<id>` links from Hacker News Algolia
  (stories and comments), GitHub Search (`GITHUB_TOKEN` when present), and
  Brave Web Search (`BRAVE_API_KEY` when present), then hydrates live status
  JSON through `api.fxtwitter.com`.
- `brave_fxtwitter`: Brave Web Search `site:x.com` discovery + FxTwitter
  hydration (`BRAVE_API_KEY`).
- `twitterapi_io`: `api.twitterapi.io/twitter/tweet/advanced_search`
  (`TWITTERAPI_IO_KEY`).
- `socialdata`: `api.socialdata.tools/twitter/search` (`SOCIALDATA_API_KEY`).
- `x_api_v2`: official `api.x.com/2/tweets/search/recent` (`X_BEARER_TOKEN`).
- `rsshub`: self-hosted RSSHub `/twitter/search/...` and `/twitter/user/...`
  (`X_RSSHUB_BASE_URL`).
"""

from __future__ import annotations

import html
import os
import re
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from typing import Any
from urllib.parse import parse_qs, quote, urlsplit

from .http import get_json, get_text

TWITTERAPI_IO_SEARCH_URL = "https://api.twitterapi.io/twitter/tweet/advanced_search"
SOCIALDATA_SEARCH_URL = "https://api.socialdata.tools/twitter/search"
X_API_V2_RECENT_SEARCH_URL = "https://api.x.com/2/tweets/search/recent"
HN_SEARCH_BY_DATE_URL = "https://hn.algolia.com/api/v1/search_by_date"
HN_SEARCH_RELEVANCE_URL = "https://hn.algolia.com/api/v1/search"
GITHUB_ISSUES_SEARCH_URL = "https://api.github.com/search/issues"
GITHUB_CODE_SEARCH_URL = "https://api.github.com/search/code"
BRAVE_WEB_SEARCH_URL = "https://api.search.brave.com/res/v1/web/search"
DEFAULT_FXTWITTER_BASE_URL = "https://api.fxtwitter.com"

PROVIDER_ORDER = (
    "twitterapi_io",
    "socialdata",
    "x_api_v2",
    "rsshub",
    "free_public",
)
VALID_PROVIDERS = frozenset({*PROVIDER_ORDER, "brave_fxtwitter", "auto"})

STATUS_URL_RE = re.compile(
    r"https?://(?:www\.|mobile\.)?(?:x|twitter)\.com/"
    r"([A-Za-z0-9_]{1,15}|i(?:/web)?)/status/(\d{1,25})",
    re.IGNORECASE,
)
RAW_HTTP_URL_RE = re.compile(r"https?://[^\s<>()\"']+", re.IGNORECASE)
TCO_PLACEHOLDER_RE = re.compile(r"https?://t\.co/[A-Za-z0-9]+", re.IGNORECASE)

_INTERNAL_X_HOSTS = frozenset(
    {
        "x.com",
        "twitter.com",
        "mobile.x.com",
        "mobile.twitter.com",
        "t.co",
        "pic.x.com",
        "pic.twitter.com",
        "pbs.twimg.com",
        "video.twimg.com",
        "fxtwitter.com",
        "api.fxtwitter.com",
        "vxtwitter.com",
        "api.vxtwitter.com",
        "fixupx.com",
    }
)

_NON_REPO_GITHUB_OWNERS = frozenset(
    {
        "about",
        "account",
        "apps",
        "blog",
        "collections",
        "contact",
        "customer-stories",
        "enterprise",
        "events",
        "explore",
        "features",
        "gist",
        "issues",
        "login",
        "marketplace",
        "new",
        "notifications",
        "orgs",
        "organizations",
        "pricing",
        "pulls",
        "readme",
        "search",
        "security",
        "settings",
        "signup",
        "site",
        "sponsors",
        "team",
        "topics",
        "trending",
    }
)

DEFAULT_AI_CONTEXT_TERMS = (
    "ai",
    "llm",
    "llms",
    "model",
    "models",
    "gpt",
    "claude",
    "gemini",
    "llama",
    "qwen",
    "deepseek",
    "mistral",
    "grok",
    "o1",
    "o3",
    "o4",
    "sonnet",
    "opus",
    "haiku",
    "agent",
    "agents",
    "agentic",
    "reasoning",
    "multimodal",
    "vlm",
    "openai",
    "anthropic",
    "deepmind",
    "huggingface",
    "arxiv",
    "openreview",
    "language model",
    "foundation model",
    "rlhf",
    "post-training",
    "pretraining",
    "pre-training",
    "inference",
    "tokens",
    "prompt",
    "transformer",
    "kimi",
    "minimax",
    "glm",
    "ernie",
)

JsonFetcher = Callable[..., Any]
TextFetcher = Callable[..., str]


def _default_json_fetcher(
    url: str,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> Any:
    return get_json(url, params=params, headers=headers, attempts=2, timeout=15.0)


def _default_text_fetcher(
    url: str,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> str:
    return get_text(url, params=params, headers=headers, attempts=2, timeout=15.0)


class _AnchorAndTextParser(HTMLParser):
    """Extract plain text and `<a href>` links from RSS/Atom HTML descriptions."""

    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self.links: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"br", "p", "div", "li"}:
            self.parts.append("\n")
        elif tag == "a":
            href = (dict(attrs).get("href") or "").strip()
            if href.startswith(("https://", "http://")):
                self.links.append(href)

    def handle_data(self, data: str) -> None:
        self.parts.append(data)

    def plain_text(self) -> str:
        return html.unescape("".join(self.parts)).strip()


def parse_x_time(value: Any) -> datetime | None:
    """Parse Unix epoch seconds, ISO-8601, or X RFC-2822 dates without inventing a time."""
    if value is None or value == "" or isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        try:
            return datetime.fromtimestamp(float(value), tz=UTC)
        except (OSError, OverflowError, ValueError):
            return None
    text = str(value).strip()
    if not text:
        return None
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        try:
            return datetime.fromtimestamp(float(text), tz=UTC)
        except (OSError, OverflowError, ValueError):
            return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=UTC)
        return parsed.astimezone(UTC)
    except ValueError:
        pass
    try:
        return parsedate_to_datetime(text).astimezone(UTC)
    except (TypeError, ValueError, OverflowError):
        return None


def parse_status_url(url: str) -> tuple[str, str] | None:
    """Extract `(handle_or_i, status_id)` from an X or Twitter status URL."""
    match = STATUS_URL_RE.search(url or "")
    if not match:
        return None
    raw_handle, status_id = match.group(1), match.group(2)
    handle = "i" if raw_handle.lower() in {"i", "i/web"} else raw_handle
    return handle, status_id


def canonical_status_url(handle: str | None, status_id: str) -> str:
    clean_handle = (handle or "").strip().lstrip("@")
    if (
        clean_handle
        and clean_handle.lower() not in {"i", "web", "i/web"}
        and "/" not in clean_handle
    ):
        return f"https://x.com/{clean_handle}/status/{status_id}"
    return f"https://x.com/i/status/{status_id}"


def is_internal_x_url(url: str) -> bool:
    try:
        host = (urlsplit(url).hostname or "").lower().removeprefix("www.")
    except ValueError:
        return True
    if not host or host in _INTERNAL_X_HOSTS:
        return True
    return host.endswith((".twimg.com", ".twitter.com", ".x.com"))


def _clean_external_url(candidate: Any) -> str | None:
    if not isinstance(candidate, str):
        return None
    cleaned = candidate.strip().rstrip(".,;:!?)]'\"")
    if not cleaned.startswith(("https://", "http://")):
        return None
    if is_internal_x_url(cleaned):
        return None
    return cleaned


def _artifact_priority(url: str) -> int:
    parsed = urlsplit(url)
    host = (parsed.hostname or "").lower().removeprefix("www.")
    parts = [segment for segment in parsed.path.split("/") if segment]
    if host in {"doi.org", "dx.doi.org"} and parts:
        return 1
    if (host == "arxiv.org" or host.endswith(".arxiv.org")) and len(parts) >= 2:
        return 2
    if host == "huggingface.co" and len(parts) >= 2 and parts[0].lower() == "papers":
        return 2
    if host == "openreview.net":
        return 3
    if host == "github.com" and len(parts) >= 2 and parts[0].lower() not in _NON_REPO_GITHUB_OWNERS:
        return 4
    if host == "huggingface.co" and len(parts) >= 2:
        return 5
    return 6


def extract_external_urls(*sources: Any) -> list[str]:
    """Return deduplicated external non-X URLs across entity blocks and text."""
    urls: list[str] = []

    def add(value: Any) -> None:
        cleaned = _clean_external_url(value)
        if cleaned and cleaned not in urls:
            urls.append(cleaned)

    for source in sources:
        if source is None:
            continue
        if isinstance(source, str):
            for match in RAW_HTTP_URL_RE.findall(source):
                add(match)
        elif isinstance(source, list):
            for entry in source:
                if isinstance(entry, str):
                    add(entry)
                elif isinstance(entry, dict):
                    add(
                        entry.get("unwound_url")
                        or entry.get("expanded_url")
                        or entry.get("replacement")
                        or entry.get("url")
                    )
        elif isinstance(source, dict):
            # X v2 / TwitterAPI.io / SocialData `entities.urls`
            for entry in source.get("urls") or []:
                if isinstance(entry, dict):
                    add(entry.get("unwound_url") or entry.get("expanded_url") or entry.get("url"))
            # FxTwitter `raw_text.facets`
            for facet in source.get("facets") or []:
                if isinstance(facet, dict) and facet.get("type") == "url":
                    add(facet.get("replacement") or facet.get("original"))
    return urls


def select_primary_artifact_url(external_urls: Iterable[str]) -> str | None:
    candidates = [cleaned for url in external_urls if (cleaned := _clean_external_url(url))]
    if not candidates:
        return None
    # Python's Timsort is stable, so ties within a tier keep first-seen order.
    return sorted(candidates, key=_artifact_priority)[0]


def normalized_title(title: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", title.casefold()))


def match_categories(text: str, taxonomy: Mapping[str, Iterable[str]]) -> list[str]:
    haystack = text.casefold()
    return sorted(
        category
        for category, terms in taxonomy.items()
        if any(re.search(rf"\b{re.escape(str(term).casefold())}", haystack) for term in terms)
    )


def has_ai_context(text: str, terms: Iterable[str]) -> bool:
    term_list = [str(term).strip() for term in terms if str(term).strip()]
    if not term_list:
        return True
    haystack = text.casefold()
    return any(re.search(rf"\b{re.escape(term.casefold())}\b", haystack) for term in term_list)


def _shorten_words(text: str, limit: int) -> str:
    compact = " ".join(text.split())
    if len(compact) <= limit:
        return compact
    candidate = compact[:limit].rstrip()
    last_space = candidate.rfind(" ")
    if last_space >= limit // 2:
        candidate = candidate[:last_space].rstrip(".,;:!?-")
    return f"{candidate}…"


def derive_title_and_summary(
    text: str,
    *,
    handle: str = "",
    article_title: str = "",
    article_preview: str = "",
    primary_artifact_url: str | None = None,
) -> tuple[str, str]:
    clean_article_title = " ".join(html.unescape(article_title or "").split())
    clean_preview = " ".join(html.unescape(article_preview or "").split())
    unescaped = html.unescape(text or "")
    stripped_tco = TCO_PLACEHOLDER_RE.sub("", unescaped).strip()

    lines = [" ".join(line.split()) for line in stripped_tco.splitlines()]
    lines = [line for line in lines if line]

    if clean_article_title:
        summary_parts = [part for part in (clean_preview, " ".join(lines)) if part]
        summary = _shorten_words(" — ".join(dict.fromkeys(summary_parts)), 560)
        return _shorten_words(clean_article_title, 160), summary

    first_line = lines[0] if lines else ""
    first_without_urls = " ".join(RAW_HTTP_URL_RE.sub("", first_line).split()).strip(" -–—:|")
    base_title = first_without_urls or first_line
    if not base_title and primary_artifact_url:
        host = (urlsplit(primary_artifact_url).hostname or "external link").removeprefix("www.")
        prefix = f"@{handle} on " if handle else "X post on "
        base_title = f"{prefix}{host}"
    title = _shorten_words(base_title, 140) if base_title else ""

    full_clean = " ".join(lines)
    if not full_clean and primary_artifact_url:
        host = (urlsplit(primary_artifact_url).hostname or "external source").removeprefix("www.")
        author_note = f" by @{handle}" if handle else ""
        summary = f"Public X post{author_note} linking to {host}."
    else:
        summary = _shorten_words(full_clean, 560)
    return title, summary


def _arxiv_base_id(path: str) -> str | None:
    match = re.search(r"/(?:abs|pdf|papers)/([^/?#]+)", path, flags=re.IGNORECASE)
    if not match:
        return None
    identifier = re.sub(r"\.pdf$", "", match.group(1), flags=re.IGNORECASE)
    base = re.sub(r"v\d+$", "", identifier, flags=re.IGNORECASE).lower()
    return base if re.fullmatch(r"\d{4}\.\d{4,5}", base) else None


def _exact_artifact_cluster_key(url: str | None) -> str | None:
    if not url:
        return None
    parsed = urlsplit(url)
    host = (parsed.hostname or "").lower().removeprefix("www.")
    parts = [segment for segment in parsed.path.split("/") if segment]
    if host in {"doi.org", "dx.doi.org"} and parts:
        return f"artifact:doi:{'/'.join(parts).casefold()}"
    if host == "arxiv.org" or host.endswith(".arxiv.org"):
        arxiv_id = _arxiv_base_id(parsed.path)
        if arxiv_id:
            return f"artifact:arxiv:{arxiv_id}"
    if host == "huggingface.co" and len(parts) >= 2 and parts[0].lower() == "papers":
        arxiv_id = _arxiv_base_id(parsed.path)
        if arxiv_id:
            return f"artifact:arxiv:{arxiv_id}"
    if host == "openreview.net":
        forum = (parse_qs(parsed.query).get("id") or [None])[0]
        if forum:
            return f"artifact:openreview:{str(forum).casefold()}"
    if host == "github.com" and len(parts) >= 2 and parts[0].lower() not in _NON_REPO_GITHUB_OWNERS:
        repo = re.sub(r"\.git$", "", parts[1], flags=re.IGNORECASE).casefold()
        return f"artifact:github:{parts[0].casefold()}/{repo}"
    if (
        host == "huggingface.co"
        and len(parts) >= 3
        and parts[0].lower()
        in {
            "datasets",
            "spaces",
            "models",
        }
    ):
        kind, owner, name = parts[0].casefold(), parts[1].casefold(), parts[2].casefold()
        return f"artifact:huggingface:{kind}:{owner}/{name}"
    return None


def _cluster_key(observation: Mapping[str, Any]) -> tuple[str, str]:
    exact = _exact_artifact_cluster_key(observation.get("primary_artifact_url"))
    if exact:
        return ("exact", exact)
    norm_title = normalized_title(str(observation.get("title") or ""))
    if len(norm_title) >= 24:
        return ("title", norm_title)
    return ("status", str(observation.get("source_id") or ""))


def _numeric_id_sort_key(value: Mapping[str, Any]) -> tuple[bool, int, str]:
    text = str(value.get("source_id") or "")
    return (not text.isdigit(), int(text) if text.isdigit() else 0, text)


def cluster_observations(
    observations: list[dict[str, Any]],
    *,
    preferred_source_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Cluster X posts referencing the same exact benchmark artifact or long title.

    Cluster identity is immutable: an already-published primary wins when
    present, otherwise the smallest numeric status ID is chosen so mutable
    engagement counters never flip `observation_id` across daily runs.
    """
    preferred_source_ids = preferred_source_ids or set()
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for observation in observations:
        groups.setdefault(_cluster_key(observation), []).append(observation)

    clustered: list[dict[str, Any]] = []
    for group in groups.values():
        preferred = [row for row in group if str(row["source_id"]) in preferred_source_ids]
        primary = min(preferred or group, key=_numeric_id_sort_key)
        authors = list(
            dict.fromkeys(
                author
                for row in group
                for author in (row.get("authors") or [])
                if str(author).strip()
            )
        )
        primary_artifact = primary.get("primary_artifact_url") or next(
            (row.get("primary_artifact_url") for row in group if row.get("primary_artifact_url")),
            None,
        )
        metrics: dict[str, float] = {
            "likes": sum(float((row.get("metrics") or {}).get("likes", 0)) for row in group),
            "reposts": sum(float((row.get("metrics") or {}).get("reposts", 0)) for row in group),
            "replies": sum(float((row.get("metrics") or {}).get("replies", 0)) for row in group),
            "submissions": float(len(group)),
        }
        result: dict[str, Any] = {
            **primary,
            "authors": authors,
            "categories": sorted({cat for row in group for cat in (row.get("categories") or [])}),
            "metrics": metrics,
            "rationale": sorted(
                {reason for row in group for reason in (row.get("rationale") or [])}
            ),
        }
        if primary_artifact:
            result["primary_artifact_url"] = primary_artifact
        supporting = sorted(
            (row for row in group if row["source_id"] != primary["source_id"]),
            key=lambda row: (row["published_at"], str(row["source_id"])),
            reverse=True,
        )
        if supporting:
            result["rationale"].append(
                f"Clustered {len(group)} public X posts referencing the same benchmark artifact"
            )
            result["supporting_observations"] = [
                {
                    "source": "X",
                    "source_id": row["source_id"],
                    "url": row["url"],
                    "published_at": row["published_at"],
                    "metrics": {
                        key: float(val)
                        for key, val in (row.get("metrics") or {}).items()
                        if key in {"likes", "reposts", "replies"}
                    },
                    **(
                        {"primary_artifact_url": row["primary_artifact_url"]}
                        if row.get("primary_artifact_url")
                        else {}
                    ),
                }
                for row in supporting
            ]
        clustered.append(result)
    return sorted(
        clustered,
        key=lambda row: (row["published_at"], str(row["source_id"])),
        reverse=True,
    )


def resolve_provider(config: Mapping[str, Any], env: Mapping[str, str] | None = None) -> str:
    env_map = os.environ if env is None else env
    configured = str(config.get("provider") or "auto").strip().lower()
    if configured not in VALID_PROVIDERS:
        raise ValueError(f"Unsupported X provider {configured!r}")

    def has_key(name: str) -> bool:
        return bool(str(env_map.get(name) or "").strip())

    rsshub_url = str(
        env_map.get("X_RSSHUB_BASE_URL") or config.get("rsshub_base_url") or ""
    ).strip()

    if configured == "auto":
        if has_key("TWITTERAPI_IO_KEY"):
            return "twitterapi_io"
        if has_key("SOCIALDATA_API_KEY"):
            return "socialdata"
        if has_key("X_BEARER_TOKEN"):
            return "x_api_v2"
        if rsshub_url:
            return "rsshub"
        return "free_public"

    required_by_provider = {
        "twitterapi_io": ("TWITTERAPI_IO_KEY", has_key("TWITTERAPI_IO_KEY")),
        "socialdata": ("SOCIALDATA_API_KEY", has_key("SOCIALDATA_API_KEY")),
        "x_api_v2": ("X_BEARER_TOKEN", has_key("X_BEARER_TOKEN")),
        "rsshub": ("X_RSSHUB_BASE_URL or rsshub_base_url", bool(rsshub_url)),
        "brave_fxtwitter": ("BRAVE_API_KEY", has_key("BRAVE_API_KEY")),
        "free_public": ("", True),
    }
    label, ok = required_by_provider[configured]
    if not ok:
        raise RuntimeError(f"{label} is not configured for X provider {configured}")
    return configured


def _build_observation(
    *,
    status_id: str,
    handle: str,
    author_name: str,
    author_bio: str,
    published: datetime,
    now: datetime,
    since: datetime | None,
    text: str,
    quote_text: str,
    article_title: str,
    article_preview: str,
    external_urls: list[str],
    likes: float,
    reposts: float,
    replies: float,
    matched_reason: str,
    taxonomy: Mapping[str, Iterable[str]],
    ai_terms: Iterable[str],
    exclude_retweets: bool,
    is_retweet: bool = False,
) -> dict[str, Any] | None:
    if not status_id or published > now:
        return None
    if since is not None and published < since:
        return None
    raw_stripped = (text or "").strip()
    if exclude_retweets and (is_retweet or raw_stripped.startswith("RT @")):
        return None

    primary_artifact = select_primary_artifact_url(external_urls)
    title, summary = derive_title_and_summary(
        text,
        handle=handle,
        article_title=article_title,
        article_preview=article_preview,
        primary_artifact_url=primary_artifact,
    )
    if not title:
        return None

    full_classification_text = "\n".join(
        part
        for part in (
            html.unescape(article_title or ""),
            html.unescape(article_preview or ""),
            html.unescape(text or ""),
            html.unescape(quote_text or ""),
            title,
            summary,
        )
        if part
    )
    categories = match_categories(full_classification_text, taxonomy)
    if not categories:
        return None

    context_text = "\n".join(
        part
        for part in (
            full_classification_text,
            handle,
            author_name,
            author_bio,
            " ".join(external_urls),
        )
        if part
    )
    if not has_ai_context(context_text, ai_terms):
        return None

    clean_handle = handle.strip().lstrip("@")
    author_label = (
        f"{author_name.strip()} (@{clean_handle})"
        if author_name.strip()
        and clean_handle
        and author_name.strip().lower() != clean_handle.lower()
        else (f"@{clean_handle}" if clean_handle else author_name.strip())
    )
    observation: dict[str, Any] = {
        "id": f"x:{status_id}",
        "source": "X",
        "source_id": status_id,
        "title": title,
        "url": canonical_status_url(clean_handle, status_id),
        "published_at": published.astimezone(UTC).isoformat(),
        "discovered_at": now.astimezone(UTC).isoformat(),
        "summary": summary,
        "event_kind": "discussed",
        "authors": [author_label] if author_label else [],
        "categories": categories,
        "metrics": {
            "likes": max(0.0, float(likes or 0.0)),
            "reposts": max(0.0, float(reposts or 0.0)),
            "replies": max(0.0, float(replies or 0.0)),
        },
        "rationale": [
            matched_reason,
            "Attention signal only; not scientific-quality evidence",
        ],
    }
    if primary_artifact:
        observation["primary_artifact_url"] = primary_artifact
    return observation


def _merge_observation(found: dict[str, dict[str, Any]], incoming: dict[str, Any]) -> None:
    existing = found.get(incoming["source_id"])
    if existing is None:
        found[incoming["source_id"]] = incoming
        return
    existing["categories"] = sorted(set(existing["categories"]) | set(incoming["categories"]))
    existing["rationale"] = sorted(set(existing["rationale"]) | set(incoming["rationale"]))
    if not existing.get("primary_artifact_url") and incoming.get("primary_artifact_url"):
        existing["primary_artifact_url"] = incoming["primary_artifact_url"]


def _collect_twitterapi_io(
    config: Mapping[str, Any],
    *,
    now: datetime,
    since: datetime | None,
    limit: int,
    taxonomy: Mapping[str, Iterable[str]],
    ai_terms: Iterable[str],
    exclude_retweets: bool,
    env: Mapping[str, str],
    json_fetcher: JsonFetcher,
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    api_key = str(env.get("TWITTERAPI_IO_KEY") or "").strip()
    queries = config.get("queries")
    if not isinstance(queries, list) or not queries:
        raise ValueError("X queries must be a non-empty list")
    query_type = str(config.get("query_type") or "Latest")
    max_pages = max(1, int(config.get("max_pages", 5)))
    found: dict[str, dict[str, Any]] = {}
    warnings: list[str] = []
    for raw_query in queries:
        query = str(raw_query).strip()
        if not query:
            continue
        bounded = (
            f"({query}) since:{since.strftime('%Y-%m-%d_%H:%M:%S_UTC')}"
            if since is not None
            else query
        )
        if exclude_retweets and "-is:retweet" not in bounded.lower():
            bounded = f"{bounded} -is:retweet"
        cursor = ""
        seen_cursors: set[str] = set()
        for page in range(max_pages):
            params: dict[str, Any] = {"query": bounded, "queryType": query_type}
            if cursor:
                params["cursor"] = cursor
            payload = json_fetcher(
                TWITTERAPI_IO_SEARCH_URL,
                params=params,
                headers={"X-API-Key": api_key},
            )
            if not isinstance(payload, dict) or not isinstance(payload.get("tweets"), list):
                raise ValueError("TwitterAPI.io search response is missing a tweets array")
            for row in payload["tweets"]:
                if not isinstance(row, dict):
                    continue
                status_id = str(row.get("id") or "").strip()
                published = parse_x_time(row.get("createdAt") or row.get("created_at"))
                if not status_id or published is None:
                    continue
                author = row.get("author") if isinstance(row.get("author"), dict) else {}
                quote = row.get("quoted_tweet") if isinstance(row.get("quoted_tweet"), dict) else {}
                external_urls = extract_external_urls(
                    row.get("entities"),
                    quote.get("entities"),
                    str(row.get("text") or ""),
                    str(quote.get("text") or ""),
                )
                obs = _build_observation(
                    status_id=status_id,
                    handle=str(author.get("userName") or author.get("screen_name") or ""),
                    author_name=str(author.get("name") or ""),
                    author_bio=str(author.get("description") or ""),
                    published=published,
                    now=now,
                    since=since,
                    text=str(row.get("text") or ""),
                    quote_text=str(quote.get("text") or ""),
                    article_title="",
                    article_preview="",
                    external_urls=external_urls,
                    likes=float(row.get("likeCount") or 0),
                    reposts=float(row.get("retweetCount") or 0),
                    replies=float(row.get("replyCount") or 0),
                    matched_reason=f"Public X post matched TwitterAPI.io query: {query}",
                    taxonomy=taxonomy,
                    ai_terms=ai_terms,
                    exclude_retweets=exclude_retweets,
                    is_retweet=bool(row.get("retweeted_tweet")),
                )
                if obs is not None:
                    _merge_observation(found, obs)
            next_cursor = str(payload.get("next_cursor") or "").strip()
            has_next = payload.get("has_next_page")
            if not next_cursor or has_next is False or next_cursor in seen_cursors:
                break
            if page + 1 == max_pages:
                warnings.append(
                    f"TwitterAPI.io ({query}): inspected {max_pages} page(s); "
                    f"remaining results at next_cursor={next_cursor}"
                )
                break
            seen_cursors.add(next_cursor)
            cursor = next_cursor
    return found, warnings


def _collect_socialdata(
    config: Mapping[str, Any],
    *,
    now: datetime,
    since: datetime | None,
    limit: int,
    taxonomy: Mapping[str, Iterable[str]],
    ai_terms: Iterable[str],
    exclude_retweets: bool,
    env: Mapping[str, str],
    json_fetcher: JsonFetcher,
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    api_key = str(env.get("SOCIALDATA_API_KEY") or "").strip()
    queries = config.get("queries")
    if not isinstance(queries, list) or not queries:
        raise ValueError("X queries must be a non-empty list")
    query_type = str(config.get("query_type") or "Latest")
    max_pages = max(1, int(config.get("max_pages", 5)))
    found: dict[str, dict[str, Any]] = {}
    warnings: list[str] = []
    for raw_query in queries:
        query = str(raw_query).strip()
        if not query:
            continue
        bounded = f"({query}) since_time:{int(since.timestamp())}" if since is not None else query
        if exclude_retweets and "-is:retweet" not in bounded.lower():
            bounded = f"{bounded} -is:retweet"
        cursor = ""
        seen_cursors: set[str] = set()
        for page in range(max_pages):
            params: dict[str, Any] = {"query": bounded, "type": query_type}
            if cursor:
                params["cursor"] = cursor
            payload = json_fetcher(
                SOCIALDATA_SEARCH_URL,
                params=params,
                headers={"Authorization": f"Bearer {api_key}"},
            )
            if not isinstance(payload, dict) or not isinstance(payload.get("tweets"), list):
                raise ValueError("SocialData search response is missing a tweets array")
            for row in payload["tweets"]:
                if not isinstance(row, dict):
                    continue
                status_id = str(row.get("id_str") or row.get("id") or "").strip()
                published = parse_x_time(row.get("tweet_created_at") or row.get("created_at"))
                if not status_id or published is None:
                    continue
                user = row.get("user") if isinstance(row.get("user"), dict) else {}
                quote = (
                    row.get("quoted_status") if isinstance(row.get("quoted_status"), dict) else {}
                )
                text = str(row.get("full_text") or row.get("text") or "")
                quote_text = str(quote.get("full_text") or quote.get("text") or "")
                external_urls = extract_external_urls(
                    row.get("entities"),
                    quote.get("entities"),
                    text,
                    quote_text,
                )
                obs = _build_observation(
                    status_id=status_id,
                    handle=str(user.get("screen_name") or ""),
                    author_name=str(user.get("name") or ""),
                    author_bio=str(user.get("description") or ""),
                    published=published,
                    now=now,
                    since=since,
                    text=text,
                    quote_text=quote_text,
                    article_title="",
                    article_preview="",
                    external_urls=external_urls,
                    likes=float(row.get("favorite_count") or 0),
                    reposts=float(row.get("retweet_count") or 0),
                    replies=float(row.get("reply_count") or 0),
                    matched_reason=f"Public X post matched SocialData query: {query}",
                    taxonomy=taxonomy,
                    ai_terms=ai_terms,
                    exclude_retweets=exclude_retweets,
                    is_retweet=bool(row.get("retweeted_status")),
                )
                if obs is not None:
                    _merge_observation(found, obs)
            next_cursor = str(payload.get("next_cursor") or "").strip()
            if not next_cursor or next_cursor in seen_cursors:
                break
            if page + 1 == max_pages:
                warnings.append(
                    f"SocialData ({query}): inspected {max_pages} page(s); "
                    f"remaining results at next_cursor={next_cursor}"
                )
                break
            seen_cursors.add(next_cursor)
            cursor = next_cursor
    return found, warnings


def _collect_x_api_v2(
    config: Mapping[str, Any],
    *,
    now: datetime,
    since: datetime | None,
    limit: int,
    taxonomy: Mapping[str, Iterable[str]],
    ai_terms: Iterable[str],
    exclude_retweets: bool,
    env: Mapping[str, str],
    json_fetcher: JsonFetcher,
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    token = str(env.get("X_BEARER_TOKEN") or "").strip()
    queries = config.get("queries")
    if not isinstance(queries, list) or not queries:
        raise ValueError("X queries must be a non-empty list")
    expand_authors = bool(config.get("expand_authors", False))
    # X API v2 /2/tweets/search/recent rejects start_time older than 7 days and
    # requires 10 <= max_results <= 100.
    earliest_recent = now - timedelta(days=7) + timedelta(minutes=2)
    effective_since = max(since, earliest_recent) if since is not None else earliest_recent
    max_results = max(10, min(limit, 100))
    max_pages = max(1, int(config.get("max_pages", 5)))

    found: dict[str, dict[str, Any]] = {}
    warnings: list[str] = []
    for raw_query in queries:
        query = str(raw_query).strip()
        if not query:
            continue
        bounded = (
            f"({query}) -is:retweet"
            if exclude_retweets and "-is:retweet" not in query.lower()
            else query
        )
        base_params: dict[str, Any] = {
            "query": bounded,
            "start_time": effective_since.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "max_results": max_results,
            "tweet.fields": (
                "created_at,public_metrics,entities,author_id,note_tweet,referenced_tweets"
            ),
        }
        if expand_authors:
            base_params["expansions"] = "author_id"
            base_params["user.fields"] = "username,name,description"
        next_token = ""
        seen_tokens: set[str] = set()
        for page in range(max_pages):
            params = dict(base_params)
            if next_token:
                params["next_token"] = next_token
            payload = json_fetcher(
                X_API_V2_RECENT_SEARCH_URL,
                params=params,
                headers={"Authorization": f"Bearer {token}"},
            )
            if not isinstance(payload, dict):
                raise ValueError("X API v2 response must be a JSON object")
            meta = payload.get("meta")
            rows = payload.get("data")
            if rows is None:
                if isinstance(meta, dict) and meta.get("result_count") == 0:
                    break
                raise ValueError("X API v2 response is missing data array")
            if not isinstance(rows, list):
                raise ValueError("X API v2 data field must be an array")
            users_by_id: dict[str, dict[str, Any]] = {}
            includes = payload.get("includes")
            if isinstance(includes, dict):
                for user in includes.get("users") or []:
                    if isinstance(user, dict) and user.get("id"):
                        users_by_id[str(user["id"])] = user

            for row in rows:
                if not isinstance(row, dict):
                    continue
                status_id = str(row.get("id") or "").strip()
                published = parse_x_time(row.get("created_at"))
                if not status_id or published is None:
                    continue
                note_tweet = (
                    row.get("note_tweet") if isinstance(row.get("note_tweet"), dict) else {}
                )
                text = str(note_tweet.get("text") or row.get("text") or "")
                user = users_by_id.get(str(row.get("author_id") or ""), {})
                refs = row.get("referenced_tweets") or []
                is_rt = any(
                    isinstance(ref, dict) and ref.get("type") == "retweeted" for ref in refs
                )
                external_urls = extract_external_urls(
                    note_tweet.get("entities"),
                    row.get("entities"),
                    text,
                )
                pub_metrics = (
                    row.get("public_metrics") if isinstance(row.get("public_metrics"), dict) else {}
                )
                obs = _build_observation(
                    status_id=status_id,
                    handle=str(user.get("username") or ""),
                    author_name=str(user.get("name") or ""),
                    author_bio=str(user.get("description") or ""),
                    published=published,
                    now=now,
                    since=since,
                    text=text,
                    quote_text="",
                    article_title="",
                    article_preview="",
                    external_urls=external_urls,
                    likes=float(pub_metrics.get("like_count") or 0),
                    reposts=float(pub_metrics.get("retweet_count") or 0),
                    replies=float(pub_metrics.get("reply_count") or 0),
                    matched_reason=f"Public X post matched X API v2 query: {query}",
                    taxonomy=taxonomy,
                    ai_terms=ai_terms,
                    exclude_retweets=exclude_retweets,
                    is_retweet=is_rt,
                )
                if obs is not None:
                    _merge_observation(found, obs)
            continuation = (
                str(meta.get("next_token") or "").strip() if isinstance(meta, dict) else ""
            )
            if not continuation or continuation in seen_tokens:
                break
            if page + 1 == max_pages:
                warnings.append(
                    f"X API v2 ({query}): inspected {max_pages} page(s); "
                    f"remaining results at next_token={continuation}"
                )
                break
            seen_tokens.add(continuation)
            next_token = continuation
    return found, warnings


def _xml_local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _xml_child_text(element: ET.Element, *names: str) -> str:
    for name in names:
        for child in element:
            if _xml_local(child.tag) == name:
                if name == "link":
                    href = str(child.get("href") or child.text or "").strip()
                    if href:
                        return href
                else:
                    text = (child.text or "").strip()
                    if text:
                        return text
    return ""


def _collect_rsshub(
    config: Mapping[str, Any],
    *,
    now: datetime,
    since: datetime | None,
    limit: int,
    taxonomy: Mapping[str, Iterable[str]],
    ai_terms: Iterable[str],
    exclude_retweets: bool,
    env: Mapping[str, str],
    text_fetcher: TextFetcher,
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    base_url = (
        str(env.get("X_RSSHUB_BASE_URL") or config.get("rsshub_base_url") or "").strip().rstrip("/")
    )
    if not base_url:
        raise RuntimeError("X_RSSHUB_BASE_URL is not configured")
    access_key = str(env.get("X_RSSHUB_KEY") or "").strip()
    params = {"key": access_key} if access_key else None

    routes: list[tuple[str, str]] = []
    for raw_query in config.get("queries") or []:
        q = str(raw_query).strip()
        if q:
            routes.append((f"{base_url}/twitter/search/{quote(q, safe='')}", f"RSSHub search: {q}"))
    for raw_account in config.get("accounts") or []:
        acct = str(raw_account).strip().lstrip("@")
        if acct:
            routes.append(
                (f"{base_url}/twitter/user/{quote(acct, safe='')}", f"RSSHub timeline: @{acct}")
            )
    if not routes:
        raise ValueError("RSSHub X collection requires queries or accounts")

    found: dict[str, dict[str, Any]] = {}
    for route_url, label in routes:
        xml_text = text_fetcher(route_url, params=params)
        root = ET.fromstring(xml_text)
        root_name = _xml_local(root.tag)
        if root_name == "rss":
            channel = next((c for c in root if _xml_local(c.tag) == "channel"), None)
            entries = [
                c for c in (channel if channel is not None else []) if _xml_local(c.tag) == "item"
            ]
        elif root_name == "feed":
            entries = [c for c in root if _xml_local(c.tag) == "entry"]
        else:
            raise ValueError("RSSHub returned an incompatible feed document")

        for entry in entries:
            link = _xml_child_text(entry, "link", "guid", "id")
            parsed_status = parse_status_url(link)
            if parsed_status is None:
                continue
            handle, status_id = parsed_status
            published = parse_x_time(_xml_child_text(entry, "pubDate", "published", "updated"))
            if published is None:
                continue
            raw_desc = _xml_child_text(entry, "description", "summary", "content", "title")
            parser = _AnchorAndTextParser()
            parser.feed(raw_desc)
            plain_body = parser.plain_text() or _xml_child_text(entry, "title")
            author_name = _xml_child_text(entry, "author", "creator")
            external_urls = extract_external_urls(parser.links, plain_body)
            obs = _build_observation(
                status_id=status_id,
                handle=handle,
                author_name=author_name,
                author_bio="",
                published=published,
                now=now,
                since=since,
                text=plain_body,
                quote_text="",
                article_title="",
                article_preview="",
                external_urls=external_urls,
                likes=0.0,
                reposts=0.0,
                replies=0.0,
                matched_reason=f"Public X post matched {label}",
                taxonomy=taxonomy,
                ai_terms=ai_terms,
                exclude_retweets=exclude_retweets,
            )
            if obs is not None:
                _merge_observation(found, obs)
    return found, []


def _hydrate_fxtwitter_status(
    *,
    base_url: str,
    handle: str,
    status_id: str,
    discovered_reason: str,
    now: datetime,
    since: datetime | None,
    taxonomy: Mapping[str, Iterable[str]],
    ai_terms: Iterable[str],
    exclude_retweets: bool,
    json_fetcher: JsonFetcher,
) -> tuple[str, dict[str, Any] | None]:
    """Hydrate one X status through FxTwitter's public JSON endpoint.

    Returns `(outcome, observation)` where `outcome` is one of:
    `"kept"`, `"filtered"`, `"not_found"`, or `"error"`.
    """
    safe_handle = handle if handle and "/" not in handle else "i"
    endpoint = f"{base_url.rstrip('/')}/{safe_handle}/status/{status_id}"
    try:
        payload = json_fetcher(endpoint)
    except Exception as error:
        if "HTTP 404" in str(error) or "HTTP 401" in str(error):
            return "not_found", None
        return "error", None

    if not isinstance(payload, dict):
        return "error", None
    code = payload.get("code")
    if code in {401, 404}:
        return "not_found", None
    tweet = payload.get("tweet")
    if code != 200 or not isinstance(tweet, dict):
        return "error", None

    real_id = str(tweet.get("id") or status_id).strip()
    published = parse_x_time(tweet.get("created_timestamp") or tweet.get("created_at"))
    if not real_id or published is None:
        return "filtered", None

    author = tweet.get("author") if isinstance(tweet.get("author"), dict) else {}
    screen_name = str(author.get("screen_name") or safe_handle).strip()
    article = tweet.get("article") if isinstance(tweet.get("article"), dict) else {}
    quote_block = tweet.get("quote") if isinstance(tweet.get("quote"), dict) else {}
    raw_text_block = tweet.get("raw_text") if isinstance(tweet.get("raw_text"), dict) else {}
    quote_raw_text = (
        quote_block.get("raw_text") if isinstance(quote_block.get("raw_text"), dict) else {}
    )
    external_urls = extract_external_urls(
        raw_text_block,
        quote_raw_text,
        str(tweet.get("text") or ""),
        str(quote_block.get("text") or ""),
    )
    obs = _build_observation(
        status_id=real_id,
        handle=screen_name,
        author_name=str(author.get("name") or ""),
        author_bio=str(author.get("description") or ""),
        published=published,
        now=now,
        since=since,
        text=str(tweet.get("text") or ""),
        quote_text=str(quote_block.get("text") or ""),
        article_title=str(article.get("title") or ""),
        article_preview=str(article.get("preview_text") or ""),
        external_urls=external_urls,
        likes=float(tweet.get("likes") or 0),
        reposts=float(tweet.get("retweets") or 0),
        replies=float(tweet.get("replies") or 0),
        matched_reason=discovered_reason,
        taxonomy=taxonomy,
        ai_terms=ai_terms,
        exclude_retweets=exclude_retweets,
    )
    return ("kept", obs) if obs is not None else ("filtered", None)


def _discover_free_candidates(
    config: Mapping[str, Any],
    *,
    now: datetime,
    since: datetime | None,
    limit: int,
    include_hn: bool,
    include_github: bool,
    include_brave: bool,
    env: Mapping[str, str],
    json_fetcher: JsonFetcher,
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """Discover candidate X status IDs across free public indexes."""
    import json as _json

    candidates: dict[str, dict[str, Any]] = {}
    channel_errors: list[str] = []
    channels_attempted = 0
    channels_succeeded = 0

    def register_blob(blob: str, reason: str, fallback: dict[str, Any] | None = None) -> None:
        for match in STATUS_URL_RE.finditer(blob):
            raw_handle, status_id = match.group(1), match.group(2)
            handle = "i" if raw_handle.lower() in {"i", "i/web"} else raw_handle
            entry = candidates.get(status_id)
            if entry is None:
                candidates[status_id] = {
                    "handle": handle,
                    "reason": reason,
                    "fallback": fallback,
                }
            else:
                if entry["handle"] == "i" and handle != "i":
                    entry["handle"] = handle
                if entry.get("fallback") is None and fallback is not None:
                    entry["fallback"] = fallback

    if include_hn:
        hn_queries = config.get("hn_queries") or [
            "x.com benchmark",
            "x.com leaderboard",
            "x.com evals",
            "x.com SWE-bench",
            "x.com ARC-AGI",
        ]
        configured_hn_pages = config.get("hn_pages")
        max_hn_pages = (
            max(1, int(configured_hn_pages))
            if configured_hn_pages is not None
            else (10 if since is not None else 3)
        )
        hn_url = HN_SEARCH_BY_DATE_URL if since is not None else HN_SEARCH_RELEVANCE_URL
        channels_attempted += 1
        hn_ok = False
        for tag in ("story", "comment"):
            for raw_q in hn_queries:
                q = str(raw_q).strip()
                if not q:
                    continue
                for page in range(max_hn_pages):
                    params: dict[str, Any] = {
                        "query": q,
                        "tags": tag,
                        "hitsPerPage": 100,
                        "page": page,
                    }
                    if since is not None:
                        params["numericFilters"] = f"created_at_i>{int(since.timestamp())}"
                    try:
                        payload = json_fetcher(hn_url, params=params)
                        if not isinstance(payload, dict) or not isinstance(
                            payload.get("hits"), list
                        ):
                            raise ValueError("HN Algolia response missing hits array")
                        hn_ok = True
                        hits = payload["hits"]
                        if not hits:
                            break
                        register_blob(
                            _json.dumps(hits, ensure_ascii=False),
                            f"Public X link surfaced via Hacker News ({q})",
                        )
                        nb_pages = int(payload.get("nbPages") or 1)
                        if page + 1 >= nb_pages:
                            break
                        if page + 1 == max_hn_pages and nb_pages > max_hn_pages:
                            nb_hits = int(payload.get("nbHits") or 0)
                            channel_errors.append(
                                f"HN Algolia ({tag}, {q}): inspected {max_hn_pages} of "
                                f"{nb_pages} page(s) ({nb_hits} total hits)"
                            )
                    except Exception as error:
                        channel_errors.append(f"HN Algolia ({q}): {type(error).__name__}: {error}")
                        break
        if hn_ok:
            channels_succeeded += 1

    github_token = str(env.get("GITHUB_TOKEN") or "").strip()
    if include_github and github_token:
        gh_queries = config.get("github_queries") or [
            '"x.com/" "/status/" benchmark (LLM OR agent OR eval)',
            '"x.com/" "/status/" ("SWE-bench" OR "ARC-AGI" OR "GPQA" OR "LiveBench")',
            '"x.com/" "/status/" ("leaderboard" OR "model card") (AI OR LLM)',
        ]
        gh_headers = {
            "Authorization": f"Bearer {github_token}",
            "Accept": "application/vnd.github.text-match+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        channels_attempted += 1
        gh_ok = False
        for raw_q in gh_queries:
            q = str(raw_q).strip()
            if not q:
                continue
            bounded_q = f"{q} updated:>={since.date().isoformat()}" if since is not None else q
            try:
                payload = json_fetcher(
                    GITHUB_ISSUES_SEARCH_URL,
                    params={"q": bounded_q, "per_page": 100},
                    headers=gh_headers,
                )
                if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
                    raise ValueError("GitHub Search response missing items array")
                gh_ok = True
                items = payload["items"]
                register_blob(
                    _json.dumps(items, ensure_ascii=False),
                    f"Public X link surfaced via GitHub ({q})",
                )
                total_count = int(payload.get("total_count") or 0)
                if total_count > len(items):
                    channel_errors.append(
                        f"GitHub Search ({q}): inspected {len(items)} of "
                        f"{total_count} matching item(s)"
                    )
            except Exception as error:
                channel_errors.append(f"GitHub Search ({q}): {type(error).__name__}: {error}")
        if since is None:
            for raw_code_q in config.get("github_code_queries") or []:
                cq = str(raw_code_q).strip()
                if not cq:
                    continue
                try:
                    payload = json_fetcher(
                        GITHUB_CODE_SEARCH_URL,
                        params={"q": cq, "per_page": 100},
                        headers=gh_headers,
                    )
                    if isinstance(payload, dict) and isinstance(payload.get("items"), list):
                        gh_ok = True
                        code_items = payload["items"]
                        register_blob(
                            _json.dumps(code_items, ensure_ascii=False),
                            f"Public X link surfaced via GitHub code ({cq})",
                        )
                        code_total = int(payload.get("total_count") or 0)
                        if code_total > len(code_items):
                            channel_errors.append(
                                f"GitHub Code Search ({cq}): inspected {len(code_items)} of "
                                f"{code_total} matching item(s)"
                            )
                except Exception as error:
                    channel_errors.append(
                        f"GitHub Code Search ({cq}): {type(error).__name__}: {error}"
                    )
        if gh_ok:
            channels_succeeded += 1

    brave_key = str(env.get("BRAVE_API_KEY") or "").strip()
    if include_brave and brave_key:
        brave_queries = config.get("brave_queries") or [
            'site:x.com "new benchmark" (arxiv OR github OR huggingface)',
            'site:x.com "agent benchmark" (arxiv OR github OR huggingface)',
            'site:x.com "benchmark" ("we release" OR "leaderboard" OR "evaluation")',
        ]
        freshness = None
        if since is not None:
            freshness = f"{since.date().isoformat()}to{now.date().isoformat()}"
        max_brave_pages = max(1, int(config.get("brave_pages", config.get("max_pages", 5))))
        channels_attempted += 1
        brave_ok = False
        for raw_q in brave_queries:
            q = str(raw_q).strip()
            if not q:
                continue
            for offset in range(max_brave_pages):
                params: dict[str, Any] = {
                    "q": q,
                    "count": min(max(limit, 1), 20),
                    "extra_snippets": "true",
                }
                if freshness:
                    params["freshness"] = freshness
                if offset > 0:
                    params["offset"] = offset
                try:
                    payload = json_fetcher(
                        BRAVE_WEB_SEARCH_URL,
                        params=params,
                        headers={"X-Subscription-Token": brave_key},
                    )
                    web = payload.get("web") if isinstance(payload, dict) else None
                    rows = web.get("results") if isinstance(web, dict) else None
                    if not isinstance(rows, list):
                        raise ValueError("Brave Web response is missing web.results")
                    brave_ok = True
                    for row in rows:
                        if not isinstance(row, dict):
                            continue
                        url = str(row.get("url") or "")
                        snippet = " ".join(
                            [
                                str(row.get("description") or ""),
                                *(row.get("extra_snippets") or []),
                            ]
                        ).strip()
                        fallback = {
                            "title": str(row.get("title") or "").strip(),
                            "summary": snippet,
                            "page_age": row.get("page_age"),
                        }
                        if parse_status_url(url):
                            register_blob(
                                url,
                                f"Public X post matched Brave search: {q}",
                                fallback=fallback,
                            )
                        if snippet:
                            register_blob(
                                snippet,
                                f"Public X post referenced in Brave search snippet: {q}",
                                fallback=None,
                            )
                    query_meta = payload.get("query") if isinstance(payload, dict) else None
                    more_available = bool(
                        isinstance(query_meta, dict) and query_meta.get("more_results_available")
                    )
                    if not rows or not more_available:
                        break
                    if offset + 1 == max_brave_pages:
                        channel_errors.append(
                            f"Brave Search ({q}): inspected {max_brave_pages} page(s); "
                            f"remaining results at offset={offset + 1}"
                        )
                        break
                except Exception as error:
                    channel_errors.append(f"Brave Search ({q}): {type(error).__name__}: {error}")
                    break
        if brave_ok:
            channels_succeeded += 1

    if channels_attempted > 0 and channels_succeeded == 0:
        detail = "; ".join(channel_errors[:3]) or "all discovery channels failed"
        raise RuntimeError(f"X free public discovery failed ({detail})")
    return candidates, channel_errors


def _collect_free_or_brave_fxtwitter(
    config: Mapping[str, Any],
    *,
    provider: str,
    now: datetime,
    since: datetime | None,
    limit: int,
    taxonomy: Mapping[str, Iterable[str]],
    ai_terms: Iterable[str],
    exclude_retweets: bool,
    env: Mapping[str, str],
    json_fetcher: JsonFetcher,
) -> tuple[dict[str, dict[str, Any]], list[str], dict[str, Any]]:
    fx_base = str(config.get("fxtwitter_base_url") or DEFAULT_FXTWITTER_BASE_URL).strip()
    brave_only = provider == "brave_fxtwitter"
    candidates, warnings = _discover_free_candidates(
        config,
        now=now,
        since=since,
        limit=limit,
        include_hn=not brave_only,
        include_github=not brave_only,
        include_brave=True,
        env=env,
        json_fetcher=json_fetcher,
    )
    if not candidates:
        return {}, warnings, {}

    max_workers = max(1, min(int(config.get("hydration_workers", 8)), 16))
    max_hydrations_raw = config.get("max_hydrations")
    ordered_items = list(candidates.items())
    if max_hydrations_raw is not None:
        budget = max(1, int(max_hydrations_raw))
        to_hydrate = ordered_items[:budget]
        deferred = ordered_items[budget:]
    else:
        to_hydrate = ordered_items
        deferred = []

    found: dict[str, dict[str, Any]] = {}
    hydration_responded = 0
    hydration_errors = 0
    unrecovered_error_ids: list[str] = []
    fallback_kept = 0

    def try_fallback(status_id: str, meta: dict[str, Any]) -> bool:
        fb = meta.get("fallback")
        if not isinstance(fb, dict):
            return False
        published = parse_x_time(fb.get("page_age"))
        if published is None:
            return False
        text = "\n".join(part for part in (fb.get("title"), fb.get("summary")) if part)
        external_urls = extract_external_urls(text)
        obs = _build_observation(
            status_id=status_id,
            handle=str(meta.get("handle") or "i"),
            author_name="",
            author_bio="",
            published=published,
            now=now,
            since=since,
            text=text,
            quote_text="",
            article_title="",
            article_preview="",
            external_urls=external_urls,
            likes=0.0,
            reposts=0.0,
            replies=0.0,
            matched_reason=f"{meta['reason']} (search metadata fallback)",
            taxonomy=taxonomy,
            ai_terms=ai_terms,
            exclude_retweets=exclude_retweets,
        )
        if obs is None:
            return False
        _merge_observation(found, obs)
        return True

    if max_workers == 1 or len(to_hydrate) <= 2:
        results = [
            (
                status_id,
                meta,
                *_hydrate_fxtwitter_status(
                    base_url=fx_base,
                    handle=meta["handle"],
                    status_id=status_id,
                    discovered_reason=meta["reason"],
                    now=now,
                    since=since,
                    taxonomy=taxonomy,
                    ai_terms=ai_terms,
                    exclude_retweets=exclude_retweets,
                    json_fetcher=json_fetcher,
                ),
            )
            for status_id, meta in to_hydrate
        ]
    else:
        results = []
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            future_map = {
                pool.submit(
                    _hydrate_fxtwitter_status,
                    base_url=fx_base,
                    handle=meta["handle"],
                    status_id=status_id,
                    discovered_reason=meta["reason"],
                    now=now,
                    since=since,
                    taxonomy=taxonomy,
                    ai_terms=ai_terms,
                    exclude_retweets=exclude_retweets,
                    json_fetcher=json_fetcher,
                ): (status_id, meta)
                for status_id, meta in to_hydrate
            }
            for future in as_completed(future_map):
                status_id, meta = future_map[future]
                outcome, obs = future.result()
                results.append((status_id, meta, outcome, obs))

    for status_id, meta, outcome, obs in results:
        if outcome == "kept" and obs is not None:
            hydration_responded += 1
            _merge_observation(found, obs)
        elif outcome in {"filtered", "not_found"}:
            hydration_responded += 1
        elif outcome == "error":
            hydration_errors += 1
            if try_fallback(status_id, meta):
                fallback_kept += 1
            else:
                unrecovered_error_ids.append(status_id)

    if hydration_errors and hydration_responded == 0 and fallback_kept == 0:
        raise RuntimeError(
            f"FxTwitter hydration failed on all {hydration_errors} candidate status(es) "
            "without search-metadata fallback"
        )

    extra_health: dict[str, Any] = {}
    if deferred:
        deferred_fallback = 0
        deferred_unhydrated_ids: list[str] = []
        for sid, meta in deferred:
            if try_fallback(sid, meta):
                deferred_fallback += 1
            else:
                deferred_unhydrated_ids.append(sid)
        if deferred_unhydrated_ids:
            extra_health["deferred_status_ids"] = list(deferred_unhydrated_ids)
        preview_ids = ", ".join(deferred_unhydrated_ids[:10])
        suffix = f" (ids: {preview_ids})" if preview_ids else ""
        warnings.append(
            f"Hydration budget ({len(to_hydrate)}) reached across {len(ordered_items)} candidate "
            f"X links: {deferred_fallback} retained via search metadata, "
            f"{len(deferred_unhydrated_ids)} deferred without dated search metadata{suffix}"
        )
    if hydration_errors:
        if unrecovered_error_ids:
            extra_health["unrecovered_status_ids"] = list(unrecovered_error_ids)
        preview_err = ", ".join(unrecovered_error_ids[:10])
        err_suffix = f" [unrecovered ids: {preview_err}]" if preview_err else ""
        warnings.append(
            f"FxTwitter hydration failed on {hydration_errors} status(es)"
            + (f" ({fallback_kept} recovered from search metadata)" if fallback_kept else "")
            + err_suffix
        )
    return found, warnings, extra_health


def collect_x_posts(
    config: Mapping[str, Any],
    now: datetime,
    *,
    json_fetcher: JsonFetcher = _default_json_fetcher,
    text_fetcher: TextFetcher = _default_text_fetcher,
    env: Mapping[str, str] | None = None,
    preferred_source_ids: set[str] | None = None,
    cluster: bool = True,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Collect public X benchmark posts without treating attention as quality evidence."""
    now = now.astimezone(UTC)
    lookback_hours = int(config.get("lookback_hours", 168))
    since = now - timedelta(hours=lookback_hours) if lookback_hours > 0 else None
    limit = max(1, min(int(config.get("items_per_query", 25)), 100))
    exclude_retweets = bool(config.get("exclude_retweets", True))
    env_map = os.environ if env is None else env

    try:
        taxonomy = config.get("taxonomy")
        if not isinstance(taxonomy, Mapping) or not taxonomy:
            raise ValueError("X taxonomy must be a non-empty mapping")
        raw_ai_terms = config.get("ai_context_terms")
        ai_terms: Iterable[str] = (
            DEFAULT_AI_CONTEXT_TERMS if raw_ai_terms is None else list(raw_ai_terms)
        )
        provider = resolve_provider(config, env_map)

        extra_health: dict[str, Any] = {}
        if provider == "twitterapi_io":
            found, warnings = _collect_twitterapi_io(
                config,
                now=now,
                since=since,
                limit=limit,
                taxonomy=taxonomy,
                ai_terms=ai_terms,
                exclude_retweets=exclude_retweets,
                env=env_map,
                json_fetcher=json_fetcher,
            )
        elif provider == "socialdata":
            found, warnings = _collect_socialdata(
                config,
                now=now,
                since=since,
                limit=limit,
                taxonomy=taxonomy,
                ai_terms=ai_terms,
                exclude_retweets=exclude_retweets,
                env=env_map,
                json_fetcher=json_fetcher,
            )
        elif provider == "x_api_v2":
            found, warnings = _collect_x_api_v2(
                config,
                now=now,
                since=since,
                limit=limit,
                taxonomy=taxonomy,
                ai_terms=ai_terms,
                exclude_retweets=exclude_retweets,
                env=env_map,
                json_fetcher=json_fetcher,
            )
        elif provider == "rsshub":
            found, warnings = _collect_rsshub(
                config,
                now=now,
                since=since,
                limit=limit,
                taxonomy=taxonomy,
                ai_terms=ai_terms,
                exclude_retweets=exclude_retweets,
                env=env_map,
                text_fetcher=text_fetcher,
            )
        else:
            found, warnings, extra_health = _collect_free_or_brave_fxtwitter(
                config,
                provider=provider,
                now=now,
                since=since,
                limit=limit,
                taxonomy=taxonomy,
                ai_terms=ai_terms,
                exclude_retweets=exclude_retweets,
                env=env_map,
                json_fetcher=json_fetcher,
            )
    except Exception as error:
        return [], {
            "source": "X",
            "ok": False,
            "item_count": 0,
            "error": f"{type(error).__name__}: {error}",
        }

    raw_rows = list(found.values())
    observations = (
        cluster_observations(raw_rows, preferred_source_ids=preferred_source_ids)
        if cluster
        else sorted(
            raw_rows, key=lambda row: (row["published_at"], str(row["source_id"])), reverse=True
        )
    )
    health: dict[str, Any] = {
        "source": "X",
        "ok": True,
        "item_count": len(observations),
        "provider": provider,
        "error": "; ".join(warnings) if warnings else None,
    }
    health.update(extra_health)
    return observations, health
