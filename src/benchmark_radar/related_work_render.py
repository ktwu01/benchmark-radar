from __future__ import annotations

import re
import unicodedata
from typing import Any

_LATEX_SPECIALS = {
    "\\": r"\textbackslash{}",
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "{": r"\{",
    "}": r"\}",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
}
_LOWER_GREEK = dict(
    zip(
        "αβγδεζηθικλμνξπρςστυφχψω",
        "alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi pi rho "
        "varsigma sigma tau upsilon phi chi psi omega".split(),
        strict=True,
    )
)
# Capital Greek letters that have their own LaTeX command; the rest are drawn
# identically to a Latin capital, which pdflatex can typeset.
_UPPER_GREEK = frozenset("Gamma Delta Theta Lambda Xi Pi Sigma Upsilon Phi Psi Omega".split())
_LATIN_LOOKALIKE = {
    "Alpha": "A",
    "Beta": "B",
    "Epsilon": "E",
    "Zeta": "Z",
    "Eta": "H",
    "Iota": "I",
    "Kappa": "K",
    "Mu": "M",
    "Nu": "N",
    "Omicron": "O",
    "Rho": "P",
    "Tau": "T",
    "Chi": "X",
}
# Characters pdflatex (utf8 inputenc, T1 fonts) typesets without extra packages.
_TYPESET_PUNCTUATION = frozenset(
    "\u2018\u2019\u201c\u201d\u2013\u2014\u2022\u0218\u0219\u021a\u021b"
)
_WE_VERB = re.compile(r"^We (\w+)\s+(.*)$", re.DOTALL | re.IGNORECASE)


def _latex_char(char: str) -> str:
    if char in _LATEX_SPECIALS:
        return _LATEX_SPECIALS[char]
    # pdflatex with inputenc rejects Greek text characters, which arXiv titles
    # use for names such as tau-bench; math-mode commands work in every engine.
    name = unicodedata.name(char, "")
    if char in _LOWER_GREEK:
        return f"\\ensuremath{{\\{_LOWER_GREEK[char]}}}"
    if char == "ο":
        return "o"
    if name.startswith("GREEK CAPITAL LETTER ") and name.count(" ") == 3:
        letter = name.rsplit(" ", 1)[-1].capitalize()
        if letter in _UPPER_GREEK:
            return f"\\ensuremath{{\\{letter}}}"
        return _LATIN_LOOKALIKE.get(letter, "")
    if ord(char) <= 0x17F or char in _TYPESET_PUNCTUATION:
        return char
    # CJK text, emoji, and other scripts stop a pdflatex run outright; a
    # dropped glyph costs a character, an unknown one costs the whole paper.
    return ""


# Inline math an arXiv title already writes in TeX, such as `$\tau$-Bench`.
# Escaping it would print the dollar signs and the command literally (#1445).
_INLINE_MATH = re.compile(r"(?<!\\)\$([^$\n]+?)(?<!\\)\$")
# Titles come from outside scholarly metadata and the output is compiled by the
# researcher, so a math span keeps only commands from this list. Each works in
# plain LaTeX math mode without extra packages; anything else, such as
# `\input`, or `\mathbb` which needs amssymb, makes the whole span escaped as
# text instead.
_MATH_COMMANDS = frozenset(
    [
        *_LOWER_GREEK.values(),
        *_UPPER_GREEK,
        *"varepsilon vartheta varpi varrho varphi".split(),
        *"mathcal mathrm mathbf mathit mathsf mathtt".split(),
        *"textrm textit textbf texttt underline overline bar hat tilde vec dot".split(),
        *"times cdot circ infty neq leq geq le ge ll gg pm mp sim approx equiv".split(),
        *"propto to rightarrow leftarrow Rightarrow ldots cdots dots prime star".split(),
        *"ast partial nabla in notin cup cap log exp sqrt frac sum prod lim max min".split(),
    ]
)
# amsmath's `\text` is the same as the kernel's `\textrm` here.
_MATH_RENAMES = {"text": "textrm"}
_MATH_PLAIN = frozenset(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 +-=()[],./'|<>!:;^_{}"
)
_MATH_MAX_LENGTH = 80


def _math_greek(char: str) -> str | None:
    """A Unicode Greek letter inside math as its command, or a Latin lookalike."""
    if char in _LOWER_GREEK:
        return f"\\{_LOWER_GREEK[char]}"
    name = unicodedata.name(char, "")
    if name.startswith("GREEK CAPITAL LETTER ") and name.count(" ") == 3:
        letter = name.rsplit(" ", 1)[-1].capitalize()
        if letter in _UPPER_GREEK:
            return f"\\{letter}"
        return _LATIN_LOOKALIKE.get(letter)
    return None


def _math_body(body: str) -> str | None:
    """The TeX for a `$...$` span if it is unmistakably safe math, else None.

    Prose that happens to hold two dollar signs ("$5 and $10") must stay
    escaped, so a span counts only when it is letters alone (a variable such as
    the `k` in `$k$-NN`, or a word set in math), holds a Greek letter, or uses
    TeX syntax (a command, a sub- or superscript, or a group). It must not start
    or end with a space as a price range would, must be short, must use only
    allowed commands and characters, and must balance its braces, since an
    unbalanced `{` would break the BibTeX field around it.
    """
    if body != body.strip() or len(body) > _MATH_MAX_LENGTH:
        return None
    if not (body.isalpha() or re.search(r"[\\^_{]", body)):
        return None
    out: list[str] = []
    depth = 0
    index = 0
    while index < len(body):
        char = body[index]
        if char == "\\":
            command = re.match(r"[A-Za-z]+", body[index + 1 :])
            if command is None:
                return None
            name = _MATH_RENAMES.get(command.group(), command.group())
            if name not in _MATH_COMMANDS:
                return None
            out.append(f"\\{name}")
            index += 1 + len(command.group())
            continue
        if char in _MATH_PLAIN:
            depth += {"{": 1, "}": -1}.get(char, 0)
            if depth < 0:
                return None
            out.append(char)
        else:
            greek = _math_greek(char)
            if greek is None:
                return None
            # A space ends the command name before a following letter
            # (`\Pi x`, not `\Pix`); TeX ignores it in math.
            following = body[index + 1 : index + 2]
            separator = " " if greek.startswith("\\") and following.isalpha() else ""
            out.append(greek + separator)
        index += 1
    return "".join(out) if depth == 0 else None


def _escape_text(value: str) -> str:
    return "".join(_latex_char(char) for char in value)


def latex_escape(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).replace("\u2026", "...")
    parts: list[str] = []
    cursor = 0
    for match in _INLINE_MATH.finditer(value):
        body = _math_body(match.group(1))
        if body is None:
            continue
        parts.append(_escape_text(value[cursor : match.start()]))
        # The same form a Unicode Greek letter gets, so `$\tau$` and `τ`
        # typeset alike in every engine.
        parts.append(f"\\ensuremath{{{body}}}")
        cursor = match.end()
    parts.append(_escape_text(value[cursor:]))
    return re.sub(r" {2,}", " ", "".join(parts)).strip()


def _sentence(entry: dict[str, Any], *, natbib: bool) -> str:
    key, name, summary = entry["cite_key"], entry["name"], entry["summary"]
    cite = "citep" if natbib else "cite"
    if not summary:
        return f"{latex_escape(name)}~\\{cite}{{{key}}}."
    we_verb = _WE_VERB.match(summary)
    if we_verb and entry["authors"] and natbib:
        return f"\\citet{{{key}}} {we_verb.group(1)} {latex_escape(we_verb.group(2))}"
    if summary.casefold().startswith(name.casefold()):
        rest = summary[len(name) :].lstrip()
        if re.match(r"(a|an|the)\s", rest, re.IGNORECASE):
            rest = f"is {rest}"
        joiner = "" if rest[:1] in {",", ":", ";", "."} else " "
        return f"{latex_escape(name)}~\\{cite}{{{key}}}{joiner}{latex_escape(rest)}"
    return f"{latex_escape(name)}~\\{cite}{{{key}}}: {latex_escape(summary)}"


def render_latex(
    topics: list[dict[str, Any]],
    entries: dict[str, dict[str, Any]],
    *,
    natbib: bool = False,
) -> str:
    lines = ["\\section{Related Work}", "\\label{sec:related-work}"]
    described: set[str] = set()
    cite = "citep" if natbib else "cite"
    for topic in topics:
        lines.extend(["", f"\\paragraph{{{latex_escape(topic['label'])}.}}"])
        fresh = [key for key in topic["cite_keys"] if key not in described]
        seen = [key for key in topic["cite_keys"] if key in described]
        body = [_sentence(entries[key], natbib=natbib) for key in fresh]
        body = [text if text.endswith((".", "...")) else f"{text}." for text in body]
        if seen:
            body.append(f"See also~\\{cite}{{{', '.join(seen)}}}.")
        described.update(fresh)
        if body:
            lines.append("\n".join(body))
    return "\n".join(lines) + "\n"


def _flag(value: bool) -> str:
    return "yes" if value else "no"


def render_markdown(
    topics: list[dict[str, Any]],
    entries: dict[str, dict[str, Any]],
    *,
    coverage: dict[str, Any],
) -> str:
    lines = ["## Related work candidates", "", coverage["statement"], "", "### Topics", ""]
    for topic in topics:
        statuses = ", ".join(
            f"{scope}: {status}" for scope, status in topic["search_status"].items()
        )
        kept = len(topic["cite_keys"])
        lines.append(f"- **{topic['label']}** (`{topic['query']}`): {kept} kept; {statuses}")
    lines.extend(
        [
            "",
            "### Comparison",
            "",
            "| Work | Cite key | Topics | Record | Paper | Repo | Dataset | Openness | Verify |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
    )
    for entry in entries.values():
        axes = entry["axes"]
        name = entry["name"].replace("|", "\\|")
        work = f"[{name}]({entry['url']})" if entry["url"] else name
        record = "catalog" if entry["kind"] == "catalog" else "Radar lead"
        lines.append(
            f"| {work} | `{entry['cite_key']}` | {'; '.join(entry['topics'])} | {record} | "
            f"{_flag(axes['has_paper'])} | {_flag(axes['has_repo'])} | "
            f"{_flag(axes['has_dataset'])} | {axes['openness']} | "
            f"{', '.join(entry['verification']) or 'none'} |"
        )
    return "\n".join(lines) + "\n"
