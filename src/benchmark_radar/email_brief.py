"""Send daily briefs and weekly roundups to email subscribers through Kit (#977, #979).

The subscriber list lives in Kit (form 10097391, custom field ``frequency``),
so this module only has two jobs: render the daily brief or weekly roundup as a
plain email from the same committed snapshots the blog pages are built from,
and hand it to Kit's broadcast API for the right segment. It never decides
*whether* a send already happened; the workflow's git tag does that, before
this runs, because a lost API response must lead to a skipped send rather than
a second mailing.

``--cadence daily`` (default) renders one day's brief and targets only the
``Daily`` segment. ``--cadence weekly`` renders a seven-day roundup (one line
per day linking ``/blog/<date>/``, plus the week's most-cited new benchmarks
drawn from those same snapshots) and targets only the ``Weekly`` segment.

``--lang zh`` renders the stored Chinese bullets instead and links the
/blog/zh/ pages (#1538). The default stays English, so send-email.yml, which
passes no ``--lang``, sends what it always sent.
"""

from __future__ import annotations

import argparse
import http.client
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from .blog_content import _safe_url, build_post
from .blog_lead import _plain
from .blog_shell import BLOG_PATH, BLOG_ZH_PATH, BlogPost
from .daily_top import _EXCLUDED_SOURCES, _blurb, _blurb_zh, _identities
from .feed import SITE_URL
from .paper_institutions import arxiv_id
from .rubric import hide_copies_of_present_originals
from .site_shell import esc
from .snapshots import load_snapshots

KIT_API = "https://api.kit.com"
DAILY_SEGMENT_NAME = "Daily"
WEEKLY_SEGMENT_NAME = "Weekly"
# Kit sends a broadcast at send_at. A few minutes ahead keeps the time valid
# when it arrives and leaves a window to cancel it in Kit by hand.
SEND_DELAY = timedelta(minutes=10)
_TIMEOUT_SECONDS = 30
_MIN_BULLETS = 1
_WEEK_DAYS = 7
_WEEKLY_TOP_BENCHMARKS = 5
_WEEKDAYS_EN = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_MONTHS_EN = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_INLINE_CITE_SUFFIX = re.compile(r"\s*\[E\d+(?:,\s*E\d+)*\]\s*$")


class EmailError(RuntimeError):
    """A condition under which nothing may be sent."""


@dataclass(frozen=True)
class EmailBrief:
    day: str
    subject: str
    preview_text: str
    html: str
    lang: str = "en"
    cadence: str = "daily"


@dataclass(frozen=True)
class CitedBenchmark:
    title: str
    url: str
    source: str
    citations: int
    briefing_citations: int
    radar_score: float
    first_day: str


# The email's fixed lines, per language.
_COPY = {
    "en": {
        "read": "Read the full brief, with the questions, sources and evidence",
        "read_archive": "Browse all daily briefs and sources on benchmark-radar.org",
        "weekly_days": "The past week's briefs",
        "weekly_benchmarks": "Most-cited new benchmarks",
        "weekly_no_benchmarks": (
            "No newly released benchmarks were cited across this week's briefs and Q&A."
        ),
        "why": "You get this because you subscribed at benchmark-radar.org.",
        "font": "-apple-system,Segoe UI,sans-serif",
    },
    "zh": {
        "read": "阅读完整简报，包括问答、来源和证据",
        "read_archive": "在 benchmark-radar.org 查看全部每日简报与来源",
        "weekly_days": "过去一周的每日简报",
        "weekly_benchmarks": "本周最多引用的新 benchmark",
        "weekly_no_benchmarks": "本周的每日简报与问答未引用新的 benchmark 发布。",
        "why": "你收到这封邮件，是因为你在 benchmark-radar.org 订阅了简报。",
        "font": "-apple-system,PingFang SC,Microsoft YaHei,sans-serif",
    },
}


def render_email(
    snapshot: dict[str, Any], *, days: list[dict[str, Any]] | None = None, lang: str = "en"
) -> EmailBrief:
    """The day's briefing bullets in one language, with a link to the full page.

    The blog page carries the questions, sources, provenance and the site's
    stylesheet; none of it survives an email client, so the email keeps the
    bullets and sends the reader to the page. ``lang="zh"`` sends the stored
    Chinese bullets and links /blog/zh/; a day without them raises rather than
    mailing English to readers who asked for Chinese.
    """
    if lang not in _COPY:
        raise EmailError(f"unsupported email language {lang!r}")
    zh = lang == "zh"
    # Match the blog's fallback lead selection on days without share cards.
    post = build_post(snapshot, days=days)
    briefing = snapshot.get("briefing") or {}
    field = "bullets_zh" if zh else "bullets"
    bullets = [str(bullet).strip() for bullet in briefing.get(field) or []]
    bullets = [bullet for bullet in bullets if bullet]
    if len(bullets) < _MIN_BULLETS:
        raise EmailError(f"{post.slug} has no stored briefing {field} to send")
    copy = _COPY[lang]
    items = "".join(f'<li style="margin:0 0 12px">{esc(bullet)}</li>' for bullet in bullets)
    link = esc(post.zh_canonical if zh else post.canonical)
    title = (post.title_zh or post.title) if zh else post.title
    lang_attr = ' lang="zh-Hans"' if zh else ""
    html = (
        f'<div{lang_attr} style="font-family:{copy["font"]};font-size:16px;'
        'line-height:1.5;color:#15242a;max-width:640px">'
        f'<h1 style="font-size:20px;margin:0 0 16px">{esc(title)}</h1>'
        f'<ol style="padding-left:20px;margin:0 0 20px">{items}</ol>'
        f'<p style="margin:0 0 24px"><a href="{link}">{esc(copy["read"])}</a></p>'
        # Kit's account template appends the unsubscribe link and the postal
        # address under this; repeating them here printed both twice.
        f'<p style="font-size:13px;color:#5f7078;margin:0">{esc(copy["why"])}</p>'
        "</div>"
    )
    return EmailBrief(
        day=post.slug,
        # The page title, so the email and the post read as one brief (#1107).
        subject=title,
        preview_text=(post.description_zh or post.description) if zh else post.description,
        html=html,
        lang=lang,
        cadence="daily",
    )


def _format_day_short(day: date, *, zh: bool) -> str:
    if zh:
        return day.isoformat()
    return f"{_MONTHS_EN[day.month - 1]} {day.day}"


def _format_day_label(day: date, *, zh: bool) -> str:
    if zh:
        return day.isoformat()
    return f"{_WEEKDAYS_EN[day.weekday()]}, {_MONTHS_EN[day.month - 1]} {day.day}"


def _format_week_span(start: date, end: date, *, zh: bool) -> str:
    if zh:
        return f"{start.isoformat()} 至 {end.isoformat()}"
    if start.year == end.year and start.month == end.month:
        return f"{_MONTHS_EN[start.month - 1]} {start.day}–{end.day}, {end.year}"
    if start.year == end.year:
        return (
            f"{_MONTHS_EN[start.month - 1]} {start.day} – "
            f"{_MONTHS_EN[end.month - 1]} {end.day}, {end.year}"
        )
    return (
        f"{_MONTHS_EN[start.month - 1]} {start.day}, {start.year} – "
        f"{_MONTHS_EN[end.month - 1]} {end.day}, {end.year}"
    )


def _lead_finding(snapshot: dict[str, Any], post: BlogPost, *, lang: str) -> str:
    """One-sentence lead finding for a day in the weekly roundup."""
    zh = lang == "zh"
    briefing = snapshot.get("briefing") or {}
    field = "bullets_zh" if zh else "bullets"
    bullets = [str(bullet).strip() for bullet in briefing.get(field) or [] if str(bullet).strip()]
    if zh:
        if not bullets:
            raise EmailError(f"{post.slug} has no stored briefing {field} to send")
        sentence = _blurb_zh(bullets[0])
    elif bullets:
        sentence = _blurb(bullets[0])
    else:
        sentence = post.description
    return _INLINE_CITE_SUFFIX.sub("", sentence).strip()


def _item_identities(item: dict[str, Any]) -> set[str]:
    keys = _identities(item)
    paper = arxiv_id(str(item.get("url") or ""))
    if paper:
        keys.add(f"arxiv:{paper}")
    return keys


def _citation_key(url: str) -> str:
    paper = arxiv_id(url)
    return f"arxiv:{paper}" if paper else f"url:{url}"


def most_cited_new_benchmarks(
    days: list[dict[str, Any]],
    *,
    start_day: str,
    end_day: str,
    limit: int = _WEEKLY_TOP_BENCHMARKS,
) -> tuple[list[CitedBenchmark], int]:
    """Rank new benchmarks first seen in ``[start_day, end_day]`` by brief & Q&A citations.

    Uses only the committed snapshots the blog already builds from:
    ``briefing.citations`` and ``questions.groups[].answers[].cited_evidence``.
    Returns ``(top_items, total_eligible_count)`` so callers can report how
    many cited new benchmarks lie past ``limit``.
    """
    cleaned_days, _ = hide_copies_of_present_originals(days)
    earlier: set[str] = set()
    window: list[dict[str, Any]] = []
    for snapshot in sorted(cleaned_days, key=lambda entry: str(entry.get("date") or "")):
        snap_day = str(snapshot.get("date") or "")
        if snap_day < start_day:
            for item in snapshot.get("evidence_items") or []:
                earlier |= _item_identities(item)
        elif snap_day <= end_day:
            window.append(snapshot)

    # Determine eligibility from each benchmark's first appearance in the week:
    # an item first seen as an update is excluded, while a benchmark released
    # earlier in the week keeps counting later citations even after an update.
    first_event_kind: dict[str, str] = {}
    for snapshot in window:
        for item in snapshot.get("evidence_items") or []:
            item_url = _safe_url(item.get("url"))
            if item_url:
                first_event_kind.setdefault(
                    _citation_key(item_url),
                    str(item.get("event_kind") or ""),
                )

    records: dict[str, dict[str, Any]] = {}

    def record_citation(
        entry: Any,
        *,
        snap_day: str,
        ev_by_key: dict[str, dict[str, Any]],
        is_briefing: bool,
        seen_in_scope: set[str],
    ) -> None:
        if not isinstance(entry, dict):
            return
        url = _safe_url(entry.get("url"))
        if url is None:
            return
        key = _citation_key(url)
        if key in seen_in_scope:
            return
        seen_in_scope.add(key)
        matched = ev_by_key.get(key)
        probe = matched or {
            "url": url,
            "title": entry.get("title") or "",
            "source": entry.get("source") or "",
        }
        if _item_identities(probe) & earlier:
            return
        source = str((matched or {}).get("source") or entry.get("source") or "").strip()
        if source in _EXCLUDED_SOURCES:
            return
        if first_event_kind.get(key) == "updated":
            return
        if matched is not None:
            if not matched.get("recommended", True) or matched.get("suppression_reasons"):
                return
        title = _plain(str((matched or {}).get("title") or entry.get("title") or url)) or url
        score = float((matched or {}).get("total_score") or 0.0)
        slot = records.get(key)
        if slot is None:
            records[key] = {
                "title": title,
                "url": url,
                "source": source or "Snapshot",
                "citations": 1,
                "briefing_citations": 1 if is_briefing else 0,
                "radar_score": score,
                "first_day": snap_day,
            }
        else:
            slot["citations"] += 1
            if is_briefing:
                slot["briefing_citations"] += 1
            if score > slot["radar_score"]:
                slot["radar_score"] = score

    for snapshot in window:
        snap_day = str(snapshot["date"])
        ev_by_key: dict[str, dict[str, Any]] = {}
        for item in snapshot.get("evidence_items") or []:
            item_url = _safe_url(item.get("url"))
            if item_url:
                ev_by_key.setdefault(_citation_key(item_url), item)
        briefing = snapshot.get("briefing") or {}
        seen_brief: set[str] = set()
        for entry in briefing.get("citations") or []:
            record_citation(
                entry,
                snap_day=snap_day,
                ev_by_key=ev_by_key,
                is_briefing=True,
                seen_in_scope=seen_brief,
            )
        for group in (snapshot.get("questions") or {}).get("groups") or []:
            for answer in group.get("answers") or []:
                if not isinstance(answer, dict):
                    continue
                seen_answer: set[str] = set()
                for entry in answer.get("cited_evidence") or []:
                    record_citation(
                        entry,
                        snap_day=snap_day,
                        ev_by_key=ev_by_key,
                        is_briefing=False,
                        seen_in_scope=seen_answer,
                    )

    ranked = [
        CitedBenchmark(
            title=slot["title"],
            url=slot["url"],
            source=slot["source"],
            citations=slot["citations"],
            briefing_citations=slot["briefing_citations"],
            radar_score=slot["radar_score"],
            first_day=slot["first_day"],
        )
        for slot in records.values()
    ]
    ranked.sort(
        key=lambda entry: (
            -entry.citations,
            -entry.briefing_citations,
            -entry.radar_score,
            entry.first_day,
            entry.title.casefold(),
            entry.url,
        )
    )
    return ranked[:limit], len(ranked)


def render_weekly_email(
    days: list[dict[str, Any]],
    end_day: str,
    *,
    lang: str = "en",
) -> EmailBrief:
    """Render a 7-day weekly roundup ending on ``end_day`` (inclusive).

    Covers the committed snapshots in ``[end_day - 6 days, end_day]``:
    one line per day with its lead finding and ``/blog/<date>/`` link,
    followed by the week's most-cited new benchmarks from those same snapshots.
    """
    if lang not in _COPY:
        raise EmailError(f"unsupported email language {lang!r}")
    zh = lang == "zh"
    end_date = date.fromisoformat(end_day)
    start_date = end_date - timedelta(days=_WEEK_DAYS - 1)
    start_day = start_date.isoformat()

    window = sorted(
        (s for s in days if start_day <= str(s.get("date") or "") <= end_day),
        key=lambda s: str(s["date"]),
    )
    if not any(str(s["date"]) == end_day for s in window):
        raise EmailError(f"no committed snapshot for {end_day}")

    span = _format_week_span(start_date, end_date, zh=zh)
    subject = f"AI benchmark 每周汇总 {span}" if zh else f"AI benchmark weekly roundup, {span}"

    present_dates = {str(s["date"]) for s in window}
    missing_dates = [
        start_date + timedelta(days=offset)
        for offset in range(_WEEK_DAYS)
        if (start_date + timedelta(days=offset)).isoformat() not in present_dates
    ]

    day_items: list[str] = []
    for snapshot in window:
        post = build_post(snapshot, days=days)
        finding = _lead_finding(snapshot, post, lang=lang)
        snap_date = date.fromisoformat(post.slug)
        day_label = _format_day_label(snap_date, zh=zh)
        link = post.zh_canonical if zh else post.canonical
        day_items.append(
            '<li style="margin:0 0 12px">'
            f'<a href="{esc(link)}"><strong>{esc(day_label)}</strong></a>: '
            f"{esc(finding)}</li>"
        )

    top_benchmarks, total_cited_new = most_cited_new_benchmarks(
        days, start_day=start_day, end_day=end_day
    )
    copy = _COPY[lang]
    blog_base = f"{SITE_URL}{BLOG_ZH_PATH if zh else BLOG_PATH}"

    if top_benchmarks:
        if zh:
            rank_note = (
                f"按本周每日简报与问答中的引用次数排序，展示全部 {total_cited_new} 个"
                "新发布 benchmark 中的"
                f"前 {len(top_benchmarks)} 个。"
                if total_cited_new > len(top_benchmarks)
                else f"按本周每日简报与问答中的引用次数排序（共 {total_cited_new} 个新发布）。"
            )
        else:
            rank_note = (
                f"Top {len(top_benchmarks)} of {total_cited_new} newly seen benchmarks, "
                "ranked by citations across this week's daily briefs and Q&A."
                if total_cited_new > len(top_benchmarks)
                else f"All {total_cited_new} newly seen benchmark"
                f"{'' if total_cited_new == 1 else 's'} cited across this week's "
                "daily briefs and Q&A."
            )
        bench_rows: list[str] = []
        for bench in top_benchmarks:
            first_dt = date.fromisoformat(bench.first_day)
            brief_url = f"{blog_base}{bench.first_day}/"
            if zh:
                meta = (
                    f"{esc(bench.source)} · 引用 {bench.citations} 次 "
                    f'(<a href="{esc(brief_url)}">{esc(bench.first_day)} 简报</a>)'
                )
            else:
                cite_word = "time" if bench.citations == 1 else "times"
                meta = (
                    f"{esc(bench.source)} · cited {bench.citations} {cite_word} "
                    f'(<a href="{esc(brief_url)}">{esc(_format_day_short(first_dt, zh=False))}'
                    " brief</a>)"
                )
            bench_rows.append(
                '<li style="margin:0 0 10px">'
                f'<a href="{esc(bench.url)}"><strong>{esc(bench.title)}</strong></a>'
                f'<br><span style="font-size:14px;color:#5f7078">{meta}</span>'
                "</li>"
            )
        benchmarks_html = (
            f'<p style="font-size:14px;color:#5f7078;margin:0 0 12px">{esc(rank_note)}</p>'
            f'<ol style="padding-left:20px;margin:0 0 24px">{"".join(bench_rows)}</ol>'
        )
    else:
        benchmarks_html = (
            '<p style="font-size:14px;color:#5f7078;margin:0 0 24px">'
            f"{esc(copy['weekly_no_benchmarks'])}</p>"
        )

    if zh:
        intro = f"汇总 {span} 共 {len(window)} 期每日简报与本周最多引用的新 benchmark。"
        if missing_dates:
            missing_text = "、".join(_format_day_short(d, zh=True) for d in missing_dates)
            intro += f"（{missing_text} 无快照记录。）"
    else:
        brief_word = "brief" if len(window) == 1 else "briefs"
        intro = (
            f"{len(window)} daily {brief_word} from {span}, "
            "plus the week's most-cited new benchmarks."
        )
        if missing_dates:
            missing_text = ", ".join(_format_day_short(d, zh=False) for d in missing_dates)
            intro += f" No snapshot was recorded on {missing_text}."

    lang_attr = ' lang="zh-Hans"' if zh else ""
    html = (
        f'<div{lang_attr} style="font-family:{copy["font"]};font-size:16px;'
        'line-height:1.5;color:#15242a;max-width:640px">'
        f'<h1 style="font-size:20px;margin:0 0 10px">{esc(subject)}</h1>'
        f'<p style="margin:0 0 20px;color:#5f7078">{esc(intro)}</p>'
        f'<h2 style="font-size:17px;margin:0 0 12px">{esc(copy["weekly_days"])}</h2>'
        f'<ul style="padding-left:20px;margin:0 0 24px">{"".join(day_items)}</ul>'
        f'<h2 style="font-size:17px;margin:0 0 8px">{esc(copy["weekly_benchmarks"])}</h2>'
        f"{benchmarks_html}"
        f'<p style="margin:0 0 24px"><a href="{esc(blog_base)}">{esc(copy["read_archive"])}</a></p>'
        # Kit's account template appends the unsubscribe link and the postal
        # address under this; repeating them here printed both twice.
        f'<p style="font-size:13px;color:#5f7078;margin:0">{esc(copy["why"])}</p>'
        "</div>"
    )
    return EmailBrief(
        day=end_day,
        subject=subject,
        preview_text=intro,
        html=html,
        lang=lang,
        cadence="weekly",
    )


def segment_ids_for(
    day: str, daily_id: int, weekly_id: int, *, cadence: str = "daily"
) -> list[int]:
    """Daily briefs go only to Daily; weekly roundups go only to Weekly (#979)."""
    if daily_id == weekly_id:
        raise EmailError("the Daily and Weekly segment ids must differ")
    date.fromisoformat(day)
    if cadence == "daily":
        return [daily_id]
    if cadence == "weekly":
        return [weekly_id]
    raise EmailError(f"unsupported email cadence {cadence!r}")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    # A redirect would replay the API key header to another host.
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        raise EmailError("Kit answered with a redirect; refusing to follow it")


_OPENER = urllib.request.build_opener(_NoRedirect)


def _kit(method: str, path: str, api_key: str, body: dict[str, Any] | None = None) -> Any:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    request = urllib.request.Request(
        KIT_API + path,
        data=data,
        method=method,
        headers={
            "X-Kit-Api-Key": api_key,
            "Accept": "application/json",
            "Content-Type": "application/json",
        },
    )
    try:
        with _OPENER.open(request, timeout=_TIMEOUT_SECONDS) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        # The body is Kit's error message; the request headers, which hold the
        # key, are never printed.
        detail = error.read().decode("utf-8", "replace")[:500]
        raise EmailError(f"Kit {method} {path} failed with HTTP {error.code}: {detail}") from None
    except (urllib.error.URLError, OSError, http.client.HTTPException) as error:
        raise EmailError(f"Kit {method} {path} did not answer: {error}") from None
    except ValueError as error:
        raise EmailError(f"Kit {method} {path} answered with invalid JSON: {error}") from None


def check_segments(api_key: str, daily_id: int, weekly_id: int) -> None:
    """Stop unless both ids exist in this account under the expected names."""
    names: dict[int, str] = {}
    after = ""
    while True:
        page = _kit("GET", f"/v4/segments?per_page=1000{after}", api_key)
        for segment in page.get("segments") or []:
            names[int(segment["id"])] = str(segment.get("name") or "")
        pagination = page.get("pagination") or {}
        if not pagination.get("has_next_page"):
            break
        after = "&after=" + urllib.parse.quote(str(pagination["end_cursor"]), safe="")
    for segment_id, expected in ((daily_id, DAILY_SEGMENT_NAME), (weekly_id, WEEKLY_SEGMENT_NAME)):
        if names.get(segment_id) != expected:
            raise EmailError(
                f"segment {segment_id} should be named {expected!r} in Kit, "
                f"found {names.get(segment_id)!r}"
            )


def broadcast_body(
    brief: EmailBrief, segment_ids: list[int], *, send_at: datetime | None
) -> dict[str, Any]:
    label = "Weekly roundup" if brief.cadence == "weekly" else "Daily brief"
    return {
        "subject": brief.subject,
        "preview_text": brief.preview_text,
        "description": (
            f"{label} {brief.day}{' (zh)' if brief.lang == 'zh' else ''} "
            "(sent by .github/workflows/send-email.yml)"
        ),
        "content": brief.html,
        "public": False,
        # Required by the API; only shown when public, which this never is.
        "published_at": (send_at or datetime.now(UTC)).isoformat(),
        "send_at": send_at.isoformat() if send_at else None,
        "subscriber_filter": [{"any": [{"type": "segment", "ids": segment_ids}]}],
    }


def create_broadcast(api_key: str, body: dict[str, Any]) -> dict[str, Any]:
    response = _kit("POST", "/v4/broadcasts", api_key, body)
    broadcast = (response or {}).get("broadcast") or {}
    if not broadcast.get("id"):
        raise EmailError(f"Kit accepted the request but returned no broadcast id: {response}")
    if body["send_at"] and not broadcast.get("send_at"):
        raise EmailError(f"Kit saved broadcast {broadcast['id']} without a send time")
    return broadcast


def _snapshot_for(snapshot_dir: Path, day: str, *, days: list[dict[str, Any]]) -> dict[str, Any]:
    for snapshot in days:
        if str(snapshot["date"]) == day:
            return snapshot
    raise EmailError(f"no committed snapshot for {day} in {snapshot_dir}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--date", required=True, type=date.fromisoformat)
    parser.add_argument("--snapshots", type=Path, default=Path("data/snapshots"))
    parser.add_argument("--cadence", choices=("daily", "weekly"), default="daily")
    parser.add_argument("--mode", choices=("preview", "draft", "send"), default="preview")
    parser.add_argument("--out", type=Path, default=Path("email.html"))
    parser.add_argument("--lang", choices=("en", "zh"), default="en")
    # Every check a send makes, without the POST. The workflow runs this before
    # it records the send, so a fault found here never blocks it.
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args(argv)
    day = args.date.isoformat()
    try:
        days = load_snapshots(args.snapshots)
        if args.cadence == "weekly":
            brief = render_weekly_email(days, day, lang=args.lang)
        else:
            brief = render_email(
                _snapshot_for(args.snapshots, day, days=days), days=days, lang=args.lang
            )
        args.out.write_text(brief.html, encoding="utf-8")
        print(f"rendered {brief.subject!r} to {args.out}")
        if args.mode == "preview":
            return 0
        api_key = os.environ.get("KIT_API_KEY", "")
        daily, weekly = (
            os.environ.get("KIT_DAILY_SEGMENT_ID"),
            os.environ.get("KIT_WEEKLY_SEGMENT_ID"),
        )
        if not api_key or not daily or not weekly:
            raise EmailError(
                "KIT_API_KEY, KIT_DAILY_SEGMENT_ID and KIT_WEEKLY_SEGMENT_ID must all be set"
            )
        daily_id, weekly_id = int(daily), int(weekly)
        check_segments(api_key, daily_id, weekly_id)
        segments = segment_ids_for(day, daily_id, weekly_id, cadence=args.cadence)
        if args.preflight:
            print(f"preflight passed: {args.cadence} {args.mode} to segments {segments}")
            return 0
        send_at = datetime.now(UTC) + SEND_DELAY if args.mode == "send" else None
        broadcast = create_broadcast(api_key, broadcast_body(brief, segments, send_at=send_at))
        state = f"scheduled for {broadcast['send_at']}" if send_at else "saved as a draft"
        print(f"Kit broadcast {broadcast['id']} {state} to segments {segments}")
        return 0
    except EmailError as error:
        print(f"::error title=Email not sent::{error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
