"""Name a daily post after the benchmark it leads with (#593, #1107).

A search result titled "Daily AI benchmark brief: 2026-11-03" names nothing a
reader searches for. These helpers pick the same benchmarks as the day's share
cards and turn them into a short, faithful title and meta description.

Search results cut titles near 60 characters, so a title leads with the date
and topic, "AI benchmark brief, Oct 27 2026: V3AST-Bench +6", and stays within
60 characters before the site suffix (#1107). It names the day's first pick
with a proper name, never a bare repository slug, LaTeX or a clipped phrase.
"""

from __future__ import annotations

import re
from typing import Any

# "AgentPhishing: A Benchmark of LLM Email Agents" leads with its name, as the
# Today card does (splitBenchmarkTitle in app.js). A prefix under four
# characters is not a name a reader knows, so the whole title stays.
_NAMED_TITLE = re.compile(r"^(.{2,40}?):\s+(.{8,})$")
_LEAD_NAME_LIMIT = 60
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


# The Today card's SLUG_TITLE: "owner/name", optionally followed by a version.
_REPO_TITLE = re.compile(r"^[^\s/]+/([^\s/]+)(\s+\S+)?$")
_NATURAL_BREAK = re.compile(r"(?<=\?)\s|:\s|\s[-–—]\s")


def _lead_name(title: str) -> str:
    """The shortest faithful name: a benchmark's own name, else its first clause."""
    text = " ".join(str(title or "").split())
    repo = _REPO_TITLE.match(text)
    if repo:
        return repo.group(1) + (repo.group(2) or "")
    match = _NAMED_TITLE.match(text)
    if match and len(match.group(1).strip()) >= 4:
        return match.group(1).strip()
    if len(text) <= _LEAD_NAME_LIMIT:
        return text
    # "Is Your Long-Horizon Benchmark Really Deep? Measuring ..." ends its
    # question first; cutting mid-phrase reads as broken in a search result.
    clause = _NATURAL_BREAK.search(text)
    if clause and 8 <= clause.start() <= _LEAD_NAME_LIMIT:
        return text[: clause.start()].rstrip(" :")
    return text[:_LEAD_NAME_LIMIT].rsplit(" ", 1)[0].rstrip(" ,;:-") + "…"


def _lead_picks(
    snapshot: dict[str, Any], days: list[dict[str, Any]] | None
) -> list[tuple[str, str, str]]:
    """The day's picks: its share cards, else the rule the share step would apply.

    Share blocks exist only from 2026-10-25. Older days get the same choice the
    share step makes (``daily_top.build_share_block``): the daily briefing's
    benchmarks, else the radar-score top new releases, one per owner.
    Each pick is (title, URL, one-line summary); a pick without a title is
    dropped, and the summary may be empty.
    """
    cards = (snapshot.get("share") or {}).get("cards") or []
    if cards:
        return _titled((card, card.get("blurb")) for card in cards)
    # Imported here: daily_top imports snapshots, which imports this module.
    from .daily_top import DEFAULT_LIMIT, briefing_items, select_top_items

    picked = _titled(briefing_items(snapshot))
    if not picked and days is not None:
        top = select_top_items(days, str(snapshot.get("date") or ""), limit=DEFAULT_LIMIT)
        picked = _titled((item, item.get("summary")) for item in top)
    return picked


def _titled(entries: Any) -> list[tuple[str, str, str]]:
    picks = (
        (
            str(item.get("title") or "").strip(),
            str(item.get("url") or ""),
            " ".join(str(blurb or "").split()),
        )
        for item, blurb in entries
    )
    return [pick for pick in picks if pick[0]]


# Commands and markup a title may carry: `V$^3$AST-Bench` reads as V3AST-Bench.
# `_` is kept: it joins words in names such as `logic_conflict`, and stripping
# it would hide that a name is a repository slug.
_TEX_COMMAND = re.compile(r"\\[A-Za-z]+\*?")
_MARKUP = re.compile(r"</?[A-Za-z][^>]*>|[$^{}\\*`]")
# A bare repository slug: lower-case words joined by `-`, `_` or `.`, such as
# `kusaal-wikipedia-benchmark` or `qwen3.8-27b-benchmark-results`.
_SLUG = re.compile(r"[a-z0-9]+(?:[-_.][a-z0-9]+)+")
# A repository title, `owner/name`, as the Today card shows a GitHub release.
_REPOSITORY = re.compile(r"[\w.-]+/[\w.-]+")
TITLE_LIMIT = 60
DESCRIPTION_LIMIT = 160


def _plain(text: str) -> str:
    """Text without LaTeX commands, math delimiters or markup."""
    return " ".join(_MARKUP.sub("", _TEX_COMMAND.sub("", text)).split())


def _display_name(title: str) -> str | None:
    """The lead name a title can show, or None if it has only a clipped phrase."""
    name = _plain(_lead_name(_plain(title)))
    return None if not name or name.endswith("…") else name


def _is_slug(title: str, name: str) -> bool:
    """Whether a pick's name is a bare repository slug rather than a proper name.

    A slug joins lower-case words with `-`, `_` or `.`. A repository title,
    `owner/name`, also counts when its name is all lower case, so a one-word
    repository such as `devashish-1305/repo2bench` is a slug too; a name with
    capitals, `chartact-benchmark/ChartAct`, is a proper name.
    """
    if _SLUG.fullmatch(name):
        return True
    return bool(_REPOSITORY.fullmatch(title.strip())) and name == name.lower()


def _when(day: str) -> str:
    try:
        year, month, date_of_month = (int(part) for part in day.split("-"))
        return f"{_MONTHS[month - 1]} {date_of_month} {year}"
    except (ValueError, IndexError):
        return day


def dated_title(day: str) -> tuple[str, str]:
    """The title of a day with no nameable pick: the date and topic alone."""
    return f"AI benchmark brief, {_when(day)}", f"AI benchmark 简报 {day}"


def _lead_titles(
    snapshot: dict[str, Any],
    day: str,
    days: list[dict[str, Any]] | None = None,
    *,
    picks: list[tuple[str, str, str]] | None = None,
) -> tuple[str, str] | None:
    """Title a day after its lead benchmark, the same picks as its share cards.

    "AI benchmark brief, Nov 3 2026: MemHarmBench +4" puts the date and topic
    where a clipped search result still shows them, and names a benchmark a
    reader can search for (#593, #1107). The share block is the daily
    briefing's benchmarks, or the radar-score top three on a day without a
    briefing.

    The lead is the first pick whose name fits whole within 60 characters,
    with the count of other picks if that fits too and without it otherwise;
    a bare repository slug leads only when no pick has a proper name. When no
    name fits, the title is the date and topic alone. A day with no pick
    returns None and keeps its dated title. Picks include tool updates and
    audits as well as releases, so the title says "brief", never "new
    benchmarks".
    """
    if picks is None:
        picks = _lead_picks(snapshot, days)
    if not picks:
        return None
    english, chinese = dated_title(day)
    more = len(picks) - 1
    named = [(name, _is_slug(pick[0], name)) for pick in picks if (name := _display_name(pick[0]))]
    names = [name for name, _ in named]
    proper = [name for name, slug in named if not slug]
    # Picks in order; for each, the count first, then the name alone if only
    # that fits. An earlier pick leads even without its count (#1107).
    counts = dict.fromkeys((f" +{more}" if more else "", ""))
    for name in proper or names:
        for plus in counts:
            candidate = f"{english}: {name}{plus}"
            if len(candidate) <= TITLE_LIMIT:
                others = f" 等 {len(picks)} 条" if plus else ""
                return candidate, f"{chinese}：{name}{others}"
    return english, chinese


def _first_sentence(text: str) -> str:
    text = _plain(text)
    return re.split(r"(?<=[.!?])\s", text, maxsplit=1)[0] if text else ""


def lead_description(picks: list[tuple[str, str, str]]) -> str | None:
    """A meta description from the first two or three picks' summaries (#1107).

    Each pick contributes its summary's first sentence, so the description
    names what the day's lead items are rather than one briefing bullet. It is
    clipped at a word to 160 characters, the length a search result shows.
    None when no pick has a summary.
    """
    sentences = [sentence for sentence in (_first_sentence(p[2]) for p in picks[:3]) if sentence]
    if not sentences:
        return None
    text = " ".join(sentences)
    if len(text) <= DESCRIPTION_LIMIT:
        return text
    return text[: DESCRIPTION_LIMIT - 1].rsplit(" ", 1)[0].rstrip(" ,;:-") + "…"
