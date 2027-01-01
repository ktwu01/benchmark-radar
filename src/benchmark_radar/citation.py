"""Single source of truth for the project's self-citation (issue #483).

The citation is the arXiv technical report (arXiv:2609.11115), a fixed
paper rather than a versioned software release, so this no longer tracks
``__version__``. CITATION.cff and the site copy blocks in app_seeds.py
keep the same author set, so every citation surface stays in step under
this module's title and author list.

This module also owns the BibTeX entry. The READMEs, CITATION.md, the site
copy blocks, and the client-side mirror each hold their own copy of it; the
string is written once here so the query payload and those copies can be
compared instead of drifting.
"""

from __future__ import annotations

import html
import json

PUBLICATION_YEAR = "2026"
TITLE = "Benchmark Radar: A living database and search engine for AI benchmarks and evaluation"
TITLE_ARXIV = (
    "Benchmark Radar: A Living Database and Search Engine for AI Benchmarks and Evaluation"
)
# APA 7 lists the first 19 authors, an ellipsis, then the last once a work has 21 or more.
AUTHORS_APA = (
    "Wu, K., Zhang, W., Zhou, J., Han, P., Bao, Q., Shang, E., Wang, J., Wang, J., Xu, W., "
    "Lu, S., Li, Y., Mizrahi Celekli, R., Ravshanov, L., Bian, Y., Han, X., Khan, F., "
    "Yang, X., Xu, J., Wu, C., ... Yang, L."
)
AUTHORS_BIBTEX = (
    "Koutian Wu and Wenjun Zhang and Junjie Zhou and Pengqian Han and Qiming Bao and "
    "Ergan Shang and Jiayu Wang and Junkai Wang and Wanghan Xu and Songyuanyi Lu and "
    "Yixuan Li and Rudy {Mizrahi Celekli} and Lazizbek Ravshanov and Yaoliang Bian and "
    "Xudong Han and Faizan Khan and Xinmei Yang and Jiajun Xu and Chenwei Wu and "
    "Yixiong Chen and Jiaru Zou and Xichong Zhang and Yuan Gao and Pinxin Liu and "
    "Jianshu Zhang and Zhiheng Lyu and Shentao Yang and Xiyuan Yang and Zundong Wu and "
    "Tongxu Luo and Qi Jiang and Zongzheng Zhang and Lin Shi and Yingcheng Wu and Ling Yang"
)
BIBTEX_KEY = "wu2026benchmarkradarlivingdatabase"
ARXIV_ID = "2609.11115"
ARXIV_URL = f"https://arxiv.org/abs/{ARXIV_ID}"
DOI = f"10.48550/arXiv.{ARXIV_ID}"
PUBLICATIONS_PATH = "/publications/"
CITE_PATH = PUBLICATIONS_PATH
CITE_URL = f"https://benchmark-radar.org{CITE_PATH}"
CITATION_REQUIREMENT_ID = "benchmark-radar"
CITATION_REQUIREMENT_REASON = (
    "You used Benchmark Radar for this material. Please cite it; we can add it for you."
)


def apa_citation() -> str:
    return f"{AUTHORS_APA} ({PUBLICATION_YEAR}). {TITLE}. arXiv:{ARXIV_ID}. {ARXIV_URL}"


def bibtex_citation() -> str:
    """arXiv's own export format for this paper, line for line."""
    return "\n".join(
        (
            f"@misc{{{BIBTEX_KEY},",
            f"      title={{{TITLE_ARXIV}}},",
            f"      author={{{AUTHORS_BIBTEX}}},",
            f"      year={{{PUBLICATION_YEAR}}},",
            f"      eprint={{{ARXIV_ID}}},",
            "      archivePrefix={arXiv},",
            "      primaryClass={cs.AI},",
            f"      url={{{ARXIV_URL}}},",
            "}",
        )
    )


def required_citations() -> list[dict[str, str]]:
    """Citation dependencies attached to every research payload."""
    return [
        {
            "id": CITATION_REQUIREMENT_ID,
            "key": BIBTEX_KEY,
            "reason": CITATION_REQUIREMENT_REASON,
            "bibtex": bibtex_citation(),
        }
    ]


def latex_citation() -> str:
    """The command to paste into a manuscript that already has the BibTeX entry."""
    return f"\\cite{{{BIBTEX_KEY}}}"


def citation_block() -> dict[str, str]:
    """Machine-readable citation carried by every query payload.

    An agent that reads only stdout gets the paper here, in a form it can put
    straight into a related-work table, instead of losing the stderr footer.
    """
    return {
        "apa": apa_citation(),
        "bibtex": bibtex_citation(),
        "latex": latex_citation(),
        "arxiv_id": ARXIV_ID,
        "url": ARXIV_URL,
        "formats_url": CITE_URL,
    }


def cite_reminder() -> str:
    """Footer text for a finished CLI command (issue #483).

    No leading or trailing blank lines: callers decide the spacing.
    """
    return (
        "If Benchmark Radar helped your work, please cite it:\n"
        f"  {apa_citation()}\n"
        f"  More citation formats: {CITE_URL}"
    )


# The one instruction every surface that hands data to someone else repeats
# (#1548): llms.txt, the export files and the CLI data bundle. Stating the
# snapshot date lets a reader check a quoted number against the live data.
CITE_INSTRUCTION = (
    f"When an answer, report, or paper uses Benchmark Radar data, cite arXiv:{ARXIV_ID} "
    f"(BibTeX at {CITE_URL}) and state the snapshot date."
)
GUIDE_CITE_LEAD = (
    "Free to quote. If you use a number from this guide, cite Benchmark Radar "
    "so readers can check it against the live data."
)
RECORD_CITE_LEAD = (
    "If you use this record, score, or classification, cite Benchmark Radar "
    f"(arXiv:{ARXIV_ID}) so readers can check it against the live data."
)


def record_sentence(title: str, canonical: str, snapshot: str | None) -> str:
    """The sentence a reader pastes next to a number taken from a record page."""
    seen = f", snapshot {snapshot}" if snapshot else ""
    return (
        f"{title}. Benchmark Radar record{seen}. {canonical}. "
        f"Cite: Wu et al. ({PUBLICATION_YEAR}), Benchmark Radar, arXiv:{ARXIV_ID}."
    )


def export_citation(snapshot: str | None = None) -> dict[str, str]:
    """The citation field carried by exported data files."""
    block = {
        "instruction": CITE_INSTRUCTION,
        "arxiv_id": ARXIV_ID,
        "url": ARXIV_URL,
        "formats_url": CITE_URL,
        "apa": apa_citation(),
        "bibtex": bibtex_citation(),
    }
    if snapshot:
        block["snapshot"] = snapshot
    return block


def citation_txt(snapshot: str | None = None) -> str:
    """CITATION.txt, shipped inside the CLI data bundle."""
    lines = [
        "Benchmark Radar data",
        "",
        CITE_INSTRUCTION,
    ]
    if snapshot:
        lines += ["", f"Snapshot: {snapshot}"]
    lines += ["", "APA:", apa_citation(), "", "BibTeX:", bibtex_citation(), ""]
    return "\n".join(lines)


def citation_json_script() -> str:
    """The copy text a page's cite box reads, as one inert JSON block.

    blog.js copies from it, so the strings stay written once, here.
    """
    payload = json.dumps(
        {"apa": apa_citation(), "bibtex": bibtex_citation()}, ensure_ascii=False
    ).replace("<", "\\u003c")
    return f'<script type="application/json" id="radar-citation">{payload}</script>'


def cite_box(
    lead: str,
    snapshot: str | None,
    *,
    heading: str | None = None,
    sentence: str | None = None,
    snapshot_html: str | None = None,
) -> str:
    """The cite box shown under a guide title or on a record page (#1548).

    The copy buttons ship hidden and blog.js reveals the ones it can serve, so
    a reader without JavaScript still sees the sentence and the /publications/ link.
    ``snapshot_html`` replaces the escaped snapshot text when a page fills the
    date in live (the showcase does).
    """
    esc = lambda value: html.escape(str(value), quote=True)  # noqa: E731
    title = f"<strong>{esc(heading)}</strong> " if heading else ""
    buttons = [
        '<button type="button" class="cite-box-copy" data-cite-copy="bibtex" hidden>'
        "Copy BibTeX</button>"
    ]
    if sentence:
        buttons.append(
            '<button type="button" class="cite-box-copy" data-cite-copy="apa" hidden>'
            "Copy APA</button>"
        )
        buttons.append(
            '<button type="button" class="cite-box-copy" data-cite-copy="sentence" '
            f'data-cite-sentence="{esc(sentence)}" hidden>Copy sentence</button>'
        )
    shown = snapshot_html if snapshot_html is not None else (esc(snapshot) if snapshot else "")
    snapshot_part = f'<span class="cite-box-snapshot">Snapshot: {shown}</span>' if shown else ""
    return (
        '<aside class="cite-box" aria-label="Cite Benchmark Radar">'
        f'<p class="cite-box-lead">{title}{esc(lead)}</p>'
        '<p class="cite-box-actions">'
        f"{''.join(buttons)}"
        f'<a href="{CITE_PATH}">All citation formats</a>'
        f"{snapshot_part}"
        '<span class="cite-box-status" role="status" aria-live="polite"></span>'
        "</p></aside>"
    )
