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
Like /fusion/ and the blog, it carries English and Chinese in one document,
and the header's language toggle switches between them (#1833).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .blog_shell import SiteChrome, chrome_i18n_table, extract_site_chrome, render_page
from .feed import SITE_URL
from .media import MEDIA_CONTACT
from .site_about import _USED_BY, CITE_PATH, _write_page
from .site_shell import breadcrumb_schema, esc, organization_reference, website_reference
from .site_video import CLI_TUTORIAL, video_embed, video_link_zh, video_schema

FAQ_PATH = "/faq/"
FAQ_TITLE = "Benchmark Radar FAQ"
FAQ_TITLE_ZH = "Benchmark Radar 常见问题"
FAQ_DESCRIPTION = (
    "Answers to common questions about Benchmark Radar: following new AI benchmarks, "
    "drafting a related-work section, citing the project, submitting a benchmark, "
    "and using the data."
)
REPO_URL = "https://github.com/ktwu01/benchmark-radar"
SUBMIT_URL = f"{REPO_URL}/issues/new?template=submit-benchmark.yml"
COAUTHORS_URL = "https://benchmarkcoauthors.com/"
BFE_PAPER = (
    "Benchmarks' First Exam: 13 Levels of AI Benchmarks",
    "https://arxiv.org/abs/2612.02337",
)
RADAR_PAPER = (
    "Benchmark Radar: A Living Database and Search Engine for AI Benchmarks and Evaluation",
    "https://arxiv.org/abs/2609.11115",
)
# The CLI walkthrough runs exactly this question's task, so it sits under it
# in both languages instead of in a block of its own.
FIND_QUESTION = "How do I find benchmarks for a research direction?"
FIND_QUESTION_ZH = "我想找某个研究方向的 benchmark"
VIDEOS = {
    FIND_QUESTION: video_embed(
        CLI_TUTORIAL,
        "Watch: the CLI finds AI4Science benchmarks for a blog post. By Junjie Zhou, "
        "2 min, in Chinese with English subtitles.",
    ),
    FIND_QUESTION_ZH: video_link_zh(
        CLI_TUTORIAL,
        "视频：用命令行工具为一篇博客找到 AI4Science 方向的 benchmark。"
        "周君杰制作，2 分钟，中英文字幕。",
    ),
}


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
            FIND_QUESTION,
            f"Browse the {_link('/library/', 'Library')} by direction, or use the "
            f"{_link('/cli/', 'command-line tool')}: <code>search</code> ranks matching "
            "benchmarks, and <code>watch run --direction</code> follows one direction.",
            "Browse the Library (/library/) by direction, or use the command-line tool "
            "(/cli/): search ranks matching benchmarks, and watch run --direction follows "
            "one direction. Video walkthrough (in Chinese): " + CLI_TUTORIAL.watch_url,
        ),
        (
            "How do I cite Benchmark Radar?",
            f"The {_link(CITE_PATH, 'Publications page')} has BibTeX and APA for the technical "
            "report (arXiv:2609.11115) and companion works. State the snapshot date you used.",
            f"The Publications page ({CITE_PATH}) has BibTeX and APA for the technical report "
            "(arXiv:2609.11115) and companion works. State the snapshot date you used.",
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
            f"Yes. {_link(COAUTHORS_URL, 'Benchmark Coauthors')} is our platform for "
            "promoting benchmark projects: list yours there to find coauthors, task "
            "authors, and reviewers. Open-source benchmarks and evaluation tools can also "
            f"be submitted with the form above. For anything else, write to "
            f"{_link(mail, MEDIA_CONTACT)}.",
            f"Yes. Benchmark Coauthors ({COAUTHORS_URL}) is our platform for promoting "
            "benchmark projects: list yours there to find coauthors, task authors, and "
            "reviewers. Open-source benchmarks and evaluation tools can also be submitted "
            f"with the form above. For anything else, write to {MEDIA_CONTACT}.",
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
        (
            "What is the official Benchmark Radar website?",
            "The official Benchmark Radar is "
            f"{_link(f'{SITE_URL}/', 'benchmark-radar.org')} "
            f"(with {_link('https://benchmarkradar.ai/', 'BenchmarkRadar.ai')} as an "
            "official domain). benchmark-radar.com is not affiliated with this project.",
            "The official Benchmark Radar is benchmark-radar.org "
            "(with BenchmarkRadar.ai as an official domain). "
            "benchmark-radar.com is not affiliated with this project.",
        ),
    ]
    # An answer with no markup is its own plain text.
    return [(q, html, text or html) for q, html, text in items]


# The README's Chinese "FAQ & scope" answers (README.zh-CN.md), in its words.
# The readership sentence has no Chinese copy in the repository, so it is
# translated here from the about page's English one.
_USED_BY_ZH = (
    "OpenAI、Anthropic、Google、Meta、Microsoft、NVIDIA、Amazon、IBM、字节跳动和宇树科技的"
    "研究人员曾浏览或使用它来发现 benchmark 和追踪分数。"
)


def _questions_zh(records: int | None, days: int | None) -> list[tuple[str, str, str]]:
    """The Chinese questions, in the same order as ``_questions``."""
    collected = (
        f"目前已收录 {records:,} 条 benchmark 记录，覆盖 {days:,} 天。"
        if records is not None and days
        else ""
    )
    mail = f"mailto:{MEDIA_CONTACT}"
    items = [
        (
            "我想关注 benchmark 的最新进展",
            f"阅读{_link('/blog/zh/', '中文日报')}或{_link('/blog/', '英文日报')}，"
            "也可以在任意页面底部订阅邮件。" + esc(collected),
            "阅读中文日报（/blog/zh/）或英文日报（/blog/），也可以在任意页面底部订阅邮件。"
            + collected,
        ),
        (
            "我想给新 benchmark 生成 related work 的 LaTeX 章节",
            f"安装{_link('/cli/', '命令行工具')}，用你的主题运行 <code>related-work</code>。"
            "它会生成带引用的 LaTeX 章节，并补上稿件缺少的 BibTeX 条目。",
            "安装命令行工具（/cli/），用你的主题运行 related-work。"
            "它会生成带引用的 LaTeX 章节，并补上稿件缺少的 BibTeX 条目。",
        ),
        (
            FIND_QUESTION_ZH,
            f"在{_link('/library/', 'Library')}按方向浏览，或使用{_link('/cli/', '命令行工具')}："
            "<code>search</code> 对匹配的 benchmark 排序，"
            "<code>watch run --direction</code> 持续跟踪一个方向。",
            "在 Library（/library/）按方向浏览，或使用命令行工具（/cli/）："
            "search 对匹配的 benchmark 排序，watch run --direction 持续跟踪一个方向。",
        ),
        (
            "我想引用 Benchmark Radar",
            f"{_link(CITE_PATH, '论文与引用页面')}提供技术报告（arXiv:2609.11115）"
            "及相关作品的 BibTeX。请注明你使用的快照日期。",
            f"论文与引用页面（{CITE_PATH}）提供技术报告（arXiv:2609.11115）"
            "及相关作品的 BibTeX。请注明你使用的快照日期。",
        ),
        (
            "我想提交或补录我的 benchmark",
            f"在 GitHub 上打开{_link(SUBMIT_URL, 'benchmark 提交表单')}，"
            "radar 漏掉的 benchmark 也可以用它补录。",
            f"在 GitHub 上打开 benchmark 提交表单（{SUBMIT_URL}），"
            "radar 漏掉的 benchmark 也可以用它补录。",
        ),
        (
            "我想宣传我的项目",
            f"我们有一个专门的平台 {_link(COAUTHORS_URL, 'Benchmark Coauthors')}，"
            "你可以在这里提交你的 benchmark 项目，招募合著者、任务作者和审稿人。"
            "开源的 benchmark 和评测工具也可以用上面的表单提交。其他项目请发邮件至 "
            f"{_link(mail, MEDIA_CONTACT)}。",
            f"我们有一个专门的平台 Benchmark Coauthors（{COAUTHORS_URL}），"
            "你可以在这里提交你的 benchmark 项目，招募合著者、任务作者和审稿人。"
            "开源的 benchmark 和评测工具也可以用上面的表单提交。"
            f"其他项目请发邮件至 {MEDIA_CONTACT}。",
        ),
        ("谁在使用 Benchmark Radar？", esc(_USED_BY_ZH), _USED_BY_ZH),
        (
            "我想支持这个项目",
            f"给{_link(REPO_URL, 'GitHub 仓库')}点 star、引用它，并分享给做评测的同行。",
            f"给 GitHub 仓库（{REPO_URL}）点 star、引用它，并分享给做评测的同行。",
        ),
        (
            "有哪些论文介绍这个项目？",
            f"{_link(RADAR_PAPER[1], RADAR_PAPER[0])}，以及 "
            f"{_link(BFE_PAPER[1], BFE_PAPER[0])}。合作请发邮件至 {_link(mail, MEDIA_CONTACT)}。",
            f"{RADAR_PAPER[0]}（{RADAR_PAPER[1]}），以及 {BFE_PAPER[0]}（{BFE_PAPER[1]}）。"
            f"合作请发邮件至 {MEDIA_CONTACT}。",
        ),
        (
            "Benchmark Radar 会对 benchmark 的优劣做主观评分吗？",
            "不会。项目不做质量主观裁定，仅依据公开信号进行排序分流、降低占位仓库权重，"
            "且不删除有效语料记录。",
            "",
        ),
        (
            "为什么不把不同排行榜的分数合并成一个平均分？",
            "不同评测机构的提示词、工具脚手架、采样设置与测试日期各不相同。"
            "分数严格按报告来源分区存放，确保每个数值均可回溯至原始文档。",
            "",
        ),
        ("数据更新频率是多少？", "每日自动从公开来源采集，并执行确定性的目录重建。", ""),
        (
            "数据可以用于商业用途吗？",
            "非商业学术与个人使用在规范引用前提下免费；商业使用、转售、批量再分发与自动抓取"
            f"须获得 Koutian Wu 的书面授权（{_link(mail, MEDIA_CONTACT)}）。",
            "非商业学术与个人使用在规范引用前提下免费；商业使用、转售、批量再分发与自动抓取"
            f"须获得 Koutian Wu 的书面授权（{MEDIA_CONTACT}）。",
        ),
        (
            "Benchmark Radar 的官方网站是什么？",
            f"Benchmark Radar 的官方网站是 {_link(f'{SITE_URL}/', 'benchmark-radar.org')}"
            f"（{_link('https://benchmarkradar.ai/', 'BenchmarkRadar.ai')} 同为官方域名）。"
            "benchmark-radar.com 与本项目无关。",
            "Benchmark Radar 的官方网站是 benchmark-radar.org"
            "（BenchmarkRadar.ai 同为官方域名）。benchmark-radar.com 与本项目无关。",
        ),
    ]
    return [(q, html, text or html) for q, html, text in items]


def _language_block(
    language: str, title: str, lede: str, questions: list[tuple[str, str, str]]
) -> str:
    """One language's FAQ, shown and hidden by the header's language toggle.

    The same contract the blog and /fusion/ use: both languages ship in one
    document, the Chinese block starts hidden, and blog.js swaps them and moves
    the one h1 to whichever title is shown.
    """
    zh = language == "zh"
    tag = "h2" if zh else "h1"
    lang = ' lang="zh-Hans"' if zh else ""
    entries = "".join(
        f"<section><h2>{esc(question)}</h2><p>{answer}</p>{VIDEOS.get(question, '')}</section>"
        for question, answer, _ in questions
    )
    return f"""<div data-lang-content="{language}"{lang}{" hidden" if zh else ""}>
<header class="blog-hero">
  <{tag} class="blog-title">{esc(title)}</{tag}>
  <p class="blog-lede">{esc(lede)}</p>
</header>
<div class="blog-prose">{entries}</div>
</div>"""


def faq_body(records: int | None = None, days: int | None = None) -> str:
    english, chinese = _questions(records, days), _questions_zh(records, days)
    if len(english) != len(chinese):
        raise ValueError("the English and Chinese FAQ must ask the same questions")
    return _language_block(
        "en",
        FAQ_TITLE,
        "Short answers, each linked to the page that does the thing asked about.",
        english,
    ) + _language_block("zh", FAQ_TITLE_ZH, "简短回答，每条都链接到对应的页面。", chinese)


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
        "inLanguage": ["en", "zh-Hans"],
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
            video_schema(CLI_TUTORIAL),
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
