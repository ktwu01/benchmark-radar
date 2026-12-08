"""Name a daily post after the benchmark it leads with (#593, #1107).

A search result titled "Daily AI benchmark brief: 2026-11-03" names nothing a
reader searches for. These helpers pick the same benchmarks as the day's share
cards and turn them into a short, faithful title and meta description.

Search results cut titles near 60 characters, so a title leads with the date
and topic, "AI benchmark brief, Oct 27 2026: V3AST-Bench +6", and stays within
60 characters before the site suffix (#1107). It names the day's first pick
with a proper name that fits, a repository slug only when no proper name
fits, and never LaTeX or a clipped phrase.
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
# A math symbol is part of a name, `$\tau$-Rec-Books` reads as τ-Rec-Books, so
# it is written out before other commands are dropped.
_GREEK = {
    name: chr(code)
    for names, start in (
        (
            "alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi "
            "omicron pi rho varsigma sigma tau upsilon phi chi psi omega",
            0x3B1,
        ),
        (
            "Alpha Beta Gamma Delta Epsilon Zeta Eta Theta Iota Kappa Lambda Mu Nu Xi "
            "Omicron Pi Rho _ Sigma Tau Upsilon Phi Chi Psi Omega",
            0x391,
        ),
    )
    for code, name in enumerate(names.split(), start)
    if name != "_"
}
_GREEK |= {"varepsilon": "ε", "vartheta": "ϑ", "varphi": "φ", "varpi": "ϖ", "varrho": "ϱ"}
_MATH_SYMBOL = re.compile(
    r"\\(" + "|".join(sorted(_GREEK, key=len, reverse=True)) + r")(?![A-Za-z])"
)
_MARKUP = re.compile(r"</?[A-Za-z][^>]*>|[$^{}\\*`]")
# A bare repository slug: lower-case words joined by `-`, `_` or `.`, such as
# `kusaal-wikipedia-benchmark` or `qwen3.8-27b-benchmark-results`.
_SLUG = re.compile(r"[a-z0-9]+(?:[-_.][a-z0-9]+)+")
# A repository title, `owner/name`, as the Today card shows a GitHub release,
# with the release version when it has one: `NVIDIA/garak v0.17.1`.
_REPOSITORY = re.compile(r"[\w.-]+/(?P<name>[\w.-]+)(?:\s+v?\d[\w.+-]*)?")
TITLE_LIMIT = 60
DESCRIPTION_MINIMUM = 140
DESCRIPTION_LIMIT = 160
# The most a cut at a word may give back before it cuts mid-word instead.
_WORD_SLACK = 12
# What every brief is, adapted from the brief index's description (blog.py):
# the last text a short day's meta description draws on. On its own it fills
# the 140-character minimum.
ABOUT = (
    "Benchmark Radar's daily brief: what new AI benchmarks and evaluations "
    "appeared, how strong the evidence was, and which claims the record does "
    "not support."
)


def _plain(text: str) -> str:
    """Text without LaTeX commands, math delimiters or markup."""
    text = _MATH_SYMBOL.sub(lambda match: _GREEK[match[1]], text)
    return " ".join(_MARKUP.sub("", _TEX_COMMAND.sub("", text)).split())


def _display_name(title: str) -> str | None:
    """The lead name a title can show, or None if it has only a clipped phrase."""
    name = _plain(_lead_name(_plain(title)))
    return None if not name or name.endswith("…") else name


def _is_slug(title: str, name: str) -> bool:
    """Whether a pick's name is a bare repository slug rather than a proper name.

    A slug joins lower-case words with `-`, `_` or `.`. A repository title,
    `owner/name` with or without a release version, also counts when its
    repository name is all lower case, so `devashish-1305/repo2bench` and
    `NVIDIA/garak v0.17.1` are slugs too; a name with capitals,
    `chartact-benchmark/ChartAct`, is a proper name.
    """
    if _SLUG.fullmatch(name):
        return True
    repository = _REPOSITORY.fullmatch(title.strip())
    return bool(repository) and repository["name"] == repository["name"].lower()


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
    a bare repository slug leads only when no proper name fits. When no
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
    # Proper names first, then slugs: a slug leads only when no proper name fits.
    names = [name for name, slug in named if not slug] + [name for name, slug in named if slug]
    # Picks in order; for each, the count first, then the name alone if only
    # that fits. An earlier pick leads even without its count (#1107).
    counts = dict.fromkeys((f" +{more}" if more else "", ""))
    for name in names:
        for plus in counts:
            candidate = f"{english}: {name}{plus}"
            if len(candidate) <= TITLE_LIMIT:
                others = f" 等 {len(picks)} 条" if plus else ""
                return candidate, f"{chinese}：{name}{others}"
    return english, chinese


def _sentences(text: str) -> list[str]:
    text = _plain(text)
    return re.split(r"(?<=[.!?])\s", text) if text else []


def _same(sentence: str) -> str:
    """A sentence reduced for comparison: case, spacing and end punctuation dropped."""
    return " ".join(sentence.rstrip(" .!?…").casefold().split())


def _clip(text: str, length: int, *, at_word: bool = True) -> str:
    """``text`` within ``length`` characters, ending in "…" when cut.

    The cut falls at a word unless that would drop more than a few characters,
    as before a long URL or hash; then it falls mid-word.
    """
    if len(text) <= length:
        return text
    cut = text[: length - 1]
    head = cut.rsplit(" ", 1)[0].rstrip(" ,;:-") if at_word else cut
    if len(head) < len(cut) - _WORD_SLACK:
        head = cut
    return head + "…"


def _fit(parts: list[str], *, at_word: bool) -> str:
    """The parts joined within 160 characters, each clipped to a shared cap.

    The cap is the largest one that fits, so a short part keeps its whole
    text and leaves room for the others, and no single long part crowds the
    rest out of the description.
    """
    low, high = 1, max(len(part) for part in parts)
    while low < high:
        cap = (low + high + 1) // 2
        joined = " ".join(_clip(part, cap, at_word=at_word) for part in parts)
        low, high = (cap, high) if len(joined) <= DESCRIPTION_LIMIT else (low, cap - 1)
    return " ".join(_clip(part, low, at_word=at_word) for part in parts)


def lead_description(picks: list[tuple[str, str, str]], fallback: str = "") -> str:
    """A meta description from the first two or three picks' summaries (#1107).

    Each of the first three picks contributes its summary's first sentence, so
    the description names what the day's lead items are rather than one
    briefing bullet. A day whose summaries come to fewer than 140 characters,
    the issue's lower bound, keeps adding text until it reaches 140: the rest
    of the picks' summaries, then ``fallback``, then what every brief is,
    skipping any sentence the description already has.
    Text past 160 characters, the length a search result shows, is shared out:
    each part is clipped to the same cap, so every pick keeps a place.
    """
    summaries = [_sentences(pick[2]) for pick in picks]
    parts = [first for first, *_ in (s for s in summaries[:3] if s)]
    more = [sentence for s in summaries[:3] for sentence in s[1:]]
    more += [sentence for s in summaries[3:] for sentence in s]
    more += _sentences(fallback)
    more.append(ABOUT)
    for sentence in more:
        if len(" ".join(parts)) >= DESCRIPTION_MINIMUM:
            break
        # The fallback is often the briefing bullet a card blurb was taken
        # from, so a sentence the description already has is not added twice.
        # Only a whole sentence counts as a repeat: ABOUT always pads.
        if sentence is ABOUT or _same(sentence) not in {_same(part) for part in parts}:
            parts.append(sentence)
    text = _fit(parts, at_word=True)
    # Cuts at words can each give back a few characters; if together they
    # leave the text short, cut mid-word instead.
    return text if len(text) >= DESCRIPTION_MINIMUM else _fit(parts, at_word=False)
