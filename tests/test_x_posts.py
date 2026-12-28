from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest

from benchmark_radar.x_posts import (
    BRAVE_WEB_SEARCH_URL,
    GITHUB_ISSUES_SEARCH_URL,
    HN_SEARCH_BY_DATE_URL,
    SOCIALDATA_SEARCH_URL,
    TWITTERAPI_IO_SEARCH_URL,
    X_API_V2_RECENT_SEARCH_URL,
    cluster_observations,
    collect_x_posts,
    resolve_provider,
    select_primary_artifact_url,
)


def base_config(**overrides: Any) -> dict[str, Any]:
    cfg: dict[str, Any] = {
        "provider": "auto",
        "lookback_hours": 168,
        "items_per_query": 25,
        "queries": ['"new benchmark" (arxiv.org OR github.com)'],
        "hn_queries": ["x.com benchmark"],
        "github_queries": ['"x.com/" "/status/" benchmark'],
        "brave_queries": ['site:x.com "new benchmark"'],
        "taxonomy": {
            "benchmark": ["benchmark", "benchmarks", "leaderboard", "arena"],
            "evaluation": ["evaluation", "eval", "evals", "harness"],
            "dataset": ["dataset", "corpus"],
            "data_quality": ["contamination", "saturation"],
        },
    }
    cfg.update(overrides)
    return cfg


def test_auto_provider_defaults_to_free_public_and_upgrades_by_priority():
    cfg = base_config()
    assert resolve_provider(cfg, {}) == "free_public"
    assert resolve_provider(cfg, {"BRAVE_API_KEY": "b-key"}) == "free_public"
    assert resolve_provider(cfg, {"X_RSSHUB_BASE_URL": "https://rsshub.example"}) == "rsshub"
    assert (
        resolve_provider(
            cfg,
            {"X_RSSHUB_BASE_URL": "https://rsshub.example", "X_BEARER_TOKEN": "x-tok"},
        )
        == "x_api_v2"
    )
    assert (
        resolve_provider(
            cfg,
            {"X_BEARER_TOKEN": "x-tok", "SOCIALDATA_API_KEY": "sd-key"},
        )
        == "socialdata"
    )
    assert (
        resolve_provider(
            cfg,
            {
                "SOCIALDATA_API_KEY": "sd-key",
                "TWITTERAPI_IO_KEY": "tio-key",
            },
        )
        == "twitterapi_io"
    )

    with pytest.raises(RuntimeError, match="TWITTERAPI_IO_KEY"):
        resolve_provider(base_config(provider="twitterapi_io"), {})

    with pytest.raises(ValueError, match="Unsupported X provider"):
        resolve_provider(base_config(provider="nitter_cookie_scraper"), {})


def test_primary_artifact_url_excludes_internal_x_links_and_ranks_canonical_hosts():
    urls = [
        "https://x.com/i/article/2133441926883864576",
        "https://pbs.twimg.com/media/abc.jpg",
        "https://example.org/blog/eval-post",
        "https://github.com/org/new-agent-bench",
        "https://arxiv.org/abs/2612.02337",
    ]
    assert select_primary_artifact_url(urls) == "https://arxiv.org/abs/2612.02337"
    assert (
        select_primary_artifact_url(["https://x.com/user/status/123/photo/1", "https://t.co/xyz"])
        is None
    )


def test_free_public_discovers_links_and_hydrates_fxtwitter_including_x_articles():
    now = datetime(2026, 12, 22, 18, 0, tzinfo=UTC)
    article_ts = int(datetime(2026, 12, 20, 12, 0, tzinfo=UTC).timestamp())
    hardware_ts = int(datetime(2026, 12, 21, 12, 0, tzinfo=UTC).timestamp())
    release_ts = int(datetime(2026, 12, 21, 15, 0, tzinfo=UTC).timestamp())

    def fake_json(url: str, params=None, headers=None):
        if url == HN_SEARCH_BY_DATE_URL:
            if params["tags"] == "story":
                return {
                    "hits": [
                        {
                            "url": "https://x.com/HamelHusain/status/2133598108437316080",
                            "title": "HN link",
                        }
                    ],
                    "nbPages": 1,
                }
            return {
                "hits": [
                    {
                        "comment_text": "See https://twitter.com/hwguy/status/2133598108437316999",
                    }
                ],
                "nbPages": 1,
            }
        if url == GITHUB_ISSUES_SEARCH_URL:
            assert headers and headers["Authorization"] == "Bearer gh-token"
            return {
                "items": [
                    {
                        "body": "Announced at https://x.com/arcprize/status/2134000000000000100",
                    }
                ]
            }
        if url.endswith("/HamelHusain/status/2133598108437316080"):
            return {
                "code": 200,
                "tweet": {
                    "id": "2133598108437316080",
                    "text": "Audit public AI benchmarks https://x.com/i/article/2133441926883864576",
                    "created_timestamp": article_ts,
                    "likes": 920,
                    "retweets": 180,
                    "replies": 45,
                    "author": {
                        "screen_name": "HamelHusain",
                        "name": "Hamel Husain",
                        "description": "Working on LLM evals",
                    },
                    "article": {
                        "title": "Lies, Damned Lies, and AI Benchmarks",
                        "preview_text": (
                            "Why public LLM benchmark contamination and harness bugs matter."
                        ),
                    },
                    "raw_text": {
                        "facets": [
                            {
                                "type": "url",
                                "replacement": "https://x.com/i/article/2133441926883864576",
                            },
                            {
                                "type": "url",
                                "replacement": "https://hamel.dev/blog/posts/benchmarks/",
                            },
                        ]
                    },
                },
            }
        if url.endswith("/hwguy/status/2133598108437316999"):
            # Non-AI CPU microbenchmark should be filtered out by AI context gate
            return {
                "code": 200,
                "tweet": {
                    "id": "2133598108437316999",
                    "text": "New NVMe SSD filesystem benchmark throughput results on FreeBSD.",
                    "created_timestamp": hardware_ts,
                    "likes": 50,
                    "retweets": 5,
                    "replies": 2,
                    "author": {"screen_name": "hwguy", "name": "Storage Fan", "description": "zfs"},
                    "raw_text": {"facets": []},
                },
            }
        if url.endswith("/arcprize/status/2134000000000000100"):
            return {
                "code": 200,
                "tweet": {
                    "id": "2134000000000000100",
                    "text": "We release ARC-AGI-3 agent benchmark tasks and evaluation harness!",
                    "created_timestamp": release_ts,
                    "likes": 1500,
                    "retweets": 310,
                    "replies": 64,
                    "author": {
                        "screen_name": "arcprize",
                        "name": "ARC Prize",
                        "description": "AI evals",
                    },
                    "raw_text": {
                        "facets": [
                            {
                                "type": "url",
                                "replacement": "https://github.com/arcprize/ARC-AGI-3-Agents",
                            }
                        ]
                    },
                },
            }
        raise AssertionError(f"Unexpected URL {url}")

    observations, health = collect_x_posts(
        base_config(),
        now,
        json_fetcher=fake_json,
        env={"GITHUB_TOKEN": "gh-token"},
    )

    assert health["ok"] is True
    assert health["provider"] == "free_public"
    assert health["item_count"] == 2
    by_id = {row["source_id"]: row for row in observations}

    arc = by_id["2134000000000000100"]
    assert arc["primary_artifact_url"] == "https://github.com/arcprize/ARC-AGI-3-Agents"
    assert arc["metrics"] == {
        "likes": 1500.0,
        "reposts": 310.0,
        "replies": 64.0,
        "submissions": 1.0,
    }
    assert "benchmark" in arc["categories"]
    assert "evaluation" in arc["categories"]

    article = by_id["2133598108437316080"]
    assert article["title"] == "Lies, Damned Lies, and AI Benchmarks"
    assert article["primary_artifact_url"] == "https://hamel.dev/blog/posts/benchmarks/"
    assert "data_quality" in article["categories"]


def test_hydration_budget_and_failure_preserve_dated_search_fallback_and_report_counts():
    now = datetime(2026, 12, 22, 18, 0, tzinfo=UTC)

    def fake_json(url: str, params=None, headers=None):
        if url == BRAVE_WEB_SEARCH_URL:
            return {
                "web": {
                    "results": [
                        {
                            "url": "https://x.com/lab1/status/10000000000001",
                            "title": "Lab1 releases new LLM benchmark leaderboard",
                            "description": "Code at https://github.com/lab1/bench1",
                            "page_age": "2026-12-21T10:00:00Z",
                        },
                        {
                            "url": "https://x.com/lab2/status/10000000000002",
                            "title": "Lab2 releases agent evaluation benchmark",
                            "description": "Paper at https://arxiv.org/abs/2612.11111",
                            "page_age": "2026-12-21T11:00:00Z",
                        },
                    ]
                }
            }
        if "10000000000001" in url:
            raise TimeoutError("FxTwitter mirror timeout")
        raise AssertionError(f"Second candidate should be deferred by max_hydrations=1: {url}")

    observations, health = collect_x_posts(
        base_config(provider="brave_fxtwitter", max_hydrations=1, hydration_workers=1),
        now,
        json_fetcher=fake_json,
        env={"BRAVE_API_KEY": "brave-secret"},
    )

    assert health["ok"] is True
    assert len(observations) == 2
    assert "Hydration budget (1) reached across 2 candidate X links" in (health["error"] or "")
    assert "FxTwitter hydration failed on 1 status(es) (1 recovered from search metadata)" in (
        health["error"] or ""
    )


def test_twitterapi_io_and_socialdata_adapters_unpack_entities_and_skip_retweets():
    now = datetime(2026, 12, 22, 18, 0, tzinfo=UTC)

    def tio_json(url: str, params=None, headers=None):
        assert url == TWITTERAPI_IO_SEARCH_URL
        assert headers == {"X-API-Key": "tio-secret"}
        assert "-is:retweet" in params["query"]
        return {
            "tweets": [
                {
                    "id": "2100000000000000001",
                    "text": "Introducing FinEval: a new LLM evaluation benchmark https://t.co/abc",
                    "createdAt": "Sun Dec 21 15:00:00 +0000 2026",
                    "author": {"userName": "fineval_org", "name": "FinEval"},
                    "likeCount": 88,
                    "retweetCount": 19,
                    "replyCount": 4,
                    "entities": {"urls": [{"expanded_url": "https://arxiv.org/abs/2612.99999"}]},
                },
                {
                    "id": "2100000000000000002",
                    "text": "RT @fineval_org: Introducing FinEval LLM benchmark",
                    "createdAt": "Sun Dec 21 16:00:00 +0000 2026",
                    "author": {"userName": "reposter", "name": "Reposter"},
                },
            ]
        }

    tio_obs, tio_health = collect_x_posts(
        base_config(provider="twitterapi_io"),
        now,
        json_fetcher=tio_json,
        env={"TWITTERAPI_IO_KEY": "tio-secret"},
    )
    assert tio_health["ok"] is True
    assert len(tio_obs) == 1
    assert tio_obs[0]["primary_artifact_url"] == "https://arxiv.org/abs/2612.99999"
    assert tio_obs[0]["url"] == "https://x.com/fineval_org/status/2100000000000000001"

    def sd_json(url: str, params=None, headers=None):
        assert url == SOCIALDATA_SEARCH_URL
        assert headers == {"Authorization": "Bearer sd-secret"}
        return {
            "tweets": [
                {
                    "id_str": "2100000000000000009",
                    "full_text": "Open-sourcing CodeJudge: coding agent evaluation dataset https://t.co/def",
                    "tweet_created_at": "2026-12-21T14:30:00Z",
                    "user": {"screen_name": "codejudge", "name": "CodeJudge Team"},
                    "favorite_count": 120,
                    "retweet_count": 30,
                    "reply_count": 7,
                    "entities": {
                        "urls": [{"expanded_url": "https://huggingface.co/datasets/cj/codejudge"}]
                    },
                }
            ]
        }

    sd_obs, sd_health = collect_x_posts(
        base_config(provider="socialdata"),
        now,
        json_fetcher=sd_json,
        env={"SOCIALDATA_API_KEY": "sd-secret"},
    )
    assert sd_health["ok"] is True
    assert len(sd_obs) == 1
    assert sd_obs[0]["primary_artifact_url"] == "https://huggingface.co/datasets/cj/codejudge"
    assert sd_obs[0]["metrics"]["likes"] == 120.0


def test_x_api_v2_clamps_7day_window_and_omits_paid_user_expansion_by_default():
    now = datetime(2026, 12, 22, 18, 0, tzinfo=UTC)
    seen_params: list[dict[str, Any]] = []

    def v2_json(url: str, params=None, headers=None):
        assert url == X_API_V2_RECENT_SEARCH_URL
        assert headers == {"Authorization": "Bearer x-v2-token"}
        seen_params.append(dict(params))
        return {
            "data": [
                {
                    "id": "2100000000000000555",
                    "created_at": "2026-12-21T20:00:00Z",
                    "author_id": "42",
                    "text": "Short preview...",
                    "note_tweet": {
                        "text": (
                            "Full Note Tweet: releasing ReasoningArena LLM benchmark leaderboard!"
                        ),
                        "entities": {
                            "urls": [{"unwound_url": "https://github.com/org/reasoning-arena"}]
                        },
                    },
                    "public_metrics": {
                        "like_count": 300,
                        "retweet_count": 55,
                        "reply_count": 12,
                    },
                }
            ]
        }

    obs, health = collect_x_posts(
        base_config(provider="x_api_v2", lookback_hours=240, items_per_query=5),
        now,
        json_fetcher=v2_json,
        env={"X_BEARER_TOKEN": "x-v2-token"},
    )
    assert health["ok"] is True
    assert len(obs) == 1
    assert "expansions" not in seen_params[0]
    assert seen_params[0]["max_results"] == 10
    # Clamped within 7 days of `now` even though lookback_hours=240 (10 days)
    assert seen_params[0]["start_time"] == "2026-12-15T18:02:00Z"
    assert obs[0]["url"] == "https://x.com/i/status/2100000000000000555"
    assert obs[0]["primary_artifact_url"] == "https://github.com/org/reasoning-arena"


def test_rsshub_parses_rss_feed_and_extracts_external_anchors():
    now = datetime(2026, 12, 22, 18, 0, tzinfo=UTC)
    rss_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0">
      <channel>
        <title>Twitter @arcprize</title>
        <item>
          <title>New ARC-AGI agent evaluation results</title>
          <description><![CDATA[<p>New ARC-AGI agent evaluation benchmark paper: <a href="https://arxiv.org/abs/2612.54321">arXiv</a></p>]]></description>
          <pubDate>Mon, 21 Dec 2026 12:00:00 GMT</pubDate>
          <link>https://x.com/arcprize/status/2134999999999999999</link>
          <author>ARC Prize</author>
        </item>
      </channel>
    </rss>"""

    def rss_text(url: str, params=None, headers=None):
        assert url == "https://rsshub.example/twitter/user/arcprize"
        assert params == {"key": "secret-key"}
        return rss_xml

    obs, health = collect_x_posts(
        base_config(provider="rsshub", queries=[], accounts=["@arcprize"]),
        now,
        text_fetcher=rss_text,
        env={"X_RSSHUB_BASE_URL": "https://rsshub.example/", "X_RSSHUB_KEY": "secret-key"},
    )
    assert health["ok"] is True
    assert len(obs) == 1
    assert obs[0]["source_id"] == "2134999999999999999"
    assert obs[0]["primary_artifact_url"] == "https://arxiv.org/abs/2612.54321"


def test_exact_artifact_clustering_keeps_immutable_numeric_status_id():
    rows = [
        {
            "id": "x:100",
            "source": "X",
            "source_id": "100",
            "title": "Author announcement thread",
            "url": "https://x.com/author/status/100",
            "published_at": "2026-12-21T10:00:00+00:00",
            "authors": ["@author"],
            "categories": ["benchmark"],
            "primary_artifact_url": "https://huggingface.co/papers/2612.02337",
            "metrics": {"likes": 500.0, "reposts": 90.0, "replies": 20.0},
            "rationale": ["Matched A"],
        },
        {
            "id": "x:99",
            "source": "X",
            "source_id": "99",
            "title": "Early paper bot share",
            "url": "https://x.com/bot/status/99",
            "published_at": "2026-12-21T09:00:00+00:00",
            "authors": ["@bot"],
            "categories": ["evaluation"],
            "primary_artifact_url": "https://arxiv.org/pdf/2612.02337v2.pdf",
            "metrics": {"likes": 10.0, "reposts": 2.0, "replies": 1.0},
            "rationale": ["Matched B"],
        },
        {
            "id": "x:200",
            "source": "X",
            "source_id": "200",
            "title": "Post linking GitHub trending",
            "url": "https://x.com/a/status/200",
            "published_at": "2026-12-21T11:00:00+00:00",
            "authors": ["@a"],
            "categories": ["benchmark"],
            "primary_artifact_url": "https://github.com/trending",
            "metrics": {"likes": 5.0, "reposts": 1.0, "replies": 0.0},
            "rationale": [],
        },
        {
            "id": "x:201",
            "source": "X",
            "source_id": "201",
            "title": "Unrelated post linking GitHub trending",
            "url": "https://x.com/b/status/201",
            "published_at": "2026-12-21T12:00:00+00:00",
            "authors": ["@b"],
            "categories": ["benchmark"],
            "primary_artifact_url": "https://github.com/trending",
            "metrics": {"likes": 8.0, "reposts": 2.0, "replies": 0.0},
            "rationale": [],
        },
    ]

    clustered = cluster_observations(rows)
    # Two arxiv/hf-papers posts merge under 99; two github.com/trending posts stay apart
    assert len(clustered) == 3
    by_id = {row["source_id"]: row for row in clustered}
    merged = by_id["99"]
    assert merged["metrics"] == {
        "likes": 510.0,
        "reposts": 92.0,
        "replies": 21.0,
        "submissions": 2.0,
    }
    assert merged["categories"] == ["benchmark", "evaluation"]
    assert merged["supporting_observations"][0]["source_id"] == "100"

    preserved = cluster_observations(rows[:2], preferred_source_ids={"100"})
    assert preserved[0]["source_id"] == "100"


def test_future_posts_are_excluded_and_malformed_payload_is_visible_failure():
    now = datetime(2026, 12, 22, 18, 0, tzinfo=UTC)

    obs, health = collect_x_posts(
        base_config(provider="twitterapi_io"),
        now,
        json_fetcher=lambda *_a, **_kw: {
            "tweets": [
                {
                    "id": "999",
                    "text": "Future LLM benchmark evaluation",
                    "createdAt": "2026-12-25T00:00:00Z",
                }
            ]
        },
        env={"TWITTERAPI_IO_KEY": "k"},
    )
    assert obs == []
    assert health["ok"] is True

    bad_obs, bad_health = collect_x_posts(
        base_config(provider="twitterapi_io"),
        now,
        json_fetcher=lambda *_a, **_kw: {"unexpected": True},
        env={"TWITTERAPI_IO_KEY": "k"},
    )
    assert bad_obs == []
    assert bad_health["ok"] is False
    assert "tweets array" in bad_health["error"]


def test_long_note_tweets_classify_on_complete_text_and_keep_all_page_results():
    now = datetime(2026, 12, 22, 18, 0, tzinfo=UTC)
    long_intro = " ".join(["Introductory background narrative without trigger terms."] * 16)
    tail = "At the end we release a new coding agent benchmark leaderboard on https://github.com/org/bench."
    tweets = [
        {
            "id": f"210000000000000010{i}",
            "text": f"{long_intro} {tail} (#{i})",
            "createdAt": "2026-12-21T12:00:00Z",
            "author": {"userName": f"author_{i}", "name": f"Author {i}"},
        }
        for i in range(4)
    ]

    obs, health = collect_x_posts(
        base_config(provider="twitterapi_io", items_per_query=1),
        now,
        json_fetcher=lambda *_a, **_kw: {"tweets": tweets},
        env={"TWITTERAPI_IO_KEY": "k"},
        cluster=False,
    )
    assert health["ok"] is True
    # All 4 returned records are classified on full text and retained despite items_per_query=1
    assert len(obs) == 4
    assert len(obs[0]["summary"]) <= 561


def test_total_fxtwitter_outage_without_fallback_fails_health_for_carry_forward():
    now = datetime(2026, 12, 22, 18, 0, tzinfo=UTC)

    def outage_json(url: str, params=None, headers=None):
        if url == HN_SEARCH_BY_DATE_URL:
            return {
                "hits": [{"url": "https://x.com/arcprize/status/2134000000000000100"}],
                "nbPages": 1,
            }
        raise TimeoutError("FxTwitter total outage")

    obs, health = collect_x_posts(
        base_config(provider="free_public"),
        now,
        json_fetcher=outage_json,
        env={},
    )
    assert obs == []
    assert health["ok"] is False
    assert "FxTwitter hydration failed on all" in (health["error"] or "")


def test_hn_traverses_multiple_pages_and_brave_fallback_isolates_result_url():
    now = datetime(2026, 12, 22, 18, 0, tzinfo=UTC)
    ts = int(datetime(2026, 12, 21, 14, 0, tzinfo=UTC).timestamp())

    def hn_multi_json(url: str, params=None, headers=None):
        if url == HN_SEARCH_BY_DATE_URL:
            if params["tags"] == "comment":
                return {"hits": [], "nbPages": 1}
            if params["page"] == 0:
                return {
                    "hits": [{"url": "https://x.com/a/status/11111111111111"}],
                    "nbPages": 2,
                    "nbHits": 2,
                }
            return {
                "hits": [{"url": "https://x.com/b/status/22222222222222"}],
                "nbPages": 2,
                "nbHits": 2,
            }
        status_id = url.rsplit("/", 1)[-1]
        return {
            "code": 200,
            "tweet": {
                "id": status_id,
                "text": f"Releasing LLM evaluation benchmark #{status_id}",
                "created_timestamp": ts,
                "author": {"screen_name": f"u_{status_id[:3]}", "name": "Eval Lab"},
                "raw_text": {"facets": []},
            },
        }

    obs, health = collect_x_posts(
        base_config(provider="free_public", hn_queries=["x.com benchmark"]),
        now,
        json_fetcher=hn_multi_json,
        env={},
        cluster=False,
    )
    assert health["ok"] is True
    assert {row["source_id"] for row in obs} == {"11111111111111", "22222222222222"}

    # Snippet-referenced status must not inherit the main search result's fallback metadata
    def brave_snippet_json(url: str, params=None, headers=None):
        if url == BRAVE_WEB_SEARCH_URL:
            return {
                "web": {
                    "results": [
                        {
                            "url": "https://x.com/main_lab/status/33333333333333",
                            "title": "Main lab releases new LLM benchmark leaderboard",
                            "description": (
                                "Replying to https://x.com/other/status/44444444444444 "
                                "with https://github.com/main_lab/bench"
                            ),
                            "page_age": "2026-12-21T10:00:00Z",
                        }
                    ]
                }
            }
        raise TimeoutError("FxTwitter unavailable")

    b_obs, b_health = collect_x_posts(
        base_config(provider="brave_fxtwitter", hydration_workers=1),
        now,
        json_fetcher=brave_snippet_json,
        env={"BRAVE_API_KEY": "b"},
        cluster=False,
    )
    assert b_health["ok"] is True
    assert [row["source_id"] for row in b_obs] == ["33333333333333"]


def test_metered_search_adapters_paginate_and_report_remaining_cursors():
    now = datetime(2026, 12, 22, 18, 0, tzinfo=UTC)

    # 1. SocialData follows next_cursor across pages and warns with cursor if max_pages is hit
    sd_calls: list[dict] = []

    def sd_fetcher(url: str, params=None, headers=None):
        sd_calls.append(dict(params or {}))
        cursor = (params or {}).get("cursor")
        if not cursor:
            return {
                "tweets": [
                    {
                        "id_str": "5001",
                        "tweet_created_at": "2026-12-22T12:00:00Z",
                        "full_text": "New LLM evaluation benchmark https://arxiv.org/abs/2612.00001",
                        "user": {"screen_name": "lab_a", "name": "Lab A"},
                    }
                ],
                "next_cursor": "sd_cur_2",
            }
        return {
            "tweets": [
                {
                    "id_str": "5002",
                    "tweet_created_at": "2026-12-22T11:00:00Z",
                    "full_text": "Second LLM evaluation benchmark https://arxiv.org/abs/2612.00002",
                    "user": {"screen_name": "lab_b", "name": "Lab B"},
                }
            ],
            "next_cursor": "sd_cur_3",
        }

    obs, health = collect_x_posts(
        base_config(provider="socialdata", queries=["benchmark"], max_pages=2),
        now,
        json_fetcher=sd_fetcher,
        env={"SOCIALDATA_API_KEY": "sd-key"},
        cluster=False,
    )
    assert health["ok"] is True
    assert {r["source_id"] for r in obs} == {"5001", "5002"}
    assert len(sd_calls) == 2 and sd_calls[1].get("cursor") == "sd_cur_2"
    assert "next_cursor=sd_cur_3" in (health["error"] or "")

    # 2. TwitterAPI.io follows next_cursor and reports remaining cursor at max_pages
    tw_calls: list[dict] = []

    def tw_fetcher(url: str, params=None, headers=None):
        tw_calls.append(dict(params or {}))
        if not (params or {}).get("cursor"):
            return {
                "tweets": [
                    {
                        "id": "6001",
                        "createdAt": "2026-12-22T12:00:00Z",
                        "text": "New agent benchmark release https://github.com/org/bench1",
                        "author": {"userName": "lab_c", "name": "Lab C"},
                    }
                ],
                "has_next_page": True,
                "next_cursor": "tw_cur_2",
            }
        return {
            "tweets": [
                {
                    "id": "6002",
                    "createdAt": "2026-12-22T11:00:00Z",
                    "text": "Another agent benchmark release https://github.com/org/bench2",
                    "author": {"userName": "lab_d", "name": "Lab D"},
                }
            ],
            "has_next_page": True,
            "next_cursor": "tw_cur_3",
        }

    obs, health = collect_x_posts(
        base_config(provider="twitterapi_io", queries=["benchmark"], max_pages=2),
        now,
        json_fetcher=tw_fetcher,
        env={"TWITTERAPI_IO_KEY": "tw-key"},
        cluster=False,
    )
    assert health["ok"] is True
    assert {r["source_id"] for r in obs} == {"6001", "6002"}
    assert len(tw_calls) == 2 and tw_calls[1].get("cursor") == "tw_cur_2"
    assert "next_cursor=tw_cur_3" in (health["error"] or "")

    # 3. X API v2 follows meta.next_token and reports remaining token at max_pages
    x_calls: list[dict] = []

    def x_fetcher(url: str, params=None, headers=None):
        x_calls.append(dict(params or {}))
        if not (params or {}).get("next_token"):
            return {
                "data": [
                    {
                        "id": "7001",
                        "created_at": "2026-12-22T12:00:00Z",
                        "text": "New reasoning benchmark https://arxiv.org/abs/2612.00010",
                        "public_metrics": {},
                    }
                ],
                "meta": {"result_count": 1, "next_token": "x_tok_2"},
            }
        return {
            "data": [
                {
                    "id": "7002",
                    "created_at": "2026-12-22T11:00:00Z",
                    "text": "Second reasoning benchmark https://arxiv.org/abs/2612.00011",
                    "public_metrics": {},
                }
            ],
            "meta": {"result_count": 1, "next_token": "x_tok_3"},
        }

    obs, health = collect_x_posts(
        base_config(provider="x_api_v2", queries=["benchmark"], max_pages=2),
        now,
        json_fetcher=x_fetcher,
        env={"X_BEARER_TOKEN": "x-tok"},
        cluster=False,
    )
    assert health["ok"] is True
    assert {r["source_id"] for r in obs} == {"7001", "7002"}
    assert len(x_calls) == 2 and x_calls[1].get("next_token") == "x_tok_2"
    assert "next_token=x_tok_3" in (health["error"] or "")


def test_brave_full_lookback_pagination_and_complete_deferred_ids():
    now = datetime(2026, 12, 28, 18, 0, tzinfo=UTC)
    ts = int(datetime(2026, 12, 27, 12, 0, tzinfo=UTC).timestamp())
    brave_calls: list[dict] = []

    def brave_paged_fetcher(url: str, params=None, headers=None):
        if url == BRAVE_WEB_SEARCH_URL:
            brave_calls.append(dict(params or {}))
            offset = int((params or {}).get("offset") or 0)
            if offset == 0:
                return {
                    "query": {"more_results_available": True},
                    "web": {
                        "results": [
                            {
                                "url": f"https://x.com/lab/status/800{i:02d}",
                                "title": f"Benchmark {i}",
                                "description": "",
                            }
                            for i in range(1, 8)
                        ]
                    },
                }
            return {
                "query": {"more_results_available": True},
                "web": {
                    "results": [
                        {
                            "url": f"https://x.com/lab/status/800{i:02d}",
                            "title": f"Benchmark {i}",
                            "description": "",
                        }
                        for i in range(8, 13)
                    ]
                },
            }
        status_id = url.rsplit("/", 1)[-1]
        return {
            "code": 200,
            "tweet": {
                "id": status_id,
                "text": f"Releasing LLM evaluation benchmark {status_id}",
                "created_timestamp": ts,
                "author": {"screen_name": "lab", "name": "Eval Lab"},
                "raw_text": {"facets": []},
            },
        }

    obs, health = collect_x_posts(
        base_config(
            provider="brave_fxtwitter",
            lookback_hours=720,
            brave_queries=['site:x.com "benchmark"'],
            brave_pages=2,
            max_hydrations=1,
            hydration_workers=1,
        ),
        now,
        json_fetcher=brave_paged_fetcher,
        env={"BRAVE_API_KEY": "b"},
        cluster=False,
    )
    assert health["ok"] is True
    assert len(brave_calls) == 2
    assert brave_calls[0]["freshness"] == "2026-11-28to2026-12-28"
    assert brave_calls[1].get("offset") == 1
    assert "offset=2" in (health["error"] or "")
    assert len(obs) == 1
    assert len(health["deferred_status_ids"]) == 11
    expected_deferred = {f"800{i:02d}" for i in range(2, 13)}
    assert set(health["deferred_status_ids"]) == expected_deferred
    for sid in expected_deferred:
        assert sid in (health["error"] or "")
