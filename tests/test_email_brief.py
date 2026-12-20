"""Daily and weekly emails: what they render, who they reach, and when they refuse (#977, #979)."""

from __future__ import annotations

import html
import json
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest

from benchmark_radar import email_brief
from benchmark_radar.blog_content import build_post
from benchmark_radar.blog_lead import dated_title
from benchmark_radar.email_brief import (
    EmailError,
    broadcast_body,
    check_segments,
    create_broadcast,
    most_cited_new_benchmarks,
    render_email,
    render_weekly_email,
    segment_ids_for,
)

WORKFLOW = Path(".github/workflows/send-email.yml")


def _snapshot(day: str = "2026-10-26", bullets: list[str] | None = None) -> dict:
    return {
        "date": day,
        "generated_at": f"{day}T05:30:00Z",
        "briefing": {
            "bullets": ["First <finding> & why it matters."] if bullets is None else bullets,
            "bullets_zh": ["第一条发现。"],
        },
        "evidence_items": [],
    }


def test_the_email_is_the_english_briefing_with_a_link_and_unsubscribe():
    brief = render_email(_snapshot())
    # #1107: the subject is the page title, so the email and post read as one.
    assert brief.subject == build_post(_snapshot()).title
    assert "First &lt;finding&gt; &amp; why it matters." in brief.html
    # One language only: the hidden Chinese body of the blog page must not leak.
    assert "第一条" not in brief.html
    assert 'href="https://benchmark-radar.org/blog/2026-10-26/"' in brief.html
    # Kit's template adds the unsubscribe link and address once; the body must
    # not add a second copy.
    assert "unsubscribe_url" not in brief.html
    assert "{{ address }}" not in brief.html


def test_a_day_without_briefing_bullets_is_not_sent():
    with pytest.raises(EmailError, match="no stored briefing"):
        render_email(_snapshot(bullets=[" ", ""]))


@pytest.mark.parametrize("day", ["2026-10-26", "2026-10-27", "2026-11-01"])
def test_daily_and_weekly_cadences_target_only_their_own_segments(day):
    # 2026-10-26 is a Monday: Weekly no longer receives Monday's daily brief (#979).
    assert segment_ids_for(day, 11, 22) == [11]
    assert segment_ids_for(day, 11, 22, cadence="daily") == [11]
    assert segment_ids_for(day, 11, 22, cadence="weekly") == [22]


def test_unknown_cadence_is_refused():
    with pytest.raises(EmailError, match="unsupported email cadence"):
        segment_ids_for("2026-10-26", 11, 22, cadence="monthly")


def test_one_segment_id_for_both_cadences_is_refused():
    with pytest.raises(EmailError, match="must differ"):
        segment_ids_for("2026-10-26", 5, 5)


def test_the_broadcast_targets_segments_and_is_never_public():
    brief = render_email(_snapshot())
    when = datetime(2026, 10, 26, 8, 10, tzinfo=UTC)
    body = broadcast_body(brief, [11, 22], send_at=when)
    assert body["public"] is False
    assert body["send_at"] == "2026-10-26T08:10:00+00:00"
    assert body["subscriber_filter"] == [{"any": [{"type": "segment", "ids": [11, 22]}]}]
    assert broadcast_body(brief, [11], send_at=None)["send_at"] is None


def _fake_kit(monkeypatch, responses: list):
    calls = []

    def fake(method, path, api_key, body=None):
        calls.append((method, path, body))
        return responses.pop(0)

    monkeypatch.setattr(email_brief, "_kit", fake)
    return calls


def test_segments_must_exist_under_their_names(monkeypatch):
    page = {
        "segments": [{"id": 11, "name": "Daily"}, {"id": 22, "name": "Weekly"}],
        "pagination": {"has_next_page": False},
    }
    _fake_kit(monkeypatch, [page])
    check_segments("key", 11, 22)
    _fake_kit(monkeypatch, [page])
    with pytest.raises(EmailError, match="should be named 'Weekly'"):
        check_segments("key", 11, 99)


def test_segment_lookup_follows_pagination(monkeypatch):
    calls = _fake_kit(
        monkeypatch,
        [
            {
                "segments": [{"id": 11, "name": "Daily"}],
                "pagination": {"has_next_page": True, "end_cursor": "abc"},
            },
            {"segments": [{"id": 22, "name": "Weekly"}], "pagination": {"has_next_page": False}},
        ],
    )
    check_segments("key", 11, 22)
    assert calls[1][1].endswith("&after=abc")


def test_a_cursor_with_base64_symbols_is_url_encoded(monkeypatch):
    calls = _fake_kit(
        monkeypatch,
        [
            {
                "segments": [{"id": 11, "name": "Daily"}],
                "pagination": {"has_next_page": True, "end_cursor": "Wzc+XQ=="},
            },
            {"segments": [{"id": 22, "name": "Weekly"}], "pagination": {"has_next_page": False}},
        ],
    )
    check_segments("key", 11, 22)
    assert calls[1][1].endswith("&after=Wzc%2BXQ%3D%3D")


def test_a_scheduled_send_must_come_back_with_an_id_and_a_send_time(monkeypatch):
    brief = render_email(_snapshot())
    body = broadcast_body(brief, [11], send_at=datetime(2026, 10, 26, 8, 10, tzinfo=UTC))
    _fake_kit(monkeypatch, [{"broadcast": {"id": 7, "send_at": "2026-10-26T08:10:00Z"}}])
    assert create_broadcast("key", body)["id"] == 7
    _fake_kit(monkeypatch, [{"broadcast": {}}])
    with pytest.raises(EmailError, match="no broadcast id"):
        create_broadcast("key", body)
    _fake_kit(monkeypatch, [{"broadcast": {"id": 8, "send_at": None}}])
    with pytest.raises(EmailError, match="without a send time"):
        create_broadcast("key", body)


def _write_snapshot(tmp_path: Path) -> Path:
    snapshots = tmp_path / "snapshots"
    snapshots.mkdir()
    real = sorted(Path("data/snapshots").glob("*.json"))[-1]
    (snapshots / real.name).write_text(real.read_text(encoding="utf-8"), encoding="utf-8")
    return snapshots


def test_preview_renders_without_any_kit_credentials(tmp_path, monkeypatch):
    monkeypatch.delenv("KIT_API_KEY", raising=False)
    snapshots = _write_snapshot(tmp_path)
    day = json.loads(next(snapshots.glob("*.json")).read_text(encoding="utf-8"))["date"]
    out = tmp_path / "email.html"
    code = email_brief.main(["--date", day, "--snapshots", str(snapshots), "--out", str(out)])
    assert code == 0
    assert f"/blog/{day}/" in out.read_text(encoding="utf-8")


def test_a_live_mode_without_credentials_fails_before_calling_kit(tmp_path, monkeypatch):
    monkeypatch.delenv("KIT_API_KEY", raising=False)
    monkeypatch.setattr(email_brief, "_kit", lambda *a, **k: pytest.fail("Kit was called"))
    snapshots = _write_snapshot(tmp_path)
    day = json.loads(next(snapshots.glob("*.json")).read_text(encoding="utf-8"))["date"]
    args = ["--date", day, "--snapshots", str(snapshots), "--out", str(tmp_path / "e.html")]
    assert email_brief.main([*args, "--mode", "send"]) == 1


def test_a_missing_snapshot_day_is_an_error(tmp_path):
    snapshots = _write_snapshot(tmp_path)
    out = tmp_path / "e.html"
    args = ["--date", "1999-01-01", "--snapshots", str(snapshots), "--out", str(out)]
    assert email_brief.main(args) == 1
    assert not out.exists()


def test_the_workflow_records_the_day_before_it_calls_kit():
    """A lost Kit response must block a resend, so the tag push comes first."""
    workflow = WORKFLOW.read_text(encoding="utf-8")
    preflight = workflow.index("--preflight")
    tag_push = workflow.index('git push --porcelain "$remote"')
    send = workflow.index("- name: Send or save to Kit")
    # Checks that can fail run before the day is recorded; the POST runs after.
    assert preflight < tag_push < send
    # Only a git "absent" answer (exit 2) may lead to a send.
    assert 'elif [ "$ls_code" -ne 2 ]; then' in workflow
    assert "persist-credentials: false" in workflow
    # A finished deploy starts the send; the 22:00 cron is the catch-up.
    assert re.search(r"workflow_run:\n\s+workflows: \[Deploy Dashboard\]", workflow)
    assert 'fromJSON(\'["success", "failure"]\')' in workflow
    # A failed deploy may send only if its Pages step published.
    assert 'select(.name == "deploy-complete")' in workflow
    assert re.search(r'^\s+- cron: "0 22 \* \* \*"$', workflow, re.M)
    assert "cancel-in-progress: false" in workflow
    assert "github.ref == 'refs/heads/main'" in workflow
    # The key reaches only the two steps that call Kit, and a preview gets none.
    assert workflow.count("secrets.KIT_API_KEY") == 2
    assert "needs.plan.outputs.mode != 'preview' && secrets.KIT_API_KEY || ''" in workflow
    # Manual runs default to a preview of the daily brief, and can select weekly.
    assert re.search(r"options: \[daily, weekly\]\n\s+default: daily", workflow)
    assert re.search(r"options: \[preview, draft, send\]\n\s+default: preview", workflow)
    # Mondays schedule both cadences through the same send job; other days run daily only.
    assert 'cadences=\'["daily", "weekly"]\'' in workflow
    assert "cadences='[\"daily\"]'" in workflow
    # Daily and weekly use distinct tags so neither blocks or duplicates the other.
    assert 'tag_name="email/weekly/${DAY}"' in workflow
    assert 'tag_name="email/${DAY}"' in workflow
    assert "fail-fast: false" in workflow
    assert "max-parallel: 1" in workflow


def test_preflight_checks_segments_but_never_creates_a_broadcast(tmp_path, monkeypatch):
    snapshots = _write_snapshot(tmp_path)
    day = json.loads(next(snapshots.glob("*.json")).read_text(encoding="utf-8"))["date"]
    monkeypatch.setenv("KIT_API_KEY", "key")
    monkeypatch.setenv("KIT_DAILY_SEGMENT_ID", "11")
    monkeypatch.setenv("KIT_WEEKLY_SEGMENT_ID", "22")
    calls = _fake_kit(
        monkeypatch,
        [
            {
                "segments": [{"id": 11, "name": "Daily"}, {"id": 22, "name": "Weekly"}],
                "pagination": {"has_next_page": False},
            }
        ],
    )
    args = ["--date", day, "--snapshots", str(snapshots), "--out", str(tmp_path / "e.html")]
    assert email_brief.main([*args, "--mode", "send", "--preflight"]) == 0
    assert [method for method, _, _ in calls] == ["GET"]


def test_the_live_check_does_not_pipe_curl_into_grep_q():
    """Under pipefail, `curl | grep -q` fails on a match, so a live brief never sent."""
    workflow = WORKFLOW.read_text(encoding="utf-8")
    assert not re.search(r"curl[^\n|]*\|\s*grep -q", workflow)
    assert 'page="$(curl -fsS --max-time 30 "$url" || true)"' in workflow


@pytest.mark.parametrize("case", ["no_share", "share", "no_candidates"])
def test_email_and_blog_headings_share_the_committed_history(tmp_path, monkeypatch, case):
    from benchmark_radar.blog import build_posts
    from benchmark_radar.snapshots import load_snapshots

    def item(name, score):
        return {
            "source": "arXiv",
            "source_id": name,
            "title": f"{name}: a benchmark release",
            "url": f"https://example.org/{score}",
            "published_at": "2026-10-25T00:00:00Z",
            "event_kind": "released",
            "categories": [],
            "metrics": {},
            "evidence_score": 0,
            "relevance_score": 0,
            "recency_score": 0,
            "adoption_score": 0,
            "total_score": score,
            "rationale": [],
        }

    snapshots = tmp_path / "snapshots"
    snapshots.mkdir()
    old = item("OldBench", 99)
    new = item("New & Safe Bench", 80)
    for day, items in [("2026-10-25", [old]), ("2026-10-26", [old, new])]:
        snapshot = _snapshot(day)
        snapshot.update(
            schema_version=2,
            since=f"{day}T00:00:00Z",
            evidence_items=[] if case == "no_candidates" else items,
            attention={"observations": []},
            ingest_health=[],
            producer_health=[],
            discovery_state={},
        )
        snapshot["briefing"]["date"] = day
        if case == "share":
            snapshot["share"] = {"cards": [{"title": "CardBench: a stored share pick"}]}
        (snapshots / f"{day}.json").write_text(json.dumps(snapshot), encoding="utf-8")

    days = load_snapshots(snapshots)
    post = next(post for post in build_posts(days) if post.slug == "2026-10-26")
    dated = dated_title("2026-10-26")[0]
    if case == "no_share":
        assert post.title == f"{dated}: New & Safe Bench"
    elif case == "share":
        assert post.title == f"{dated}: CardBench"
    else:
        assert post.title == dated

    monkeypatch.setattr(email_brief, "_kit", lambda *a, **k: pytest.fail("Kit was called"))
    out = tmp_path / "email.html"
    assert (
        email_brief.main(["--date", "2026-10-26", "--snapshots", str(snapshots), "--out", str(out)])
        == 0
    )
    rendered = out.read_text(encoding="utf-8")
    heading = re.search(r"<h1[^>]*>(.*?)</h1>", rendered).group(1)
    assert html.unescape(heading) == post.title
    assert heading == html.escape(post.title, quote=True)
    assert 'href="https://benchmark-radar.org/blog/2026-10-26/"' in rendered


# --- Chinese email (issue #1538) --------------------------------------------


def test_the_chinese_email_sends_the_chinese_bullets_and_links_the_chinese_page():
    post = build_post(_snapshot())
    brief = render_email(_snapshot(), lang="zh")
    assert "第一条发现。" in brief.html
    assert "First &lt;finding&gt;" not in brief.html
    assert f'href="{post.zh_canonical}"' in brief.html
    assert brief.subject == post.title_zh
    assert brief.lang == "zh"
    assert "(zh)" in broadcast_body(brief, [1], send_at=None)["description"]


def test_a_day_without_chinese_bullets_is_not_sent_in_chinese():
    snapshot = _snapshot()
    del snapshot["briefing"]["bullets_zh"]
    with pytest.raises(EmailError, match="bullets_zh"):
        render_email(snapshot, lang="zh")


def test_the_default_language_is_still_english():
    assert render_email(_snapshot()) == render_email(_snapshot(), lang="en")


def test_preview_with_lang_zh_links_the_chinese_page(tmp_path, monkeypatch):
    monkeypatch.delenv("KIT_API_KEY", raising=False)
    snapshots = tmp_path / "snapshots"
    snapshots.mkdir()
    (snapshots / "2026-10-26.json").write_text(json.dumps(_snapshot()), encoding="utf-8")
    monkeypatch.setattr(email_brief, "load_snapshots", lambda _dir: [_snapshot()])
    out = tmp_path / "email.html"
    args = ["--date", "2026-10-26", "--snapshots", str(snapshots), "--out", str(out)]
    assert email_brief.main([*args, "--lang", "zh"]) == 0
    assert "/blog/zh/2026-10-26/" in out.read_text(encoding="utf-8")


# --- Weekly roundup (issue #979) --------------------------------------------


def test_weekly_roundup_for_fixed_committed_week_has_seven_days_and_most_cited_section(
    tmp_path, monkeypatch
):
    """Render the real committed week 2026-12-08..2026-12-14 without Kit secrets."""
    monkeypatch.delenv("KIT_API_KEY", raising=False)
    monkeypatch.setattr(email_brief, "_kit", lambda *a, **k: pytest.fail("Kit was called"))
    out = tmp_path / "weekly.html"
    code = email_brief.main(
        ["--date", "2026-12-14", "--cadence", "weekly", "--mode", "preview", "--out", str(out)]
    )
    assert code == 0
    rendered = out.read_text(encoding="utf-8")

    # Seven day lines in chronological order, each linking /blog/<date>/ with a lead finding.
    expected_days = [f"2026-12-{day:02d}" for day in range(8, 15)]
    ul_match = re.search(r"<ul[^>]*>(.*?)</ul>", rendered, re.S)
    assert ul_match is not None
    day_items = re.findall(r"<li[^>]*>(.*?)</li>", ul_match.group(1), re.S)
    assert len(day_items) == 7
    for day, item in zip(expected_days, day_items, strict=True):
        assert f'href="https://benchmark-radar.org/blog/{day}/"' in item
        # Each line carries a non-empty lead finding beyond the date link.
        plain = html.unescape(re.sub(r"<[^>]+>", "", item)).strip()
        assert ":" in plain and len(plain.split(":", 1)[1].strip()) > 20

    # Most-cited new benchmarks section: an ordered list of linked new releases
    # with citation counts and links back to the day's brief.
    headings = re.findall(r"<h2[^>]*>(.*?)</h2>", rendered)
    assert len(headings) == 2
    ol_match = re.search(r"<ol[^>]*>(.*?)</ol>", rendered, re.S)
    assert ol_match is not None
    bench_items = re.findall(r"<li[^>]*>(.*?)</li>", ol_match.group(1), re.S)
    assert 1 <= len(bench_items) <= 5
    for item in bench_items:
        urls = re.findall(r'href="(https?://[^"]+)"', item)
        assert len(urls) >= 2
        assert any("/blog/2026-12-" in url for url in urls)
        assert re.search(r"\d+", html.unescape(re.sub(r"<[^>]+>", "", item)))

    # Archive link present; Kit's template supplies unsubscribe and postal address once.
    assert 'href="https://benchmark-radar.org/blog/"' in rendered
    assert "unsubscribe_url" not in rendered
    assert "{{ address }}" not in rendered


def test_most_cited_new_benchmarks_filters_prior_updates_and_tool_releases():
    def ev(
        url: str, title: str, *, source: str = "arXiv", kind: str = "released", score: float = 50
    ):
        return {
            "source": source,
            "source_id": url,
            "title": title,
            "url": url,
            "published_at": "2026-12-08T00:00:00Z",
            "event_kind": kind,
            "categories": [],
            "metrics": {},
            "total_score": score,
        }

    old_url = "https://arxiv.org/abs/2612.00001"
    old_doi = "https://doi.org/10.48550/arxiv.2612.00001"
    top_url = "https://arxiv.org/abs/2612.10001"
    second_url = "https://arxiv.org/abs/2612.10002"
    gh_release_url = "https://github.com/org/tool/releases/tag/v1.0"
    updated_url = "https://zenodo.org/records/999"

    prior_day = _snapshot("2026-12-07")
    prior_day["evidence_items"] = [ev(old_url, "OldBench")]

    day1 = _snapshot("2026-12-08")
    day1["evidence_items"] = [
        ev(old_doi, "OldBench"),
        ev(top_url, "TopBench", score=60),
        ev(second_url, "SecondBench", score=90),
        ev(gh_release_url, "Release v1.0", source="GitHub Release"),
        ev(updated_url, "UpdatedBench", source="Zenodo", kind="updated"),
    ]
    day1["briefing"]["citations"] = [
        {"id": "E001", "title": "OldBench", "url": old_doi, "source": "DataCite"},
        {"id": "E002", "title": "TopBench", "url": top_url, "source": "arXiv"},
        {"id": "E003", "title": "SecondBench", "url": second_url, "source": "arXiv"},
        {"id": "E004", "title": "Release v1.0", "url": gh_release_url, "source": "GitHub Release"},
        {"id": "E005", "title": "UpdatedBench", "url": updated_url, "source": "Zenodo"},
    ]
    day1["questions"] = {
        "groups": [
            {
                "title": "What arrived",
                "answers": [
                    {
                        # Duplicate URL in the same answer counts once.
                        "cited_evidence": [
                            {"url": top_url, "title": "TopBench", "source": "arXiv"},
                            {"url": top_url, "title": "TopBench", "source": "arXiv"},
                            {"url": old_doi, "title": "OldBench", "source": "DataCite"},
                        ]
                    },
                    {
                        "cited_evidence": [
                            {"url": top_url, "title": "TopBench", "source": "arXiv"},
                        ]
                    },
                ],
            }
        ]
    }

    day2 = _snapshot("2026-12-10")
    day2["evidence_items"] = [
        ev(top_url, "TopBench", kind="updated", score=65),
        ev(updated_url, "UpdatedBench", source="Zenodo", kind="updated"),
    ]
    day2["briefing"]["citations"] = [
        {"id": "E001", "title": "TopBench", "url": top_url, "source": "arXiv"},
        {"id": "E002", "title": "UpdatedBench", "url": updated_url, "source": "Zenodo"},
    ]

    ranked, total = most_cited_new_benchmarks(
        [prior_day, day1, day2], start_day="2026-12-08", end_day="2026-12-14", limit=5
    )
    assert total == 2
    assert [entry.title for entry in ranked] == ["TopBench", "SecondBench"]
    # Includes the Day 3 citation to TopBench even though that sighting was marked updated.
    assert ranked[0].citations == 4
    assert ranked[1].citations == 1


def test_weekly_roundup_omits_missing_days_and_fails_when_end_day_is_absent():
    days = [_snapshot("2026-12-08"), _snapshot("2026-12-10"), _snapshot("2026-12-14")]
    brief = render_weekly_email(days, "2026-12-14")
    assert brief.cadence == "weekly"
    assert "/blog/2026-12-08/" in brief.html
    assert "/blog/2026-12-10/" in brief.html
    assert "/blog/2026-12-14/" in brief.html
    assert "/blog/2026-12-09/" not in brief.html

    with pytest.raises(EmailError, match="no committed snapshot"):
        render_weekly_email(days, "2026-12-13")


def test_weekly_preflight_targets_only_weekly_segment_and_never_posts(tmp_path, monkeypatch):
    snapshots = _write_snapshot(tmp_path)
    day = json.loads(next(snapshots.glob("*.json")).read_text(encoding="utf-8"))["date"]
    monkeypatch.setenv("KIT_API_KEY", "key")
    monkeypatch.setenv("KIT_DAILY_SEGMENT_ID", "11")
    monkeypatch.setenv("KIT_WEEKLY_SEGMENT_ID", "22")
    calls = _fake_kit(
        monkeypatch,
        [
            {
                "segments": [{"id": 11, "name": "Daily"}, {"id": 22, "name": "Weekly"}],
                "pagination": {"has_next_page": False},
            }
        ],
    )
    out = tmp_path / "weekly.html"
    args = [
        "--date",
        day,
        "--cadence",
        "weekly",
        "--snapshots",
        str(snapshots),
        "--out",
        str(out),
        "--mode",
        "send",
        "--preflight",
    ]
    assert email_brief.main(args) == 0
    assert [method for method, _, _ in calls] == ["GET"]

    brief = render_weekly_email([_snapshot(day)], day)
    body = broadcast_body(brief, segment_ids_for(day, 11, 22, cadence="weekly"), send_at=None)
    assert body["subscriber_filter"] == [{"any": [{"type": "segment", "ids": [22]}]}]
    assert "Weekly roundup" in body["description"]


def test_weekly_chinese_roundup_links_zh_pages_and_refuses_missing_zh():
    days = [_snapshot("2026-12-13"), _snapshot("2026-12-14")]
    brief = render_weekly_email(days, "2026-12-14", lang="zh")
    assert "/blog/zh/2026-12-13/" in brief.html
    assert "/blog/zh/2026-12-14/" in brief.html
    assert "第一条发现。" in brief.html
    assert "First &lt;finding&gt;" not in brief.html

    missing_zh = _snapshot("2026-12-14")
    del missing_zh["briefing"]["bullets_zh"]
    with pytest.raises(EmailError, match="bullets_zh"):
        render_weekly_email([_snapshot("2026-12-13"), missing_zh], "2026-12-14", lang="zh")
