"""Institutions behind an arXiv paper, read from OpenAlex or the paper itself (#1120, #1123).

OpenAlex's linked institutions come first: they are normalized names, so one
institution reads the same on every card and can be counted. OpenAlex lags new
papers by days to weeks, so a paper it does not hold yet falls back to the
affiliations its own arXiv HTML prints, or—when HTML conversion dropped them or
there is no HTML—the first page of its arXiv PDF, cleaned but otherwise as
written. The basis travels with the names, and only the OpenAlex basis feeds
any count.

arXiv's HTML marks affiliations in two ways this module reads:

* ``ltx_role_affiliation`` contact spans, one per author;
* numbered lines under the author list (``<sup>1</sup> Nanjing University``),
  which some templates render as a table. A line counts only when it starts
  with a single number or letter marker: an author's own marker follows the
  name (``Yang Chen<sup>1,2</sup>``), so a name is never read as a place.

When HTML yields nothing, the PDF fallback reads the first page between the
author block and the abstract—first looking for numbered or symbol-marked
affiliation rows, then unmarked institution lines directly above the abstract—
and runs every candidate through ``clean_affiliation``.
"""

from __future__ import annotations

import html
import io
import logging
import re
from collections.abc import Callable
from typing import Any

from pypdf import PdfReader
from pypdf.errors import PdfReadError

SHOWN_INSTITUTIONS = 3

BASIS_OPENALEX = "openalex_linked_institutions"
BASIS_ARXIV_HTML = "arxiv_html_affiliations"
BASIS_ARXIV_PDF = "arxiv_pdf_affiliations"

# New-style arXiv ids, with or without a version, in an abs/pdf/html URL, an
# `arxiv:` artifact id, or the DOI arXiv registers (10.48550/arXiv.<id>).
_ARXIV_ID = re.compile(
    r"(?:arxiv\.org/(?:abs|pdf|html)/|arxiv[:.])(\d{4}\.\d{4,5})(?:v\d+)?", re.IGNORECASE
)

_AFFILIATION_SPAN = re.compile(r'<span class="ltx_contact ltx_role_affiliation">')
_SPAN_TAG = re.compile(r"<(/?)span\b[^>]*>")
_AUTHORS_BLOCK = re.compile(r'<div class="ltx_authors[^"]*"[^>]*>')
_LINE_BREAK = re.compile(
    r"<br\b[^>]*>|<(?:div|p)\b[^>]*>"
    r'|<span\b[^>]*class="[^"]*\b(?:ltx_tr|ltx_td|ltx_p|ltx_break|ltx_contact)\b[^"]*"[^>]*>'
)
_MARKER = re.compile(r"[0-9]{1,2}|[a-z]")
_LETTER = re.compile(r"[^\W\d_]")
# Conversion debris and non-affiliation rows arXiv HTML puts beside the
# affiliations: LaTeX left in the text, links, and "Code:" / "Project page:"
# lines (arXiv:2610.22602, 2611.03097).
_NOT_AN_AFFILIATION = re.compile(
    r"\\|[{}]|https?://|www\.|^(?:code|data|project(?: page)?|homepage|github|website)\s*:",
    re.IGNORECASE,
)
# A footnote that runs on after the last affiliation ("UTokyo † Equal
# contribution. * Corresponding authors"): keep what precedes it.
_FOOTNOTE_TAIL = re.compile(
    r"\s*[†‡*∗]?\s*(?:equal contribution|corresponding author).*$", re.IGNORECASE
)
# "Cuicui Zhang, Dylan Joseph, Kewei Sha and Heng Fan": a list of people.
_PERSON = r"[A-Z][\w'’.-]+(?: [A-Z][\w'’.-]+){1,2}"
_PEOPLE_LIST = re.compile(rf"{_PERSON}(?:, {_PERSON})*,? and {_PERSON}")
# Words an institution's name carries. A numbered row must have one, or be an
# acronym ("HKUST"), because author rows are numbered the same way
# (arXiv:2610.35864 numbers "Kaiyu Jiang").
_INSTITUTION_HINT = re.compile(
    r"universit|univ\.|institut|college|school|academ|laborator|\blab\b|labs?\b|research"
    r"|center|centre|hospital|foundation|department|faculty|polytechnic|technolog"
    r"|\binc\b|\bltd\b|\bllc\b|corp|company|group|team|\bai\b|ministry|council"
    r"|universidad|universit[éä]|hochschule|大学|研究",
    re.IGNORECASE,
)
_ACRONYM = re.compile(r"[A-Z][A-Z0-9&-]{1,9}")

# First-page PDF layout boundaries and noise filters (#1123).
_PDF_ABSTRACT_HEADING = re.compile(r"^\s*abstract(?:\s|$|[.:—–-])", re.IGNORECASE)
_PDF_BODY_HEADING = re.compile(
    r"^\s*(?:(?:1|I)\s*\.?\s*introduction\b|(?:figure|fig\.?|table)\s+1\b)",
    re.IGNORECASE,
)
_PDF_URL_OR_LINK = re.compile(
    r"https?://|www\.|github\.com|huggingface\.co"
    r"|^\s*(?:/\w+\s+)?(?:code|data|dataset|project(?: page)?|homepage|github|website|"
    r"leaderboard|benchmark data)\s*:",
    re.IGNORECASE,
)
_PDF_ICON_BAR = re.compile(
    r"\b(?:code|dataset|data|leaderboard|project page|huggingface|github)\b"
    r".*\b(?:code|dataset|data|leaderboard|project page|huggingface|github)\b",
    re.IGNORECASE,
)
_PDF_FOOTNOTE = re.compile(
    r"^\s*[†‡*∗§¶#]?\s*(?:equal contribution|corresponding(?: author)?|correspondence|"
    r"project lead(?:er)?|core contributor|project supervisor|work done|see appendix|"
    r"intern|authors?(?:\s+contributions?)?|e-?mails?|contact|orcid|affiliations?|"
    r"preprint|under review|published|submitted|accepted)\b",
    re.IGNORECASE,
)
_MONTH = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
    r"aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
)
_PDF_DATE_OR_META = re.compile(
    rf"^\s*(?:"
    rf"\d{{4}}[-/.]\d{{1,2}}(?:[-/.]\d{{1,2}})?(?:\s+preprint)?|"
    rf"{_MONTH}\s+\d{{1,2}},?\s+\d{{4}}|"
    rf"{_MONTH}\s+\d{{4}}|"
    rf"\d{{1,2}}\s+{_MONTH}\s+\d{{4}}|"
    rf"(?:a\s+)?preprint|technical report|arxiv:\d{{4}}\.\d{{4,5}}.*|"
    rf"v\d+(?:\.\d+)*\s*[·•|].*arxiv.*"
    rf")\s*$",
    re.IGNORECASE,
)
_PDF_BRACED_EMAIL = re.compile(r"\(?\{[^}]+\}@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\)?")
_PDF_PLAIN_EMAIL = re.compile(r"\(?[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\)?")
_PDF_EMAIL_DOMAIN = re.compile(r"@([A-Za-z0-9-]+)(?:\.[A-Za-z0-9-]+)+")
_PDF_ORCID = re.compile(r"\bORCID\s*:\s*[\dX-]+", re.IGNORECASE)
_CONSUMER_MAIL_DOMAINS = frozenset(
    {
        "gmail",
        "googlemail",
        "yahoo",
        "ymail",
        "outlook",
        "hotmail",
        "live",
        "msn",
        "icloud",
        "me",
        "mac",
        "proton",
        "protonmail",
        "pm",
        "aol",
        "qq",
        "163",
        "126",
        "foxmail",
        "sina",
        "sohu",
        "aliyun",
        "yeah",
        "fastmail",
        "zoho",
        "gmx",
        "mail",
        "yandex",
    }
)
# Word-bounded institution cues for unmarked PDF lines: avoids matching
# title-case surnames ("Ai") or concatenated title words.
_PDF_INSTITUTION_HINT = re.compile(
    r"(?:"
    r"universit|univ\.|institut|college|school|academ|laborator|\blabs?\b|research"
    r"|center|centre|hospital|foundation|department|faculty|polytechnic|technolog"
    r"|\binc\.?\b|\bltd\.?\b|\bllc\b|\bcorp\.?\b|corporation|\bcompany\b|\bgroup\b|\bteam\b"
    r"|\bstudio\b|ministry|council|universidad|universit[éä]|hochschule|大学|研究"
    r")",
    re.IGNORECASE,
)
_UPPER_AI = re.compile(r"\bAI\b")
_ACRONYM_WORD = re.compile(r"\b[A-Z]{2,}\b")
_AI_DOMAIN_ORG = re.compile(r"^[A-Z][A-Za-z0-9-]{1,30}\.ai$", re.IGNORECASE)
_PDF_TITLE_WORD = re.compile(
    r"\b(?:benchmark|benchmarking|technical report|evaluating|evaluation|framework|"
    r"leaderboard|dataset card|survey|long-horizon)\b",
    re.IGNORECASE,
)
_PDF_AUTHOR_MARKER = re.compile(r"[A-Za-z](?:[1-9]\d?(?:,[1-9]\d?)*[,*†‡∗§]*|[*†‡∗§])(?:\s|,|$)")
_PDF_SYMBOL_MARKERS = "♠♣♥♦♤♧♡♢★☆△▲▽▼◊◇○●□■♭♮♯"
_PDF_SYMBOL_START = re.compile(rf"^\s*([{re.escape(_PDF_SYMBOL_MARKERS)}])\s*(.+)$")
_PDF_SYMBOL_SPLIT = re.compile(rf"[{re.escape(_PDF_SYMBOL_MARKERS)}]")
_PDF_NUM_START = re.compile(r"^\s*([1-9]\d?)(?:\s+(.+)|([A-Z][^\s].*))$")


def arxiv_id(text: str | None) -> str | None:
    """The new-style arXiv id a URL or artifact id names, without its version."""
    match = _ARXIV_ID.search(str(text or ""))
    return match.group(1) if match else None


def clean_affiliation(text: str) -> str | None:
    """One affiliation as a reader should see it, or None when it names nothing.

    Collapses whitespace, trims the separators templates leave around a name
    (``Duke University;``), and drops strings with no letter (``[``), e-mail
    addresses, and fragments too short or too long to be an institution.
    """
    value = " ".join(html.unescape(str(text or "")).split())
    value = _FOOTNOTE_TAIL.sub("", value)
    value = value.strip(" ,;:.·|-–—*†‡∗")
    value = re.sub(r"\s+,", ",", value)
    if not _LETTER.search(value) or "@" in value:
        return None
    if _NOT_AN_AFFILIATION.search(value) or _PEOPLE_LIST.fullmatch(value):
        return None
    if len(value) < 3 or len(value) > 160:
        return None
    return value


def _unique(values: list[str | None]) -> list[str]:
    seen: list[str] = []
    for value in values:
        if value and value not in seen:
            seen.append(value)
    return seen


def _element_end(page: str, start: int) -> int:
    """Index just past the element that opens at ``start``, counting nesting."""
    name = re.match(r"<(\w+)", page[start:])
    if not name:
        return len(page)
    depth = 0
    for tag in re.finditer(rf"<(/?){name.group(1)}\b[^>]*>", page[start:]):
        if tag.group(0).endswith("/>"):
            continue
        depth += -1 if tag.group(1) else 1
        if depth == 0:
            return start + tag.end()
    return len(page)


def _without(block: str, css_class: str) -> str:
    """``block`` with every span or div carrying ``css_class`` removed whole."""
    pattern = re.compile(rf'<(?:span|div)\b[^>]*class="[^"]*\b{css_class}\b[^"]*"[^>]*>')
    kept, position = [], 0
    while match := pattern.search(block, position):
        kept.append(block[position : match.start()])
        position = _element_end(block, match.start())
    kept.append(block[position:])
    return "".join(kept)


def _contact_affiliations(page: str) -> list[str]:
    found: list[str | None] = []
    for match in _AFFILIATION_SPAN.finditer(page):
        depth, end = 1, match.end()
        for tag in _SPAN_TAG.finditer(page, match.end()):
            depth += -1 if tag.group(1) else 1
            if depth == 0:
                end = tag.start()
                break
        inner = re.sub(r'<span class="ltx_contact_name">.*?</span>', "", page[match.end() : end])
        text = re.sub(r"<[^>]+>", " ", inner)
        found.append(clean_affiliation(html.unescape(text).removeprefix("Affiliation:")))
    return _unique(found)


def _numbered_affiliations(page: str) -> list[str]:
    opening = _AUTHORS_BLOCK.search(page)
    if not opening:
        return []
    # Source newlines are layout, not lines: only tags start a new line below.
    block = re.sub(r"\s+", " ", page[opening.start() : _element_end(page, opening.start())])
    block = _without(block, "ltx_note")
    block = _without(block, "ltx_role_email")
    block = re.sub(
        r"<sup\b[^>]*>(.*?)</sup>",
        lambda sup: "\x00" + re.sub(r"<[^>]+>", "", sup.group(1)).strip() + "\x01",
        block,
        flags=re.DOTALL,
    )
    text = html.unescape(re.sub(r"<[^>]+>", " ", _LINE_BREAK.sub("\n", block)))
    found: list[str | None] = []
    for line in text.split("\n"):
        line = line.strip()
        if not line.startswith("\x00"):
            continue
        for marker, body in re.findall(r"\x00([^\x01]*)\x01([^\x00]*)", line):
            name = clean_affiliation(body) if _MARKER.fullmatch(marker.strip()) else None
            if name and (_INSTITUTION_HINT.search(name) or _ACRONYM.fullmatch(name)):
                found.append(name)
    return _unique(found)


def arxiv_html_affiliations(page: str) -> list[str]:
    """Affiliations an arXiv HTML page prints, in order, cleaned.

    Some templates put author names in the affiliation slots too
    (arXiv:2610.35864 lists "Kaiyu Jiang" beside "Peking University"). When a
    paper names at least one institution, entries shaped like a person's name
    are dropped; a lone name ("Continker") is kept, since it cannot be told
    apart from a small company.
    """
    found = _contact_affiliations(page) or _numbered_affiliations(page)
    if any(_INSTITUTION_HINT.search(name) for name in found):
        found = [name for name in found if not _looks_like_a_person(name)]
    return found


def _looks_like_a_person(name: str) -> bool:
    return bool(re.fullmatch(_PERSON, name)) and not (
        _INSTITUTION_HINT.search(name) or _ACRONYM.fullmatch(name)
    )


def _has_pdf_institution_signal(text: str) -> bool:
    return bool(
        _PDF_INSTITUTION_HINT.search(text)
        or _UPPER_AI.search(text)
        or _AI_DOMAIN_ORG.fullmatch(text)
    )


def _looks_like_a_person_pdf(name: str) -> bool:
    # "UC Berkeley" or "ETH Zurich" carries an all-caps acronym, not a given name.
    if _ACRONYM_WORD.search(name):
        return False
    return _looks_like_a_person(name)


def _is_prose_line(line: str) -> bool:
    words = line.split()
    if len(words) < 10:
        return False
    lowercase = sum(1 for word in words if word[0].islower())
    return lowercase >= len(words) * 0.5


def _pdf_header_lines(text: str) -> tuple[list[str], bool]:
    """Non-empty lines on page 1 before the abstract or body, and whether Abstract appeared."""
    lines: list[str] = []
    seen_abstract = False
    seen_url = False
    for raw in str(text or "").splitlines():
        line = " ".join(raw.split())
        if not line:
            continue
        if _PDF_ABSTRACT_HEADING.match(line):
            seen_abstract = True
            break
        if _PDF_BODY_HEADING.match(line):
            break
        is_meta = bool(
            _PDF_URL_OR_LINK.search(line)
            or "@" in line
            or _PDF_FOOTNOTE.match(line)
            or _PDF_DATE_OR_META.match(line)
            or _PDF_ICON_BAR.search(line)
        )
        if (
            not is_meta
            and _is_prose_line(line)
            and not _PDF_NUM_START.match(line)
            and not _PDF_SYMBOL_START.match(line)
        ):
            break
        # Templates without an Abstract heading often put a teaser figure right
        # after the Project page / GitHub links; stop once non-metadata resumes.
        if seen_url and not is_meta:
            break
        if len(lines) >= 2 and _PDF_URL_OR_LINK.search(line):
            seen_url = True
        lines.append(line)
    return lines, seen_abstract


def _split_inline_numbered(start_num: int, body: str) -> list[tuple[int, str]]:
    """Split ``1Alaya Lab 2The University of Tokyo`` into ``[(1, ...), (2, ...)]``."""
    pairs: list[tuple[int, str]] = []
    cur_num = start_num
    cur_text = body
    while True:
        best: tuple[int, re.Match[str]] | None = None
        for nxt in range(cur_num + 1, min(cur_num + 5, 26)):
            match = re.search(rf"(?:[,;]?\s+){nxt}(?=\s+[A-Z]|(?=[A-Z][A-Za-z]))", cur_text)
            if match and (best is None or match.start() < best[1].start()):
                best = (nxt, match)
        if best is None:
            pairs.append((cur_num, cur_text))
            return pairs
        nxt, match = best
        pairs.append((cur_num, cur_text[: match.start()]))
        cur_text = cur_text[match.end() :].strip()
        cur_num = nxt


def _pdf_numbered_affiliations(lines: list[str]) -> list[str]:
    pairs: list[tuple[int, str]] = []
    expected = 1
    started = False
    for line in lines:
        if (
            _PDF_DATE_OR_META.match(line)
            or _PDF_FOOTNOTE.match(line)
            or _PDF_URL_OR_LINK.search(line)
        ):
            if started:
                break
            continue
        match = _PDF_NUM_START.match(line)
        if not match:
            if started:
                if pairs and pairs[-1][1].rstrip().endswith(",") and "@" not in line:
                    number, previous = pairs[-1]
                    pairs[-1] = (number, f"{previous} {line}")
                else:
                    break
            continue
        num = int(match.group(1))
        rest = (match.group(2) or match.group(3) or "").strip()
        if not started:
            if num != 1:
                continue
            started = True
        elif num < expected or num > expected + 3:
            break
        split = _split_inline_numbered(num, rest)
        pairs.extend(split)
        expected = split[-1][0] + 1
    cleaned = [
        name
        for _, body in pairs
        if (name := clean_affiliation(body))
        and not _PDF_FOOTNOTE.match(name)
        and not _PDF_DATE_OR_META.match(name)
    ]
    if not cleaned:
        return []
    if not any(_has_pdf_institution_signal(name) or _ACRONYM.fullmatch(name) for name in cleaned):
        return []
    if any(_has_pdf_institution_signal(name) for name in cleaned):
        cleaned = [name for name in cleaned if not _looks_like_a_person_pdf(name)]
    return _unique(cleaned)


def _pdf_symbol_affiliations(lines: list[str]) -> list[str]:
    cleaned: list[str] = []
    for line in lines:
        if not _PDF_SYMBOL_START.match(line):
            continue
        for part in _PDF_SYMBOL_SPLIT.split(line):
            name = clean_affiliation(part)
            if name and not _PDF_FOOTNOTE.match(name) and not _PDF_DATE_OR_META.match(name):
                cleaned.append(name)
    if not cleaned:
        return []
    if not any(_has_pdf_institution_signal(name) or _ACRONYM.fullmatch(name) for name in cleaned):
        return []
    if any(_has_pdf_institution_signal(name) for name in cleaned):
        cleaned = [name for name in cleaned if not _looks_like_a_person_pdf(name)]
    return _unique(cleaned)


def _pdf_email_line_affiliations(line: str) -> list[str]:
    """Keep an organization printed beside an email (``research@mercor.com • Mercor``)."""
    if _PDF_FOOTNOTE.match(line) or _PDF_URL_OR_LINK.search(line):
        return []
    domain_labels = {
        label.lower()
        for label in _PDF_EMAIL_DOMAIN.findall(line)
        if len(label) >= 3 and label.lower() not in _CONSUMER_MAIL_DOMAINS
    }
    stripped = _PDF_ORCID.sub("", _PDF_PLAIN_EMAIL.sub("", _PDF_BRACED_EMAIL.sub("", line)))
    found: list[str] = []
    for part in re.split(r"[•·|;,]", stripped):
        name = clean_affiliation(part)
        if (
            not name
            or not name[0].isupper()
            or _PDF_FOOTNOTE.match(name)
            or _PDF_DATE_OR_META.match(name)
            or _PDF_URL_OR_LINK.search(name)
        ):
            continue
        if _looks_like_a_person_pdf(name) and not _has_pdf_institution_signal(name):
            continue
        slug = re.sub(r"[^a-z0-9]", "", name.lower())
        if _has_pdf_institution_signal(name) or slug in domain_labels:
            found.append(name)
    return found


def _pdf_unmarked_affiliations(lines: list[str]) -> list[str]:
    """Walk backwards from Abstract, skipping trailing metadata to the affiliation block."""
    index = len(lines) - 1
    from_email: list[str] = []
    while index >= 1:
        line = lines[index]
        if (
            _PDF_URL_OR_LINK.search(line)
            or _PDF_ICON_BAR.search(line)
            or _PDF_FOOTNOTE.match(line)
            or _PDF_DATE_OR_META.match(line)
        ):
            index -= 1
            continue
        if "@" in line:
            from_email = _pdf_email_line_affiliations(line) + from_email
            index -= 1
            continue
        break
    found: list[str] = []
    while index >= 1:
        line = lines[index]
        if (
            _PDF_URL_OR_LINK.search(line)
            or _PDF_ICON_BAR.search(line)
            or _PDF_FOOTNOTE.match(line)
            or _PDF_DATE_OR_META.match(line)
            or "@" in line
        ):
            break
        if len(_PDF_AUTHOR_MARKER.findall(line)) >= 2 or _PDF_TITLE_WORD.search(line):
            break
        if line[0].islower():
            break
        name = clean_affiliation(line)
        if not name or not _has_pdf_institution_signal(name):
            break
        found.insert(0, name)
        index -= 1
    return _unique([*found, *from_email])


def pdf_first_page_text(data: bytes) -> str:
    """Plain text of a PDF's first page, or empty string when unreadable."""
    if not data:
        return ""
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    try:
        reader = PdfReader(io.BytesIO(data))
        if not reader.pages:
            return ""
        return str(reader.pages[0].extract_text() or "")
    except (PdfReadError, ValueError, KeyError, IndexError, TypeError):
        return ""


def arxiv_pdf_affiliations(page_text: str) -> list[str]:
    """Affiliations printed on the first page of an arXiv PDF, in order, cleaned (#1123)."""
    lines, seen_abstract = _pdf_header_lines(page_text)
    if not lines:
        return []
    found = _pdf_numbered_affiliations(lines) or _pdf_symbol_affiliations(lines)
    if found:
        return found
    if seen_abstract:
        return _pdf_unmarked_affiliations(lines)
    return []


def openalex_institutions(work: dict[str, Any]) -> list[str]:
    """OpenAlex's linked institutions for a work, in first-appearance order."""
    return _unique(
        [
            str(institution.get("display_name") or "").strip() or None
            for authorship in work.get("authorships") or []
            for institution in authorship.get("institutions") or []
        ]
    )


def lookup(
    paper: str,
    *,
    fetch_json: Callable[[str], Any],
    fetch_text: Callable[[str], Any],
    fetch_bytes: Callable[[str], Any] | None = None,
) -> dict[str, Any] | None:
    """Institutions for one arXiv paper with the basis and URL they were read from.

    Tries OpenAlex first, then the paper's arXiv HTML, then (when
    ``fetch_bytes`` is supplied) the first page of its arXiv PDF. Returns None
    when none of them names an institution. Non-404 lookup errors propagate, so
    a caller can tell "not found" from "not reachable".
    """
    try:
        work = fetch_json(f"https://api.openalex.org/works/doi:10.48550/arXiv.{paper}")
    except Exception as error:  # noqa: BLE001 - OpenAlex 404s every paper it lacks
        if "404" not in str(error):
            raise
        work = {}
    names = openalex_institutions(work or {})
    if names:
        return {
            "basis": BASIS_OPENALEX,
            "source_url": str(work.get("id") or f"https://doi.org/10.48550/arXiv.{paper}"),
            "institutions": names,
        }
    url = f"https://arxiv.org/html/{paper}"
    page: Any = ""
    try:
        page = fetch_text(url)
    except Exception as error:  # noqa: BLE001 - papers without HTML 404
        if "404" not in str(error):
            raise
    names = arxiv_html_affiliations(str(page or ""))
    if names:
        return {"basis": BASIS_ARXIV_HTML, "source_url": url, "institutions": names}
    if fetch_bytes is None:
        return None
    pdf_url = f"https://arxiv.org/pdf/{paper}"
    try:
        raw = fetch_bytes(pdf_url)
    except Exception as error:  # noqa: BLE001 - treat missing PDF as no reading
        if "404" not in str(error):
            raise
        return None
    names = arxiv_pdf_affiliations(pdf_first_page_text(bytes(raw or b"")))
    if not names:
        return None
    return {"basis": BASIS_ARXIV_PDF, "source_url": pdf_url, "institutions": names}
