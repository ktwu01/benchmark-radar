"""The /start/ page: a first visit's walk through the site (issue #498).

A first-time visitor lands on Today with no explanation of what the other
views are for. This page is the first step of an onboarding process: pick a
language, then one short stop per main view saying what question it answers,
each with a link to try it. It is a page rather than a pop-up over the
dashboard, so the first screen stays the results.

Each view's sentence reuses the wording already published for it: the
README's "Dashboard tour" for Today, the frontier and Trends, and the about
page's directory or the view's own description for the rest. Like /faq/, it
carries English and Chinese in one document behind the header's toggle.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .blog_shell import SiteChrome, chrome_i18n_table, extract_site_chrome, render_page
from .feed import SITE_URL
from .site_about import _write_page
from .site_faq import FAQ_PATH, SUBMIT_URL
from .site_shell import breadcrumb_schema, esc, organization_reference, website_reference

START_PATH = "/start/"
START_TITLE = "Getting started with Benchmark Radar"
START_TITLE_ZH = "Benchmark Radar 新手入门"
START_DESCRIPTION = (
    "A first visit's guide to Benchmark Radar: choose a language, then see what the "
    "Today, Landscape, Saturation, Library, Models and Trends views and the "
    "command-line tool are for."
)

# (path, English name, English text, Chinese name, Chinese text), in the order
# a first visit should meet them. The names are the navigation's labels.
_STOPS: tuple[tuple[str, str, str, str, str], ...] = (
    (
        "/",
        "Today",
        "Every benchmark signal discovered in the past 24 hours, ranked by disclosed "
        "signals, paired with a daily brief citing its primary evidence.",
        "今日",
        "过去 24 小时新发现的 benchmark 信号，按公开指标排序，并附带引用原始证据的每日简报。",
    ),
    (
        "/leaderboard/",
        "Landscape",
        "Compare difficult benchmarks by best reported score, release date, and number "
        "of models evaluated.",
        "全景",
        "综合对比高难度 benchmark 的最高报告分数、发布日期与参与评测的模型数量。",
    ),
    (
        "/saturation/",
        "Saturation",
        "Watch scores on a benchmark climb toward saturation, each with its source, date, "
        "and test conditions.",
        "饱和度",
        "查看某个 benchmark 的分数如何逐步逼近饱和，每个分数都附带来源、日期与测试条件。",
    ),
    (
        "/library/",
        "Library",
        "Browse benchmarks by research direction and save the ones you follow.",
        "Benchmark 库",
        "按研究方向浏览 benchmark，并收藏你关注的条目。",
    ),
    (
        "/models/",
        "Models",
        "Compare AI models' reported benchmark scores side by side, by lab.",
        "模型",
        "按实验室并排对比各 AI 模型报告的 benchmark 分数。",
    ),
    (
        "/trends/",
        "Trends",
        "Track which research directions are producing new benchmarks, comparing the past "
        "30 days against the prior 30-day window alongside a 16-week trend.",
        "趋势",
        "按研究方向对比最近 30 天与前 30 天的新增 benchmark 数量，并呈现 16 周趋势与最新发布。",
    ),
    (
        "/cli/",
        "Command-line tool",
        "Query the whole catalog offline, or let your coding agent do it: install it "
        "with npx skills add ktwu01/benchmark-radar.",
        "命令行工具",
        "离线查询完整目录，也可以交给你的编程助手：用 npx skills add ktwu01/benchmark-radar 安装。",
    ),
)


def _link(href: str, text: str) -> str:
    rel = ' rel="noopener"' if href.startswith("http") else ""
    return f'<a href="{esc(href)}"{rel}>{esc(text)}</a>'


INSTALL = "npx skills add ktwu01/benchmark-radar"


def _code(text: str) -> str:
    """Set the install command, where a step quotes it, as code."""
    return text.replace(INSTALL, f"<code>{INSTALL}</code>")


def _steps(language: str) -> list[tuple[str, str]]:
    """(heading, body as HTML) for each step, in page order."""
    zh = language == "zh"
    if zh:
        steps = [
            (
                "第 1 步：选择语言",
                "页面右上角的 <strong>中</strong>/<strong>EN</strong> 按钮"
                "可以在中文和英文之间切换。"
                "你的选择会被记住，下次访问时自动使用。",
            )
        ]
    else:
        steps = [
            (
                "Step 1: Choose your language",
                "The <strong>中</strong>/<strong>EN</strong> button at the top right switches "
                "the site between English and Chinese. Your choice is remembered for your "
                "next visit.",
            )
        ]
    for number, (path, name, text, name_zh, text_zh) in enumerate(_STOPS, start=2):
        if zh:
            heading = f"第 {number} 步：{name_zh}"
            body = f"{_code(esc(text_zh))} {_link(path, f'打开{name_zh}')}"
        else:
            heading = f"Step {number}: {name}"
            body = f"{_code(esc(text))} {_link(path, f'Open {name}')}"
        steps.append((heading, body))
    if zh:
        steps.append(
            (
                "接下来",
                f"还有疑问可以看{_link(FAQ_PATH, '常见问题')}，"
                f"漏掉的 benchmark 可以通过{_link(SUBMIT_URL, '提交表单')}补录。",
            )
        )
    else:
        steps.append(
            (
                "What next",
                f"The {_link(FAQ_PATH, 'FAQ')} answers common questions, and the "
                f"{_link(SUBMIT_URL, 'submission form')} takes benchmarks the radar missed.",
            )
        )
    return steps


def _language_block(language: str, title: str, lede: str) -> str:
    """One language's guide; the same toggle contract as /faq/ and the blog."""
    zh = language == "zh"
    tag = "h2" if zh else "h1"
    lang = ' lang="zh-Hans"' if zh else ""
    entries = "".join(
        f"<section><h2>{esc(heading)}</h2><p>{body}</p></section>"
        for heading, body in _steps(language)
    )
    return f"""<div data-lang-content="{language}"{lang}{" hidden" if zh else ""}>
<header class="blog-hero">
  <{tag} class="blog-title">{esc(title)}</{tag}>
  <p class="blog-lede">{esc(lede)}</p>
</header>
<div class="blog-prose">{entries}</div>
</div>"""


def start_body() -> str:
    return _language_block(
        "en",
        START_TITLE,
        "New here? Each step below says what one part of the site is for, with a link to try it.",
    ) + _language_block(
        "zh", START_TITLE_ZH, "第一次来？下面每一步介绍网站的一个部分，并附有直接打开的链接。"
    )


def start_page(chrome: SiteChrome, chrome_i18n: dict[str, str]) -> str:
    canonical = SITE_URL + START_PATH
    page = {
        "@context": "https://schema.org",
        "@type": "WebPage",
        "@id": canonical,
        "name": START_TITLE,
        "url": canonical,
        "description": START_DESCRIPTION,
        "inLanguage": ["en", "zh-Hans"],
        "isPartOf": website_reference(),
        "about": organization_reference(),
    }
    return render_page(
        title=START_TITLE,
        description=START_DESCRIPTION,
        canonical=canonical,
        body=start_body(),
        chrome=chrome,
        chrome_i18n=chrome_i18n,
        schemas=(
            page,
            breadcrumb_schema(
                ("Benchmark Radar", f"{SITE_URL}/"),
                ("Getting started", canonical),
                canonical=canonical,
            ),
        ),
    )


def write_start(
    site_dir: Path,
    *,
    dashboard_html: str | None = None,
    app_js: str | None = None,
) -> dict[str, Any]:
    """Write /start/ and report it for the sitemap.

    Written even without a corpus, like /about/ and /faq/, because the footer
    links to it from every page.
    """
    if dashboard_html is None:
        dashboard_html = (site_dir / "index.html").read_text(encoding="utf-8")
    if app_js is None:
        app_js = (site_dir / "assets" / "app.js").read_text(encoding="utf-8")
    chrome = extract_site_chrome(dashboard_html, active_path=START_PATH)
    _write_page(site_dir, START_PATH, start_page(chrome, chrome_i18n_table(chrome, app_js)))
    return {"paths": [START_PATH]}
