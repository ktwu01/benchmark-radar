"""The /publications/ showcase page, wrapped in the shared site chrome (issue #1928).

Replaces the old floating ``#cite-dialog`` utility modal at ``/cite/`` with a
grounded static page matching ``/talks/``: each publication renders with its
first-page title preview on the left and its venue, authors, citation guidance,
primary links, and one-click BibTeX / APA copy controls on the right.
"""

from __future__ import annotations

from pathlib import Path
from typing import NamedTuple

from .blog_shell import chrome_i18n_table, extract_site_chrome, render_page
from .citation import (
    ARXIV_ID,
    ARXIV_URL,
    PUBLICATION_YEAR,
    TITLE_ARXIV,
    apa_citation,
    bibtex_citation,
)
from .feed import SITE_URL
from .site_seo import PUBLICATIONS_PATH
from .site_shell import breadcrumb_schema, esc, organization_reference, website_reference

PUBLICATIONS_TITLE = "Publications · Benchmark Radar"
PUBLICATIONS_DESCRIPTION = (
    "Papers and open monograph from Benchmark Radar: the living AI benchmark database, "
    "Benchmarks' First Exam, Big Bench Theory, and Understanding AI Benchmarks, "
    "with BibTeX and APA citations."
)
PUBLICATIONS_LEDE = (
    "Papers and open monograph from Benchmark Radar, with primary links and "
    "one-click BibTeX and APA citations."
)

CITE_CFF_URL = "https://github.com/ktwu01/benchmark-radar/blob/main/CITATION.cff"
HF_POTD_RANKING_URL = "https://huggingface.co/papers/date/2026-09-14"
HF_POTD_BADGE_SRC = "/assets/hf-paper-of-the-day.svg"
HF_POTD_BADGE_ALT = "Hugging Face: #1 Paper of the Day, September 14, 2026"

# Highwire citation author order matches CITATION.cff and site/index.html.
RADAR_HIGHWIRE_AUTHORS: tuple[str, ...] = (
    "Wu, Koutian",
    "Zhang, Wenjun",
    "Zhou, Junjie",
    "Han, Pengqian",
    "Bao, Qiming",
    "Shang, Ergan",
    "Wang, Jiayu",
    "Wang, Junkai",
    "Xu, Wanghan",
    "Lu, Songyuanyi",
    "Li, Yixuan",
    "Mizrahi Celekli, Rudy",
    "Ravshanov, Lazizbek",
    "Bian, Yaoliang",
    "Han, Xudong",
    "Khan, Faizan",
    "Yang, Xinmei",
    "Xu, Jiajun",
    "Wu, Chenwei",
    "Chen, Yixiong",
    "Zou, Jiaru",
    "Zhang, Xichong",
    "Gao, Yuan",
    "Liu, Pinxin",
    "Zhang, Jianshu",
    "Lyu, Zhiheng",
    "Yang, Shentao",
    "Yang, Xiyuan",
    "Wu, Zundong",
    "Luo, Tongxu",
    "Jiang, Qi",
    "Zhang, Zongzheng",
    "Shi, Lin",
    "Wu, Yingcheng",
    "Yang, Ling",
)

# The catalogs the score layer reads. LLM Stats asks for credit visible to
# readers with a link back, kept visible directly under the publication cards.
SCORE_SOURCE_LINKS: tuple[tuple[str, str], ...] = (
    ("LLM Stats", "https://llm-stats.com"),
    ("Artificial Analysis", "https://artificialanalysis.ai"),
    ("OpenCompass Hub", "https://hub.opencompass.org.cn"),
    ("Benchmark Saturation", "https://github.com/evaleval/benchmark-saturation"),
    ("Aider", "https://aider.chat/docs/leaderboards/"),
)
CITE_CREDIT_LEAD = "Benchmark score data comes from lab model reports and from"

BFE_ARXIV_ID = "2612.02337"
BFE_ARXIV_URL = f"https://arxiv.org/abs/{BFE_ARXIV_ID}"
BFE_APA = (
    "Wu, K., Shang, E., Xu, J., & Yang, X. (2026). "
    f"Benchmarks' First Exam: 13 levels of AI benchmarks. arXiv:{BFE_ARXIV_ID}. {BFE_ARXIV_URL}"
)
BFE_BIBTEX = """@misc{wu2026benchmarksfirstexam,
      title={Benchmarks' First Exam: 13 Levels of AI Benchmarks},
      author={Koutian Wu and Ergan Shang and Jiajun Xu and Xinmei Yang},
      year={2026},
      eprint={2612.02337},
      archivePrefix={arXiv},
      primaryClass={cs.AI},
      url={https://benchmarkfirstexam.com},
}"""

BOOK_URL = "https://ai-benchmark-book.com/"
BOOK_APA = (
    "Wu, K. (2026). Understanding AI benchmarks: Quantitative analysis, capability taxonomy, "
    f"and evaluation design. {BOOK_URL}"
)
BOOK_BIBTEX = "\n".join(
    (
        "@misc{wu2026understandingaibenchmarks,",
        "      title={Understanding AI Benchmarks: Quantitative Analysis, "
        "Capability Taxonomy, and Evaluation Design},",
        "      author={Koutian Wu},",
        "      year={2026},",
        "      url={https://ai-benchmark-book.com/},",
        "}",
    )
)

BBT_URL = "https://bigbenchtheory.com/"
BBT_PAPER_URL = "https://www.alphaxiv.org/abs/2612.big-bench-theory"
BBT_APA = (
    "Wu, K., Liu, W., Xu, J., Zhang, X., Yang, X., & Li, X. (2026). "
    "Big Bench Theory: An empirical audit of AI benchmarks, Goodhart inversion, "
    f"and what replaces them. {BBT_URL}"
)
BBT_BIBTEX = "\n".join(
    (
        "@misc{wu2026bigbenchtheory,",
        "  title  = {Big Bench Theory: An Empirical Audit of AI Benchmarks, "
        "Goodhart Inversion, and What Replaces Them},",
        "  author = {Wu, Koutian and Liu, Weihao and Xu, Jiajun and Zhang, Xuan "
        "and Yang, Xinmei and Li, Xinye},",
        "  year   = {2026},",
        "  month  = dec,",
        "  note   = {alphaXiv preprint, https://www.alphaxiv.org/abs/2612.big-bench-theory; "
        "project page at https://bigbenchtheory.com},",
        "  url    = {https://bigbenchtheory.com}",
        "}",
    )
)


class Publication(NamedTuple):
    slug: str
    venue: str
    title: str
    authors: str
    note: str
    href: str
    image: str
    image_alt: str
    links: tuple[tuple[str, str], ...]
    bibtex: str
    apa: str
    award_badge: tuple[str, str, str] | None = None


PUBLICATIONS: tuple[Publication, ...] = (
    Publication(
        slug="benchmark-radar-2026",
        venue=f"Technical report · arXiv:{ARXIV_ID} · September 2026",
        title=TITLE_ARXIV,
        authors=(
            "Koutian Wu, Wenjun Zhang, Junjie Zhou, Pengqian Han, Qiming Bao, Ergan Shang, "
            "Jiayu Wang, Junkai Wang, Wanghan Xu, Songyuanyi Lu, Yixuan Li, "
            "Rudy Mizrahi Celekli, Lazizbek Ravshanov, Yaoliang Bian, Xudong Han, Faizan Khan, "
            "Xinmei Yang, Jiajun Xu, Chenwei Wu, Yixiong Chen, Jiaru Zou, Xichong Zhang, "
            "Yuan Gao, Pinxin Liu, Jianshu Zhang, Zhiheng Lyu, Shentao Yang, Xiyuan Yang, "
            "Zundong Wu, Tongxu Luo, Qi Jiang, Zongzheng Zhang, Lin Shi, Yingcheng Wu, "
            "and Ling Yang"
        ),
        note=(
            "Primary citation for Benchmark Radar. Cite this report whenever your paper, "
            "benchmark card, or analysis uses Benchmark Radar data, search, discovery trends, "
            "or reported score histories, and state the snapshot date."
        ),
        href=ARXIV_URL,
        image="/assets/publications/benchmark-radar-2026.jpg",
        image_alt=f"First page of {TITLE_ARXIV}",
        links=(
            ("Paper (arXiv)", ARXIV_URL),
            ("PDF", f"https://arxiv.org/pdf/{ARXIV_ID}"),
            ("Hugging Face Papers", f"https://huggingface.co/papers/{ARXIV_ID}"),
            ("Dataset", "https://huggingface.co/datasets/ktwu01/benchmark-radar"),
            ("CITATION.cff", CITE_CFF_URL),
        ),
        bibtex=bibtex_citation(),
        apa=apa_citation(),
        award_badge=(HF_POTD_RANKING_URL, HF_POTD_BADGE_SRC, HF_POTD_BADGE_ALT),
    ),
    Publication(
        slug="benchmarks-first-exam-2026",
        venue=f"Preprint · arXiv:{BFE_ARXIV_ID} · December 2026",
        title="Benchmarks' First Exam: 13 Levels of AI Benchmarks",
        authors="Koutian Wu, Ergan Shang, Jiajun Xu, and Xinmei Yang",
        note=(
            "Thirteen-level capability taxonomy (L0–L12) across 33,735 Benchmark Radar records "
            "and 121 frontier model cards, separating answer status from task scope. "
            "Cite this paper as well when your work uses the BFE capability levels."
        ),
        href=BFE_ARXIV_URL,
        image="/assets/publications/benchmarks-first-exam-2026.jpg",
        image_alt="First page of Benchmarks' First Exam: 13 Levels of AI Benchmarks",
        links=(
            ("Paper (arXiv)", BFE_ARXIV_URL),
            ("PDF", f"https://arxiv.org/pdf/{BFE_ARXIV_ID}"),
            ("Interactive site", "https://benchmarkfirstexam.com/"),
            ("BFE levels", "/bfe/"),
            ("Code", "https://github.com/ktwu01/benchmark-first-exam"),
        ),
        bibtex=BFE_BIBTEX,
        apa=BFE_APA,
    ),
    Publication(
        slug="big-bench-theory-2026",
        venue="Preprint · alphaXiv · December 2026",
        title=(
            "Big Bench Theory: An Empirical Audit of AI Benchmarks, Goodhart Inversion, "
            "and What Replaces Them"
        ),
        authors="Koutian Wu, Weihao Liu, Jiajun Xu, Xuan Zhang, Xinmei Yang, and Xinye Li",
        note=(
            "Empirical audit across 43,264 Benchmark Radar discovery artifacts, 4,146 catalog "
            "records, and 1,335 GitHub repositories examining benchmark lifecycle survival, "
            "protocol singleton drift, Goodhart inversion, and post-benchmark evaluation design."
        ),
        href=BBT_URL,
        image="/assets/publications/big-bench-theory-2026.jpg",
        image_alt=(
            "First page of Big Bench Theory: An Empirical Audit of AI Benchmarks, "
            "Goodhart Inversion, and What Replaces Them"
        ),
        links=(
            ("Interactive site", BBT_URL),
            ("Paper (alphaXiv)", BBT_PAPER_URL),
            ("Code", "https://github.com/ktwu01/big-bench-theory-website"),
        ),
        bibtex=BBT_BIBTEX,
        apa=BBT_APA,
    ),
    Publication(
        slug="understanding-ai-benchmarks-2026",
        venue="Open monograph · 14 chapters · December 2026",
        title=(
            "Understanding AI Benchmarks: Quantitative Analysis, Capability Taxonomy, "
            "and Evaluation Design"
        ),
        authors="Koutian Wu",
        note=(
            "Fourteen-chapter open quantitative monograph on benchmark construct validity, "
            "the 13-level capability scale, statistical power, saturation half-lives, "
            "contamination, judge calibration, and verifiers."
        ),
        href=BOOK_URL,
        image="/assets/publications/understanding-ai-benchmarks-2026.jpg",
        image_alt=(
            "First page of Understanding AI Benchmarks: Quantitative Analysis, "
            "Capability Taxonomy, and Evaluation Design"
        ),
        links=(
            ("Read online", BOOK_URL),
            ("简体中文", "https://ai-benchmark-book.com/zh-CN/"),
            ("PDF", "https://ai-benchmark-book.com/AI-Benchmark-Book-arXiv.pdf"),
            ("Code & calculators", "https://github.com/ktwu01/ai-benchmark-book"),
        ),
        bibtex=BOOK_BIBTEX,
        apa=BOOK_APA,
    ),
)


def _rel(href: str) -> str:
    return "" if href.startswith("/") else ' rel="noopener"'


def _highwire_head() -> str:
    authors = "\n".join(
        f'<meta name="citation_author" content="{esc(author)}">'
        for author in RADAR_HIGHWIRE_AUTHORS
    )
    return (
        f'<meta name="citation_title" content="{esc(TITLE_ARXIV)}">\n'
        f"{authors}\n"
        f'<meta name="citation_publication_date" content="{esc(PUBLICATION_YEAR)}">\n'
        f'<meta name="citation_arxiv_id" content="{esc(ARXIV_ID)}">\n'
        f'<link rel="cite-as" href="{esc(ARXIV_URL)}">'
    )


def _score_credit_html() -> str:
    links = [
        f'<a href="{esc(url)}" rel="noopener">{esc(name)}</a>' for name, url in SCORE_SOURCE_LINKS
    ]
    joined = f"{', '.join(links[:-1])} and {links[-1]}"
    return f'<p class="publications-note">{esc(CITE_CREDIT_LEAD)} {joined}.</p>'


def _publication_card(pub: Publication) -> str:
    links = "".join(
        f'<a href="{esc(href)}"{_rel(href)}>{esc(label)}</a>' for label, href in pub.links
    )
    award = ""
    if pub.award_badge:
        badge_href, badge_src, badge_alt = pub.award_badge
        award = (
            f'<p class="pub-award"><a href="{esc(badge_href)}" rel="noopener">'
            f'<img src="{esc(badge_src)}" alt="{esc(badge_alt)}" width="360" height="96">'
            "</a></p>"
        )
    bibtex_id = f"{pub.slug}-bibtex"
    apa_id = f"{pub.slug}-apa"
    copy_bibtex = (
        f'<button type="button" class="pub-copy-btn" '
        f'data-pub-copy="{esc(bibtex_id)}" hidden>Copy BibTeX</button>'
    )
    copy_apa = (
        f'<button type="button" class="pub-copy-btn" '
        f'data-pub-copy="{esc(apa_id)}" hidden>Copy APA</button>'
    )
    image = f'<img src="{esc(pub.image)}" alt="{esc(pub.image_alt)}" width="960" height="1242">'
    return f"""<li class="talk publication" id="{esc(pub.slug)}">
  <a href="{esc(pub.href)}"{_rel(pub.href)}>{image}</a>
  <div class="talk-body">
    <div class="talk-venue">{esc(pub.venue)}</div>
    <h2><a href="{esc(pub.href)}"{_rel(pub.href)}>{esc(pub.title)}</a></h2>
    <p class="talk-meta">{esc(pub.authors)}</p>
    <p class="talk-meta talk-when">{esc(pub.note)}</p>
    {award}<div class="talk-links">{links}</div>
    <div class="pub-cite">
      <div class="pub-cite-actions">
        {copy_bibtex}
        {copy_apa}
        <span class="pub-copy-status" role="status" aria-live="polite"></span>
      </div>
      <details class="pub-formats">
        <summary>BibTeX &amp; APA</summary>
        <div class="pub-formats-body">
          <div class="pub-format-block">
            <span class="pub-format-label">BibTeX</span>
            <pre id="{esc(bibtex_id)}"><code>{esc(pub.bibtex)}</code></pre>
          </div>
          <div class="pub-format-block">
            <span class="pub-format-label">APA</span>
            <pre id="{esc(apa_id)}"><code>{esc(pub.apa)}</code></pre>
          </div>
        </div>
      </details>
    </div>
  </div>
</li>"""


def publications_body(publications: tuple[Publication, ...] = PUBLICATIONS) -> str:
    cards = "\n".join(_publication_card(pub) for pub in publications)
    related = (
        '<p class="publications-note">For slide decks, workshop posters, and external coverage, '
        'see <a href="/talks/">Talks</a> and <a href="/media/">Media</a>.</p>'
    )
    return f"""<header class="blog-hero">
  <h1>Publications</h1>
  <p class="blog-lede">{esc(PUBLICATIONS_LEDE)}</p>
</header>
<ul class="talks publications">
{cards}
</ul>
<footer class="publications-footer">
  {_score_credit_html()}
  {related}
</footer>"""


def publications_page(dashboard_html: str, app_js: str) -> str:
    chrome = extract_site_chrome(dashboard_html, active_path=PUBLICATIONS_PATH)
    canonical = SITE_URL + PUBLICATIONS_PATH
    page = {
        "@context": "https://schema.org",
        "@type": "CollectionPage",
        "@id": canonical,
        "name": PUBLICATIONS_TITLE,
        "url": canonical,
        "description": PUBLICATIONS_DESCRIPTION,
        "inLanguage": ["en"],
        "isPartOf": website_reference(),
        "about": organization_reference(),
        "hasPart": [
            {
                "@type": "ScholarlyArticle",
                "name": pub.title,
                "url": pub.href,
                "datePublished": PUBLICATION_YEAR,
            }
            for pub in PUBLICATIONS
        ],
    }
    return render_page(
        title=PUBLICATIONS_TITLE,
        description=PUBLICATIONS_DESCRIPTION,
        canonical=canonical,
        body=publications_body(),
        chrome=chrome,
        chrome_i18n=chrome_i18n_table(chrome, app_js),
        extra_head=_highwire_head(),
        schemas=(
            page,
            breadcrumb_schema(
                ("Benchmark Radar", f"{SITE_URL}/"),
                ("Publications", canonical),
                canonical=canonical,
            ),
        ),
    )


def write_publications(
    site_dir: Path,
    *,
    dashboard_html: str | None = None,
    app_js: str | None = None,
) -> Path:
    """Write site/publications/index.html."""
    if dashboard_html is None:
        dashboard_html = (site_dir / "index.html").read_text(encoding="utf-8")
    if app_js is None:
        app_js = (site_dir / "assets" / "app.js").read_text(encoding="utf-8")
    output = site_dir / PUBLICATIONS_PATH.strip("/") / "index.html"
    output.parent.mkdir(parents=True, exist_ok=True)
    staging = output.with_name("index.html.tmp")
    staging.write_text(publications_page(dashboard_html, app_js), encoding="utf-8")
    staging.replace(output)
    return output
