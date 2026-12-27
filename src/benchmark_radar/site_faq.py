"""The /faq/ page: the questions readers ask about Benchmark Radar (issue #1833).

Each answer points to the page or form that already does the thing asked
about, so the FAQ stays a map of the site rather than a second copy of it.
Answers that restate the README's "FAQ & scope" section use its wording, and
the institutional-readership answer reuses the about page's sentence, so the
three places cannot drift apart.

The record count is the README badge's number (``records_badge``), passed in
by the build, and is left out when no corpus exists yet. No figure is written
into this file, because a hand-typed count is stale the next day.

Like /about/, the page is prose, not a view over the corpus, so it reuses the
blog's chrome extractor and ships its questions as FAQPage structured data.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .blog_shell import SiteChrome, chrome_i18n_table, extract_site_chrome, render_page
from .feed import SITE_URL
from .media import MEDIA_CONTACT
from .site_about import _USED_BY, CITE_PATH, _write_page
from .site_shell import breadcrumb_schema, esc, organization_reference, website_reference

FAQ_PATH = "/faq/"
FAQ_TITLE = "Benchmark Radar FAQ"
FAQ_DESCRIPTION = (
    "Answers to common questions about Benchmark Radar: following new AI benchmarks, "
    "drafting a related-work section, citing the project, submitting a benchmark, "
    "and using the data."
)
REPO_URL = "https://github.com/ktwu01/benchmark-radar"
SUBMIT_URL = f"{REPO_URL}/issues/new?template=submit-benchmark.yml"
BFE_PAPER = (
    "Benchmarks' First Exam: 13 Levels of AI Benchmarks",
    "https://arxiv.org/abs/2612.02337",
)
RADAR_PAPER = (
    "Benchmark Radar: A Living Database and Search Engine for AI Benchmarks and Evaluation",
    "https://arxiv.org/abs/2609.11115",
)


def _link(href: str, text: str) -> str:
    external = href.startswith("http")
    rel = ' rel="noopener"' if external else ""
    return f'<a href="{esc(href)}"{rel}>{esc(text)}</a>'


def _questions(records: int | None, days: int | None) -> list[tuple[str, str, str]]:
    """(question, answer as HTML, answer as plain text) in page order."""
    collected = (
        f" The radar has collected {records:,} benchmark records over {days:,} days."
        if records is not None and days
        else ""
    )
    mail = f"mailto:{MEDIA_CONTACT}"
    items = [
        (
            "How do I follow new benchmarks?",
            "Read the daily brief in "
            f"{_link('/blog/', 'English')} or {_link('/blog/zh/', 'Chinese')}, "
            "or sign up for the email at the bottom of any page." + esc(collected),
            "Read the daily brief in English (/blog/) or Chinese (/blog/zh/), "
            "or sign up for the email at the bottom of any page." + collected,
        ),
        (
            "How do I draft a related-work section for a new benchmark?",
            f"Install the {_link('/cli/', 'command-line tool')} and run "
            "<code>related-work</code> with your topics. It writes a cited LaTeX section "
            "and the BibTeX entries your manuscript is missing.",
            "Install the command-line tool (/cli/) and run related-work with your topics. "
            "It writes a cited LaTeX section and the BibTeX entries your manuscript is missing.",
        ),
        (
            "How do I find benchmarks for a research direction?",
            f"Browse the {_link('/library/', 'Library')} by direction, or use the "
            f"{_link('/cli/', 'command-line tool')}: <code>search</code> ranks matching "
            "benchmarks, and <code>watch run --direction</code> follows one direction.",
            "Browse the Library (/library/) by direction, or use the command-line tool "
            "(/cli/): search ranks matching benchmarks, and watch run --direction follows "
            "one direction.",
        ),
        (
            "How do I cite Benchmark Radar?",
            f"The {_link(CITE_PATH, 'Cite page')} has BibTeX for the technical report "
            "(arXiv:2609.11115). State the snapshot date you used.",
            "The Cite page (/cite/) has BibTeX for the technical report (arXiv:2609.11115). "
            "State the snapshot date you used.",
        ),
        (
            "How do I add my benchmark?",
            f"Open the {_link(SUBMIT_URL, 'benchmark submission form')} on GitHub. It also "
            "takes benchmarks the radar missed.",
            f"Open the benchmark submission form on GitHub ({SUBMIT_URL}). It also takes "
            "benchmarks the radar missed.",
        ),
        (
            "Can I promote my project here?",
            "Open-source benchmarks and evaluation tools can be submitted with the same "
            f"form. For anything else, write to {_link(mail, MEDIA_CONTACT)}.",
            "Open-source benchmarks and evaluation tools can be submitted with the same "
            f"form. For anything else, write to {MEDIA_CONTACT}.",
        ),
        ("Who uses Benchmark Radar?", esc(_USED_BY), _USED_BY),
        (
            "How can I support the project?",
            f"Star the {_link(REPO_URL, 'repository on GitHub')}, cite it, and share it "
            "with people who work on evaluation.",
            f"Star the repository on GitHub ({REPO_URL}), cite it, and share it with people "
            "who work on evaluation.",
        ),
        (
            "Which papers describe the project?",
            f"{_link(RADAR_PAPER[1], RADAR_PAPER[0])}, and "
            f"{_link(BFE_PAPER[1], BFE_PAPER[0])}. For a collaboration, write to "
            f"{_link(mail, MEDIA_CONTACT)}.",
            f"{RADAR_PAPER[0]} ({RADAR_PAPER[1]}), and {BFE_PAPER[0]} ({BFE_PAPER[1]}). "
            f"For a collaboration, write to {MEDIA_CONTACT}.",
        ),
        # The README's "FAQ & scope" answers, in its words.
        (
            "Does Benchmark Radar judge benchmark quality?",
            "No. The project makes no editorial judgement about a benchmark's merit. It "
            "triages by disclosed signals, demotes placeholder repositories, and never "
            "deletes valid corpus records.",
            "",
        ),
        (
            "Why are scores from different leaderboards not merged into one average?",
            "Different evaluation providers run under different prompts, tool scaffolds, "
            "sampling temperatures, and dates. Scores remain partitioned by their reporting "
            "source so every number stays auditable against its primary document.",
            "",
        ),
        (
            "How often is the corpus updated?",
            "Daily via automated public-source collection and deterministic catalog rebuilds.",
            "",
        ),
        (
            "Can I use the data commercially?",
            "Non-commercial academic and personal use is free with citation. Commercial use, "
            "resale, bulk redistribution, and automated scraping require a written license "
            f"from Koutian Wu ({_link(mail, MEDIA_CONTACT)}).",
            "Non-commercial academic and personal use is free with citation. Commercial use, "
            "resale, bulk redistribution, and automated scraping require a written license "
            f"from Koutian Wu ({MEDIA_CONTACT}).",
        ),
    ]
    # An answer with no markup is its own plain text.
    return [(q, html, text or html) for q, html, text in items]


def faq_body(records: int | None = None, days: int | None = None) -> str:
    entries = "".join(
        f"<section><h2>{esc(question)}</h2><p>{answer}</p></section>"
        for question, answer, _ in _questions(records, days)
    )
    return f"""<header class="blog-hero">
  <h1>{esc(FAQ_TITLE)}</h1>
  <p class="blog-lede">Short answers, each linked to the page that does the thing asked about.</p>
</header>
<div class="blog-prose">{entries}</div>"""


def faq_page(
    chrome: SiteChrome,
    chrome_i18n: dict[str, str],
    records: int | None = None,
    days: int | None = None,
) -> str:
    canonical = SITE_URL + FAQ_PATH
    faq = {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "@id": canonical,
        "name": FAQ_TITLE,
        "url": canonical,
        "description": FAQ_DESCRIPTION,
        "inLanguage": ["en"],
        "isPartOf": website_reference(),
        "about": organization_reference(),
        "mainEntity": [
            {
                "@type": "Question",
                "name": question,
                "acceptedAnswer": {"@type": "Answer", "text": text},
            }
            for question, _, text in _questions(records, days)
        ],
    }
    return render_page(
        title=FAQ_TITLE,
        description=FAQ_DESCRIPTION,
        canonical=canonical,
        body=faq_body(records, days),
        chrome=chrome,
        chrome_i18n=chrome_i18n,
        schemas=(
            faq,
            breadcrumb_schema(
                ("Benchmark Radar", f"{SITE_URL}/"),
                ("FAQ", canonical),
                canonical=canonical,
            ),
        ),
    )


def write_faq(
    site_dir: Path,
    *,
    records: int | None = None,
    days: int | None = None,
    dashboard_html: str | None = None,
    app_js: str | None = None,
) -> dict[str, Any]:
    """Write /faq/ and report it for the sitemap.

    Written even without a corpus, like /about/, because the footer links to it
    from every page; only the record-count sentence needs the corpus.
    """
    if dashboard_html is None:
        dashboard_html = (site_dir / "index.html").read_text(encoding="utf-8")
    if app_js is None:
        app_js = (site_dir / "assets" / "app.js").read_text(encoding="utf-8")
    chrome = extract_site_chrome(dashboard_html, active_path=FAQ_PATH)
    _write_page(
        site_dir,
        FAQ_PATH,
        faq_page(chrome, chrome_i18n_table(chrome, app_js), records, days),
    )
    return {"paths": [FAQ_PATH]}
