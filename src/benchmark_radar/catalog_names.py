"""Readable display names for catalog records (#1476).

Some source records name a benchmark in LaTeX, `M$^3$R-Bench`, or by its
repository slug, `amo-bench-p`, and the benchmark directory showed that string
as the name. Names are fixed here, when the catalog is built, so every surface
reads the same name; the original string stays an alias, so search still
finds it.

Only what the record itself states is used. LaTeX is written out as the text it
renders to. A slug becomes a name only when the record's own description
writes it with capitals, `AMO-Bench-P`, beyond the capital a sentence starts
with; a slug with no such spelling stays as it is, because a name no source
used is not a fact the catalog can publish. Records are never merged by name.
"""

from __future__ import annotations

import re

from .blog_lead import _GREEK

_MATH = re.compile(r"\$([^$]+)\$")
_SYMBOL = re.compile(r"\\(" + "|".join(sorted(_GREEK, key=len, reverse=True)) + r")(?![A-Za-z])")
_SCRIPT = re.compile(r"([\^_])(?:\{([^{}]*)\}|(\\?[A-Za-z0-9]))")
_COMMAND = re.compile(r"\\[A-Za-z]+\*?\s*")
_SUPERSCRIPT = dict(zip("0123456789+-=()n", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿ", strict=True))
_SUBSCRIPT = dict(zip("0123456789+-=()", "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎", strict=True))
# Lower-case words joined by `-` or `_`, as a repository or dataset is named.
_SLUG = re.compile(r"[a-z0-9]+(?:[-_][a-z0-9]+)+")


def _script(match: re.Match[str]) -> str:
    marker, braced, single = match.groups()
    body = braced if braced is not None else single
    table = _SUPERSCRIPT if marker == "^" else _SUBSCRIPT
    if body and all(character in table for character in body):
        return "".join(table[character] for character in body)
    # A script Unicode has no small form for, such as τ^τ, keeps its marker.
    return f"{marker}{body}"


def _math(match: re.Match[str]) -> str:
    text = _SYMBOL.sub(lambda symbol: _GREEK[symbol[1]], match[1])
    text = _SCRIPT.sub(_script, text)
    return _COMMAND.sub("", text).replace("{", "").replace("}", "")


def plain_name(name: str) -> str:
    """The name with its inline LaTeX math written out: `M$^3$ISR` -> `M³ISR`."""
    return " ".join(_MATH.sub(_math, name).split())


def stated_name(slug: str, description: str) -> str | None:
    """How the record's description writes a slug, when it capitalises it.

    `amo-bench-p` in "AMO-Bench-P is a 39-problem subset..." gives
    `AMO-Bench-P`. The spelling must match the slug letter for letter and
    separator for separator; only the case may differ.
    """
    if not _SLUG.fullmatch(slug):
        return None
    pattern = re.compile(rf"(?<![\w-]){re.escape(slug)}(?![\w-])", re.IGNORECASE)
    for match in pattern.finditer(description):
        spelled = match[0]
        if spelled == slug:
            continue
        # A capital that only starts a sentence, "Euskal-agent-bench is ...",
        # is grammar, not the authors' spelling of the name.
        sentence_start = not description[: match.start()].strip() or description[
            : match.start()
        ].rstrip().endswith((".", "!", "?", ":"))
        if sentence_start and spelled == slug[:1].upper() + slug[1:]:
            continue
        return spelled
    return None


def display_name(name: str, description: str = "") -> str:
    """The name a reader sees for a catalog record."""
    plain = plain_name(name)
    if plain != name:
        return plain
    return stated_name(name, description) or name
