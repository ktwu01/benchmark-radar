from __future__ import annotations

import re
import unicodedata
from html import escape
from typing import Any
from urllib.parse import quote

from .citation import ARXIV_URL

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
# `$$...$$` (display math) is matched as one unit before `$...$`, so its inner
# pair cannot be taken for inline math and leave the outer dollars printed.
_INLINE_SPAN = r"\$(?!\$)([^$\n]+?)(?<!\\)\$"
_INLINE_MATH = re.compile(_INLINE_SPAN)
# In `$x$$y$`, the middle dollars close one span and open the next.
_MATH_RUN = re.compile(rf"(?<![\\$])(?:\$\$([^$\n]+?)(?<!\\)\$\$|((?:{_INLINE_SPAN})+))(?!\$)")
_NUMBER = re.compile(r"[0-9]+(?:\.[0-9]+)?")
# Titles come from outside scholarly metadata and the output is compiled by the
# researcher, so a math span is parsed against a small grammar and rebuilt from
# what was parsed, never copied through. Every command below works in plain
# LaTeX math mode without extra packages and is listed with the number of
# braced or single-token arguments it takes. Anything outside the grammar, such
# as `\input`, TeX's `^^5c` spelling of a backslash, `\mathbb` (which needs
# amssymb), or an incomplete `$x^$` or `$\frac{a}$`, makes the whole span
# escaped as text instead (#1445).
_MATH_SYMBOLS = frozenset(
    [
        *_LOWER_GREEK.values(),
        *_UPPER_GREEK,
        *"varepsilon vartheta varpi varrho varphi".split(),
        *"times cdot circ infty neq leq geq le ge ll gg pm mp sim approx equiv".split(),
        *"propto to rightarrow leftarrow Rightarrow ldots cdots dots prime star".split(),
        *"ast partial nabla in notin cup cap log exp sum prod lim max min".split(),
    ]
)
# One argument, itself math.
_MATH_UNARY = frozenset(
    [
        *"mathcal mathrm mathbf mathit mathsf mathtt".split(),
        *"underline overline bar hat tilde vec dot sqrt".split(),
    ]
)
# One argument, set as text and escaped like text outside math.
_MATH_TEXT = frozenset("textrm textit textbf texttt".split())
_MATH_BINARY = frozenset({"frac"})
# amsmath's `\text` is the same as the kernel's `\textrm` here.
_MATH_RENAMES = {"text": "textrm"}
_MATH_ORDINARY = frozenset(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789+-=()[],./|<>!:;"
)
_MATH_MAX_LENGTH = 80


def _math_greek(char: str) -> str | None:
    """A Unicode Greek letter inside math as its command, or a Latin lookalike."""
    if char in _LOWER_GREEK:
        return f"\\{_LOWER_GREEK[char]}"
    if char == "ο":
        # Omicron has no command; it is set as `o`, as outside math.
        return "o"
    name = unicodedata.name(char, "")
    if name.startswith("GREEK CAPITAL LETTER ") and name.count(" ") == 3:
        letter = name.rsplit(" ", 1)[-1].capitalize()
        if letter in _UPPER_GREEK:
            return f"\\{letter}"
        return _LATIN_LOOKALIKE.get(letter)
    return None


class _NotMath(Exception):
    """The span falls outside the math grammar."""


class _MathParser:
    """A recursive-descent parser for the math a title may keep.

        expr     := (nucleus scripts | scripts)*
        scripts  := ("^" operand | "_" operand | "'")*, each of ^ and _ once
        nucleus  := ordinary | greek | symbol | unary arg | text-command text-arg
                    | "\frac" arg arg | "{" expr "}"
        operand  := ordinary | greek | symbol | "{" expr "}"
        arg      := operand

    Spaces between tokens are allowed, as TeX skips them in math.
    """

    def __init__(self, body: str) -> None:
        self.body = body
        self.index = 0

    def parse(self) -> str:
        out = self._expr()
        if self.index != len(self.body):
            raise _NotMath
        return out

    def _peek(self) -> str:
        return self.body[self.index] if self.index < len(self.body) else ""

    def _skip_spaces(self) -> str:
        start = self.index
        while self._peek() == " ":
            self.index += 1
        return " " if self.index > start else ""

    def _expr(self, stops: str = "}") -> str:
        out: list[str] = []
        while True:
            space = self._skip_spaces()
            char = self._peek()
            if not char or char in stops:
                return "".join(out)
            out.append(space)
            if char not in "^_'":
                out.append(self._nucleus())
            out.append(self._scripts())

    def _scripts(self) -> str:
        out: list[str] = []
        used: set[str] = set()
        while True:
            # TeX ignores spaces in math, so a script after a space still
            # belongs to this nucleus. Spaces are consumed only when a script
            # follows, so `\log n` keeps the space ending the command.
            ahead = self.index
            while ahead < len(self.body) and self.body[ahead] == " ":
                ahead += 1
            if ahead >= len(self.body) or self.body[ahead] not in "^_'":
                break
            self.index = ahead
            char = self._peek()
            if char == "'":
                # Primes are a superscript. One run of them is allowed, and a
                # `^` straight after it joins it (`x'^2`); any other prime is a
                # double superscript in TeX (`x^2'`, `x'_i'`).
                if "^" in used:
                    raise _NotMath
                while self._peek() == "'":
                    out.append("'")
                    self.index += 1
                    self._skip_spaces()
                if self._peek() != "^":
                    used.add("^")
                    continue
                self.index += 1
                used.add("^")
                self._skip_spaces()
                out.append("^" + self._braced(self._operand()))
                continue
            if char in used:
                raise _NotMath
            used.add(char)
            self.index += 1
            self._skip_spaces()
            # Always braced: an unbraced command operand such as `x^\log` is
            # a TeX error, while `x^{\log}` is fine.
            out.append(char + self._braced(self._operand()))
        return "".join(out)

    def _command(self) -> str:
        match = re.match(r"\\([A-Za-z]+)", self.body[self.index :])
        if match is None:
            raise _NotMath
        self.index += match.end()
        return _MATH_RENAMES.get(match.group(1), match.group(1))

    def _single(self) -> str:
        """An ordinary character, a Greek letter, or an argument-free command."""
        char = self._peek()
        if char == "\\":
            name = self._command()
            if name not in _MATH_SYMBOLS:
                raise _NotMath
            # A following letter would otherwise run into the command name.
            return f"\\{name}" + (" " if self._peek().isalpha() else "")
        if char in _MATH_ORDINARY:
            self.index += 1
            return char
        greek = _math_greek(char) if char else None
        if greek is None:
            raise _NotMath
        self.index += 1
        return greek + (" " if greek.startswith("\\") and self._peek().isalpha() else "")

    def _group(self) -> str:
        self.index += 1
        inner = self._expr()
        if self._peek() != "}":
            raise _NotMath
        self.index += 1
        return "{" + inner + "}"

    def _operand(self) -> str:
        if self._peek() == "{":
            return self._group()
        return self._single()

    def _text_argument(self) -> str:
        """A text command's braced argument, escaped like the rest of the title.

        It is set in text mode, so each character goes through the same
        escaping as text outside math (`AMEND++` stays `AMEND++`, `&` becomes
        `\\&`). A backslash, brace or dollar sign inside it is not plain text,
        so the span is rejected instead.
        """
        self._skip_spaces()
        if self._peek() != "{":
            raise _NotMath
        end = self.body.find("}", self.index)
        text = self.body[self.index + 1 : end] if end != -1 else None
        if text is None or set(text) & set("\\{}$"):
            raise _NotMath
        self.index = end + 1
        return "{" + _escape_text(text) + "}"

    def _nucleus(self) -> str:
        char = self._peek()
        if char == "{":
            return self._group()
        if char == "\\":
            start = self.index
            name = self._command()
            if name in _MATH_UNARY:
                self._skip_spaces()
                index = ""
                if name == "sqrt" and self._peek() == "[":
                    # LaTeX stops at the first ungrouped closing bracket.
                    # Group the rebuilt index if it contains a nested one.
                    self.index += 1
                    body = self._expr(stops="]")
                    index = "[{" + body + "}]" if "]" in body else "[" + body + "]"
                    if self._peek() != "]":
                        raise _NotMath
                    self.index += 1
                    self._skip_spaces()
                return f"\\{name}" + index + self._braced(self._operand())
            if name in _MATH_TEXT:
                return f"\\{name}" + self._text_argument()
            if name in _MATH_BINARY:
                self._skip_spaces()
                first = self._braced(self._operand())
                self._skip_spaces()
                return f"\\{name}" + first + self._braced(self._operand())
            self.index = start
        return self._single()

    @staticmethod
    def _braced(operand: str) -> str:
        return operand if operand.startswith("{") else "{" + operand.rstrip() + "}"


def _math_body(body: str) -> str | None:
    """The TeX for a `$...$` span if it is unmistakably safe math, else None.

    Prose that happens to hold two dollar signs ("$5 and $10", "$5M-$10M")
    must stay escaped. So a span counts only when it uses TeX syntax (a
    command, a sub- or superscript, a prime, or a group), a standalone
    number, or a letter without a leading digit: `$k$`, `$30$`, `$GF(2)$`
    and `$x'$` count, `$5M-$` does not. It must also not start or end with a
    space as a price range would, must be short, and must parse in full against
    `_MathParser`'s grammar.
    """
    if body != body.strip() or len(body) > _MATH_MAX_LENGTH:
        return None
    has_syntax = re.search(r"[\\^_{']", body) is not None
    has_letter = any(char.isalpha() for char in body)
    if not (has_syntax or (has_letter and not body[0].isdigit()) or _NUMBER.fullmatch(body)):
        return None
    try:
        return _MathParser(body).parse()
    except _NotMath:
        return None


def _escape_text(value: str) -> str:
    return "".join(_latex_char(char) for char in value)


# arXiv metadata writes some author names in TeX, such as `Pican\c{c}o` or
# `{\DJ}or{\dj}evi\'c`. Escaping them prints the backslashes, so the accents
# are read back to the Unicode letters the name spells (#1445).
_TEX_ACCENTS = {
    "'": "\u0301",  # combining acute accent
    "`": "\u0300",  # combining grave accent
    "^": "\u0302",  # combining circumflex accent
    '"': "\u0308",  # combining diaeresis
    "~": "\u0303",  # combining tilde
    "=": "\u0304",  # combining macron
    ".": "\u0307",  # combining dot above
    "u": "\u0306",  # combining breve
    "v": "\u030c",  # combining caron
    "H": "\u030b",  # combining double acute accent
    "c": "\u0327",  # combining cedilla
    "k": "\u0328",  # combining ogonek
    "r": "\u030a",  # combining ring above
    "d": "\u0323",  # combining dot below
    "b": "\u0331",  # combining macron below
}
_TEX_LETTERS = {
    "i": "ı",
    "j": "ȷ",
    "o": "ø",
    "O": "Ø",
    "l": "ł",
    "L": "Ł",
    "ss": "ß",
    "ae": "æ",
    "AE": "Æ",
    "oe": "œ",
    "OE": "Œ",
    "aa": "å",
    "AA": "Å",
    "dj": "đ",
    "DJ": "Đ",
    "dh": "ð",
    "DH": "Ð",
    "th": "þ",
    "TH": "Þ",
}
_TEX_LETTER = re.compile(
    r"\\(" + "|".join(sorted(_TEX_LETTERS, key=len, reverse=True)) + r")(?![A-Za-z])(?:\{\}| )?"
)
# `\'e`, `\'{e}`, `\c{c}`, `\c c`, and `\'{\i}` once `\i` is a letter.
_TEX_ACCENT = re.compile(
    r"\\(?:([" + re.escape("'`^\"~=.") + r"])\s*|([uvHckrdb])(?: +|(?=\{)))"
    r"(?:\{([^\W\d_])\}|([^\W\d_]))"
)
_TEX_GROUPED_LETTERS = re.compile(r"\{([^\W\d_]+)\}")


def tex_name_to_unicode(value: str) -> str:
    """A name's TeX accent commands as Unicode letters; other TeX is left as is."""
    if "\\" not in value:
        return value
    text = _TEX_LETTER.sub(lambda match: _TEX_LETTERS[match.group(1)], value)

    def accented(match: re.Match[str]) -> str:
        accent, braced, bare = match.group(1) or match.group(2), match.group(3), match.group(4)
        # `\'{\i}` accents the dotless i; the accent takes the dot's place.
        letter = {"ı": "i", "ȷ": "j"}.get(braced or bare, braced or bare)
        return letter + _TEX_ACCENTS[accent]

    text = _TEX_ACCENT.sub(accented, text)
    text = _TEX_GROUPED_LETTERS.sub(r"\1", unicodedata.normalize("NFC", text))
    # A command outside these lists keeps the whole name as written, so it is
    # escaped exactly as before rather than half-converted.
    return value if any(char in text for char in "\\{}") else text


def latex_escape_plain(value: str) -> str:
    """Render a title as in exports written before TeX math was recognized."""
    value = unicodedata.normalize("NFKC", value).replace("\u2026", "...")
    return re.sub(r" {2,}", " ", _escape_text(value)).strip()


def latex_escape(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).replace("\u2026", "...")
    parts: list[str] = []
    cursor = 0
    for match in _MATH_RUN.finditer(value):
        parts.append(_escape_text(value[cursor : match.start()]))
        spans = _INLINE_MATH.finditer(value, match.start(), match.end()) if match[2] else [match]
        for span in spans:
            raw_body = span[1]
            if _NUMBER.fullmatch(raw_body) and value[span.end() : span.end() + 1].isdigit():
                body = None
            else:
                body = _math_body(raw_body)
            # Use the same form as Unicode Greek, so TeX and Unicode agree.
            parts.append(f"\\ensuremath{{{body}}}" if body is not None else _escape_text(span[0]))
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


def _review_text(value: str) -> str:
    text = escape(" ".join(value.split()), quote=False)
    return re.sub(r"([\\`*_\[\]])", r"\\\1", text)


def render_review(
    topics: list[dict[str, Any]], entries: dict[str, dict[str, Any]], *, coverage: dict[str, Any]
) -> str:
    """Organize recorded descriptions by topic, with stable references across topics."""
    lines = ["# Literature review", "", coverage["statement"]]
    numbers = {key: number for number, key in enumerate(entries, 1)}
    described: set[str] = set()
    for topic in topics:
        lines.extend(["", f"## {_review_text(topic['label'])}", ""])
        keys = topic["cite_keys"]
        if not keys:
            lines.append("No candidates retained for this query in the local corpus.")
            continue
        for key in keys:
            entry = entries[key]
            label = _review_text(entry["name"])
            citation = f"[{numbers[key]}]"
            if key in described:
                lines.append(f"- {label} {citation} (also discussed above).")
                continue
            described.add(key)
            summary = _review_text(entry["summary"]) or "No usable description in this record."
            lines.append(f"- {label} {citation} — {summary}")
        papers = sum(bool(entries[key]["axes"]["has_paper"]) for key in keys)
        datasets = sum(bool(entries[key]["axes"]["has_dataset"]) for key in keys)
        lines.extend(
            [
                "",
                f"Records with a paper link: {papers}/{len(keys)}. "
                f"Records with a dataset link: {datasets}/{len(keys)}.",
            ]
        )
        unchecked = [f"[{numbers[key]}]" for key in keys if not entries[key]["axes"]["has_dataset"]]
        if unchecked:
            lines.append(
                "Before comparing data availability, check the original sources for "
                + ", ".join(unchecked)
                + ". These records have no dataset link."
            )

    if entries:
        lines.extend(["", "## Sources", ""])
    for key, entry in entries.items():
        label = _review_text(entry["name"])
        url = entry["url"] or ""
        if url.lower().startswith(("https://", "http://")):
            label = f"[{label}]({quote(url, safe=':/?#@!$&+,;=%')})"
        provenance = "Unverified Radar lead" if entry["kind"] == "radar" else "Catalog record"
        lines.append(f"{numbers[key]}. {label} — {provenance} (`{key}`)")
    lines.extend(["", f"Discovery source: [Benchmark Radar]({ARXIV_URL})."])
    return "\n".join(lines) + "\n"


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
