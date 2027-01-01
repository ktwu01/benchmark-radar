#!/usr/bin/env python3
"""Build 16:9, 3:1, and 3:4 Benchmark Radar social media one-pager HTML cards.

Reads committed project assets directly from the repository:
- ``site/icon.svg`` (masthead radar mark)
- ``site/assets/hf-paper-of-the-day.svg`` (Hugging Face #1 Paper of the Day badge)
- ``assets/contributors.svg`` (human GitHub contributor avatars, excluding bots)
- ``assets/researchers-logos/`` (official researcher institution wordmarks & crests)

Usage:
    python scripts/build_social_cards.py --html-dir out/social-html
"""

from __future__ import annotations

import argparse
import base64
import mimetypes
import re
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
LOGO_DIR = REPO_ROOT / "assets" / "researchers-logos"
CONTRIBUTORS_SVG = REPO_ROOT / "assets" / "contributors.svg"
ICON_SVG = REPO_ROOT / "site" / "icon.svg"
HF_BADGE_SVG = REPO_ROOT / "site" / "assets" / "hf-paper-of-the-day.svg"

EXCLUDED_BOT_LOGINS = frozenset({"claude", "github-actions[bot]", "dependabot[bot]"})


@dataclass(frozen=True)
class SocialMetrics:
    records: str = "83,800+"
    sources: str = "42"
    stars: str = "500+"
    community: str = "350+"
    media_views: str = "100k+"
    media_mentions: str = "17+"
    commits: str = "3,600+"
    prs: str = "970+"
    forks: str = "80+"
    publications: str = "4"
    talks: str = "4"
    institutions_total: int = 62


# Optical height multipliers matching scripts/build_researchers_svg.py proportions.
LOGO_SCALE: dict[str, float] = {
    "openai.svg": 1.0,
    "anthropic.svg": 0.78,
    "google.svg": 1.02,
    "microsoft.svg": 0.96,
    "meta.svg": 0.92,
    "nvidia.svg": 1.05,
    "amazon.svg": 0.96,
    "ibm.svg": 0.88,
    "cohere-labs.svg": 0.84,
    "mit.svg": 0.86,
    "harvard.svg": 1.24,
    "cmu.svg": 0.92,
    "berkeley.svg": 0.98,
    "umich.svg": 0.92,
    "nus.svg": 1.05,
    "tsinghua.svg": 1.25,
    "bytedance.svg": 0.92,
    "qwen.svg": 0.98,
    "tesla.svg": 0.68,
    "alibaba.svg": 0.74,
    "pku.svg": 1.32,
    "sjtu.png": 1.32,
    "ustc.svg": 1.32,
}

FEATURED_LOGOS_COMPACT: tuple[tuple[str, str], ...] = (
    ("OpenAI", "openai.svg"),
    ("Anthropic", "anthropic.svg"),
    ("Google", "google.svg"),
    ("Microsoft", "microsoft.svg"),
    ("Meta", "meta.svg"),
    ("NVIDIA", "nvidia.svg"),
    ("Amazon", "amazon.svg"),
    ("IBM", "ibm.svg"),
    ("Cohere Labs", "cohere-labs.svg"),
    ("MIT", "mit.svg"),
    ("Harvard", "harvard.svg"),
    ("CMU", "cmu.svg"),
    ("UC Berkeley", "berkeley.svg"),
    ("Tsinghua", "tsinghua.svg"),
    ("ByteDance", "bytedance.svg"),
    ("Qwen", "qwen.svg"),
)

FEATURED_LOGOS_POSTER: tuple[tuple[str, str], ...] = FEATURED_LOGOS_COMPACT + (
    ("Tesla", "tesla.svg"),
    ("LlamaIndex", "llamaindex.svg"),
    ("Yale", "yale.svg"),
    ("UCLA", "ucla.svg"),
    ("Michigan", "umich.svg"),
    ("NUS", "nus.svg"),
    ("KAIST", "kaist.svg"),
    ("Alibaba", "alibaba.svg"),
    ("Tencent", "tencent.svg"),
    ("PKU", "pku.svg"),
    ("USTC", "ustc.svg"),
)

SHARED_FONTS = """
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;500;600;700\
&family=JetBrains+Mono:wght@500;600;700&display=swap" rel="stylesheet">
"""

RADAR_BG_SVG = """
<svg class="radar-watermark" viewBox="0 0 600 600" fill="none"
  xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
  <circle cx="480" cy="110" r="110" stroke="#142120" stroke-opacity="0.055" stroke-width="1.5"/>
  <circle cx="480" cy="110" r="200" stroke="#142120" stroke-opacity="0.045" stroke-width="1.5"/>
  <circle cx="480" cy="110" r="300" stroke="#142120" stroke-opacity="0.035" stroke-width="1.5"/>
  <circle cx="480" cy="110" r="410" stroke="#142120" stroke-opacity="0.025" stroke-width="1.5"/>
  <line x1="480" y1="-260" x2="480" y2="520"
    stroke="#142120" stroke-opacity="0.04" stroke-width="1"/>
  <line x1="80" y1="110" x2="880" y2="110"
    stroke="#142120" stroke-opacity="0.04" stroke-width="1"/>
  <path d="M480 -90 A200 200 0 0 1 680 110" stroke="#dc633f" stroke-opacity="0.18"
    stroke-width="4" stroke-linecap="round" transform="rotate(28 480 110)"/>
</svg>
"""


def data_uri(path: Path) -> str:
    mime, _ = mimetypes.guess_type(path.name)
    if path.suffix.lower() == ".svg":
        mime = "image/svg+xml"
    elif not mime:
        mime = "application/octet-stream"
    b64 = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{b64}"


def extract_human_avatars(svg_path: Path = CONTRIBUTORS_SVG) -> list[tuple[str, str]]:
    """Extract (login, data_uri) for human contributors from assets/contributors.svg."""
    text = svg_path.read_text(encoding="utf-8")
    pattern = re.compile(
        r'<a\b[^>]*\bid="([^"]+)"[^>]*>\s*<image\b[^>]*\bxlink:href="([^"]+)"',
        re.S,
    )
    avatars: list[tuple[str, str]] = []
    for login, href in pattern.findall(text):
        lowered = login.lower()
        if lowered in EXCLUDED_BOT_LOGINS or lowered.endswith("[bot]"):
            continue
        avatars.append((login, href))
    return avatars


def render_logos(items: tuple[tuple[str, str], ...], base_h: int) -> str:
    parts = []
    for label, fname in items:
        scale = LOGO_SCALE.get(fname, 0.92)
        h = round(base_h * scale, 1)
        uri = data_uri(LOGO_DIR / fname)
        parts.append(
            f'<span class="inst-logo" title="{label}">'
            f'<img src="{uri}" alt="{label}" style="height:{h}px"></span>'
        )
    return "".join(parts)


def render_avatars(avatars: list[tuple[str, str]], size: int) -> str:
    return "".join(
        f'<img class="avatar" src="{uri}" alt="{login}" style="width:{size}px;height:{size}px">'
        for login, uri in avatars
    )


def build_16x9(
    icon_uri: str,
    hf_uri: str,
    avatars: list[tuple[str, str]],
    metrics: SocialMetrics,
) -> str:
    """1200x675 X / LinkedIn post card."""
    n_contrib = len(avatars)
    more_inst = max(0, metrics.institutions_total - len(FEATURED_LOGOS_COMPACT))
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
{SHARED_FONTS}
<style>
  :root {{
    --paper: #f4f0e6;
    --card: #ffffff;
    --ink: #142120;
    --muted: #52615f;
    --accent: #dc633f;
    --teal: #1d6b66;
    --line: rgba(20, 33, 32, 0.11);
  }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: 1200px;
    height: 675px;
    overflow: hidden;
    background: var(--paper);
    color: var(--ink);
    font-family: 'IBM Plex Sans', -apple-system, BlinkMacSystemFont, sans-serif;
    -webkit-font-smoothing: antialiased;
  }}
  .canvas {{
    position: relative;
    width: 1200px;
    height: 675px;
    padding: 34px 42px 30px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    background:
      radial-gradient(circle at 88% 12%, rgba(220, 99, 63, 0.08), transparent 42%),
      radial-gradient(circle at 12% 90%, rgba(29, 107, 102, 0.07), transparent 46%),
      var(--paper);
  }}
  .radar-watermark {{
    position: absolute;
    top: 0;
    right: 0;
    width: 560px;
    height: 560px;
    pointer-events: none;
  }}
  .header {{
    position: relative;
    z-index: 2;
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 24px;
  }}
  .brand-col {{
    display: flex;
    flex-direction: column;
    gap: 8px;
    max-width: 810px;
  }}
  .brand-row {{
    display: flex;
    align-items: center;
    gap: 13px;
  }}
  .brand-icon {{
    width: 42px;
    height: 42px;
    flex-shrink: 0;
  }}
  .brand-name {{
    font-size: 33px;
    font-weight: 700;
    letter-spacing: -0.025em;
    line-height: 1.05;
    color: var(--ink);
  }}
  .domain-pill {{
    font-family: 'JetBrains Mono', monospace;
    font-size: 13px;
    font-weight: 600;
    color: var(--teal);
    background: rgba(29, 107, 102, 0.10);
    border: 1px solid rgba(29, 107, 102, 0.24);
    padding: 4px 11px;
    border-radius: 999px;
    margin-left: 4px;
    white-space: nowrap;
  }}
  .tagline {{
    font-size: 18px;
    font-weight: 400;
    color: var(--muted);
    line-height: 1.38;
  }}
  .tagline strong {{
    color: var(--ink);
    font-weight: 600;
  }}
  .hf-badge {{
    height: 68px;
    width: auto;
    flex-shrink: 0;
    filter: drop-shadow(0 6px 14px rgba(128, 86, 25, 0.10));
  }}
  .metrics-section {{
    position: relative;
    z-index: 2;
    display: flex;
    flex-direction: column;
    gap: 11px;
  }}
  .hero-stats {{
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 12px;
  }}
  .stat-card {{
    background: var(--card);
    border: 1px solid var(--line);
    border-radius: 13px;
    padding: 14px 18px 13px;
    box-shadow: 0 8px 20px -14px rgba(20, 33, 32, 0.18);
    display: flex;
    flex-direction: column;
    gap: 3px;
  }}
  .stat-card.highlight {{
    border-top: 3px solid var(--accent);
    padding-top: 12px;
  }}
  .stat-card.teal-top {{
    border-top: 3px solid var(--teal);
    padding-top: 12px;
  }}
  .stat-num {{
    font-family: 'IBM Plex Sans', sans-serif;
    font-size: 34px;
    font-weight: 700;
    letter-spacing: -0.03em;
    line-height: 1.05;
    color: var(--ink);
  }}
  .stat-label {{
    font-size: 13.5px;
    font-weight: 500;
    color: var(--muted);
  }}
  .sub-stats {{
    display: grid;
    grid-template-columns: 0.92fr 0.96fr 0.76fr 1.28fr 1.24fr;
    gap: 11px;
  }}
  .sub-card {{
    background: rgba(255, 255, 255, 0.78);
    border: 1px solid var(--line);
    border-radius: 11px;
    padding: 10px 15px;
    display: flex;
    align-items: baseline;
    gap: 9px;
  }}
  .sub-num {{
    font-size: 23px;
    font-weight: 700;
    letter-spacing: -0.025em;
    color: var(--ink);
    line-height: 1.1;
  }}
  .sub-meta {{
    display: flex;
    flex-direction: column;
  }}
  .sub-label {{
    font-size: 13px;
    font-weight: 500;
    color: var(--muted);
    line-height: 1.2;
  }}
  .sub-note {{
    font-size: 11px;
    color: #6b7a78;
    line-height: 1.25;
    margin-top: 1px;
  }}
  .social-proof {{
    position: relative;
    z-index: 2;
    display: grid;
    grid-template-columns: 1.02fr 1.18fr;
    gap: 14px;
  }}
  .proof-panel {{
    background: var(--card);
    border: 1px solid var(--line);
    border-radius: 14px;
    padding: 14px 18px 15px;
    box-shadow: 0 10px 24px -16px rgba(20, 33, 32, 0.18);
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    gap: 10px;
  }}
  .panel-head {{
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: 8px;
  }}
  .panel-title {{
    font-size: 13.5px;
    font-weight: 500;
    color: var(--muted);
  }}
  .panel-title strong {{
    color: var(--ink);
    font-weight: 700;
    font-size: 15px;
  }}
  .panel-sub {{
    font-family: 'JetBrains Mono', monospace;
    font-size: 11.5px;
    color: var(--muted);
  }}
  .avatars-grid {{
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    align-items: center;
  }}
  .avatar {{
    border-radius: 50%;
    object-fit: cover;
    border: 1.5px solid #e7e2d6;
    background: #f4f0e6;
    display: block;
  }}
  .logos-wrap {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 11px 16px;
  }}
  .inst-logo {{
    display: inline-flex;
    align-items: center;
    justify-content: center;
  }}
  .inst-logo img {{
    display: block;
    width: auto;
    max-width: 88px;
    object-fit: contain;
  }}
  .more-chip {{
    font-family: 'JetBrains Mono', monospace;
    font-size: 11.5px;
    font-weight: 600;
    color: var(--muted);
    background: var(--paper);
    border: 1px solid var(--line);
    padding: 3px 9px;
    border-radius: 999px;
  }}
</style>
</head>
<body>
  <div class="canvas">
    {RADAR_BG_SVG}
    <header class="header">
      <div class="brand-col">
        <div class="brand-row">
          <img class="brand-icon" src="{icon_uri}" alt="BenchmarkRadar.AI">
          <h1 class="brand-name">BenchmarkRadar.AI</h1>
          <span class="domain-pill">https://github.com/ktwu01/benchmark-radar</span>
        </div>
        <p class="tagline">
          The open living database &amp; search engine for AI benchmarks:
          <strong>{metrics.records}</strong> records tracked daily across
          <strong>{metrics.sources}</strong> public sources
        </p>
      </div>
      <img class="hf-badge" src="{hf_uri}" alt="Hugging Face #1 Paper of the Day">
    </header>
    <section class="metrics-section">
      <div class="hero-stats">
        <div class="stat-card highlight">
          <div class="stat-num">{metrics.stars}</div>
          <div class="stat-label">GitHub stars</div>
        </div>
        <div class="stat-card highlight">
          <div class="stat-num">{metrics.community}</div>
          <div class="stat-label">Community members</div>
        </div>
        <div class="stat-card teal-top">
          <div class="stat-num">{metrics.media_views}</div>
          <div class="stat-label">Media &amp; post views</div>
        </div>
        <div class="stat-card teal-top">
          <div class="stat-num">{metrics.media_mentions}</div>
          <div class="stat-label">Media mentions</div>
        </div>
      </div>
      <div class="sub-stats">
        <div class="sub-card">
          <span class="sub-num">{metrics.commits}</span>
          <div class="sub-meta"><span class="sub-label">Commits</span></div>
        </div>
        <div class="sub-card">
          <span class="sub-num">{metrics.prs}</span>
          <div class="sub-meta"><span class="sub-label">Pull requests</span></div>
        </div>
        <div class="sub-card">
          <span class="sub-num">{metrics.forks}</span>
          <div class="sub-meta"><span class="sub-label">Forks</span></div>
        </div>
        <div class="sub-card">
          <span class="sub-num">{metrics.publications}</span>
          <div class="sub-meta">
            <span class="sub-label">Publications</span>
            <span class="sub-note">Radar · BFE · Big Bench Theory · Book</span>
          </div>
        </div>
        <div class="sub-card">
          <span class="sub-num">{metrics.talks}</span>
          <div class="sub-meta">
            <span class="sub-label">Talks</span>
            <span class="sub-note">NeurIPS '26 · Cohere · EZ · CLI</span>
          </div>
        </div>
      </div>
    </section>
    <section class="social-proof">
      <div class="proof-panel">
        <div class="panel-head">
          <div class="panel-title"><strong>{n_contrib}</strong> GitHub contributors</div>
          <div class="panel-sub">Open-source collaboration</div>
        </div>
        <div class="avatars-grid">
          {render_avatars(avatars, 33)}
        </div>
      </div>
      <div class="proof-panel">
        <div class="panel-head">
          <div class="panel-title">
            Viewed or used by researchers at <strong>60+</strong> institutions
          </div>
          <div class="panel-sub">arXiv:2609.11115</div>
        </div>
        <div class="logos-wrap">
          {render_logos(FEATURED_LOGOS_COMPACT, 19)}
          <span class="more-chip">+{more_inst} more</span>
        </div>
      </div>
    </section>
  </div>
</body>
</html>
"""


def build_3x1(
    icon_uri: str,
    hf_uri: str,
    avatars: list[tuple[str, str]],
    metrics: SocialMetrics,
) -> str:
    """1500x500 X / LinkedIn header banner (with bottom-left profile-avatar safe zone)."""
    n_contrib = len(avatars)
    more_inst = max(0, metrics.institutions_total - len(FEATURED_LOGOS_COMPACT))
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
{SHARED_FONTS}
<style>
  :root {{
    --paper: #f4f0e6;
    --card: #ffffff;
    --ink: #142120;
    --muted: #52615f;
    --accent: #dc633f;
    --teal: #1d6b66;
    --line: rgba(20, 33, 32, 0.11);
  }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: 1500px;
    height: 500px;
    overflow: hidden;
    background: var(--paper);
    color: var(--ink);
    font-family: 'IBM Plex Sans', -apple-system, BlinkMacSystemFont, sans-serif;
    -webkit-font-smoothing: antialiased;
  }}
  .canvas {{
    position: relative;
    width: 1500px;
    height: 500px;
    padding: 30px 44px;
    display: grid;
    grid-template-columns: 1.08fr 0.92fr;
    gap: 24px;
    align-items: stretch;
    background:
      radial-gradient(circle at 92% 14%, rgba(220, 99, 63, 0.08), transparent 40%),
      radial-gradient(circle at 8% 88%, rgba(29, 107, 102, 0.07), transparent 44%),
      var(--paper);
  }}
  .radar-watermark {{
    position: absolute;
    top: -40px;
    right: -20px;
    width: 520px;
    height: 520px;
    pointer-events: none;
  }}
  .left-col {{
    position: relative;
    z-index: 2;
    display: flex;
    flex-direction: column;
    justify-content: flex-start;
    gap: 18px;
  }}
  .brand-head {{
    display: flex;
    flex-direction: column;
    gap: 7px;
  }}
  .brand-row {{
    display: flex;
    align-items: center;
    gap: 12px;
  }}
  .brand-icon {{
    width: 40px;
    height: 40px;
  }}
  .brand-name {{
    font-size: 32px;
    font-weight: 700;
    letter-spacing: -0.025em;
    color: var(--ink);
  }}
  .domain-pill {{
    font-family: 'JetBrains Mono', monospace;
    font-size: 12px;
    font-weight: 600;
    color: var(--teal);
    background: rgba(29, 107, 102, 0.10);
    border: 1px solid rgba(29, 107, 102, 0.24);
    padding: 4px 10px;
    border-radius: 999px;
    white-space: nowrap;
  }}
  .tagline {{
    font-size: 16.5px;
    color: var(--muted);
    line-height: 1.35;
  }}
  .tagline strong {{
    color: var(--ink);
    font-weight: 600;
  }}
  .stats-block {{
    display: flex;
    flex-direction: column;
    gap: 10px;
  }}
  .primary-row {{
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 10px;
  }}
  .p-card {{
    background: var(--card);
    border: 1px solid var(--line);
    border-top: 3px solid var(--accent);
    border-radius: 12px;
    padding: 11px 14px;
    box-shadow: 0 6px 18px -12px rgba(20, 33, 32, 0.16);
  }}
  .p-card.teal {{
    border-top-color: var(--teal);
  }}
  .p-num {{
    font-size: 30px;
    font-weight: 700;
    letter-spacing: -0.03em;
    line-height: 1.05;
    color: var(--ink);
  }}
  .p-lbl {{
    font-size: 12.5px;
    font-weight: 500;
    color: var(--muted);
    margin-top: 2px;
  }}
  .secondary-row {{
    display: grid;
    grid-template-columns: repeat(5, 1fr);
    gap: 9px;
  }}
  .s-card {{
    background: rgba(255, 255, 255, 0.8);
    border: 1px solid var(--line);
    border-radius: 10px;
    padding: 9px 12px;
  }}
  .s-num {{
    font-size: 21px;
    font-weight: 700;
    letter-spacing: -0.02em;
    color: var(--ink);
    line-height: 1.1;
  }}
  .s-lbl {{
    font-size: 12px;
    font-weight: 500;
    color: var(--muted);
    margin-top: 1px;
  }}
  .footer-strip {{
    display: flex;
    align-items: center;
    justify-content: flex-end;
    gap: 12px;
    font-family: 'JetBrains Mono', monospace;
    font-size: 12px;
    color: var(--muted);
    margin-top: auto;
  }}
  .footer-strip span {{
    background: #142120;
    color: #5fd0c2;
    border-radius: 9px;
    padding: 7px 13px;
    font-weight: 600;
  }}
  .footer-strip span.gh-link {{
    background: rgba(255, 255, 255, 0.82);
    color: var(--ink);
    border: 1px solid var(--line);
    font-weight: 500;
  }}
  .right-col {{
    position: relative;
    z-index: 2;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    gap: 12px;
  }}
  .top-right-bar {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    background: var(--card);
    border: 1px solid var(--line);
    border-radius: 13px;
    padding: 10px 16px;
    box-shadow: 0 6px 18px -12px rgba(20, 33, 32, 0.16);
  }}
  .pubs-callout {{
    display: flex;
    flex-direction: column;
    gap: 3px;
  }}
  .pubs-callout-title {{
    font-size: 13px;
    font-weight: 600;
    color: var(--ink);
  }}
  .pubs-callout-list {{
    font-size: 12px;
    color: var(--muted);
  }}
  .hf-badge {{
    height: 58px;
    width: auto;
  }}
  .proof-box {{
    background: var(--card);
    border: 1px solid var(--line);
    border-radius: 13px;
    padding: 12px 16px;
    box-shadow: 0 6px 18px -12px rgba(20, 33, 32, 0.16);
    display: flex;
    flex-direction: column;
    gap: 8px;
  }}
  .box-head {{
    display: flex;
    align-items: baseline;
    justify-content: space-between;
  }}
  .box-title {{
    font-size: 13px;
    color: var(--muted);
    font-weight: 500;
  }}
  .box-title strong {{
    color: var(--ink);
    font-weight: 700;
    font-size: 14.5px;
  }}
  .box-mono {{
    font-family: 'JetBrains Mono', monospace;
    font-size: 11px;
    color: var(--muted);
  }}
  .avatars-grid {{
    display: flex;
    flex-wrap: wrap;
    gap: 5.5px;
  }}
  .avatar {{
    border-radius: 50%;
    object-fit: cover;
    border: 1.5px solid #e7e2d6;
    display: block;
  }}
  .logos-wrap {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 10px 15px;
  }}
  .inst-logo {{
    display: inline-flex;
    align-items: center;
  }}
  .inst-logo img {{
    display: block;
    width: auto;
    max-width: 84px;
    object-fit: contain;
  }}
  .more-chip {{
    font-family: 'JetBrains Mono', monospace;
    font-size: 11px;
    font-weight: 600;
    color: var(--muted);
    background: var(--paper);
    border: 1px solid var(--line);
    padding: 3px 8px;
    border-radius: 999px;
  }}
</style>
</head>
<body>
  <div class="canvas">
    {RADAR_BG_SVG}
    <div class="left-col">
      <div class="brand-head">
        <div class="brand-row">
          <img class="brand-icon" src="{icon_uri}" alt="BenchmarkRadar.AI">
          <h1 class="brand-name">BenchmarkRadar.AI</h1>
          <span class="domain-pill">https://github.com/ktwu01/benchmark-radar</span>
        </div>
        <p class="tagline">
          The open living database &amp; search engine for AI benchmarks:
          <strong>{metrics.records}</strong> records tracked daily across
          <strong>{metrics.sources}</strong> public sources
        </p>
      </div>
      <div class="stats-block">
        <div class="primary-row">
          <div class="p-card">
            <div class="p-num">{metrics.stars}</div>
            <div class="p-lbl">GitHub stars</div>
          </div>
          <div class="p-card">
            <div class="p-num">{metrics.community}</div>
            <div class="p-lbl">Community</div>
          </div>
          <div class="p-card teal">
            <div class="p-num">{metrics.media_views}</div>
            <div class="p-lbl">Media views</div>
          </div>
          <div class="p-card teal">
            <div class="p-num">{metrics.media_mentions}</div>
            <div class="p-lbl">Media mentions</div>
          </div>
        </div>
        <div class="secondary-row">
          <div class="s-card">
            <div class="s-num">{metrics.commits}</div>
            <div class="s-lbl">Commits</div>
          </div>
          <div class="s-card">
            <div class="s-num">{metrics.prs}</div>
            <div class="s-lbl">Pull requests</div>
          </div>
          <div class="s-card">
            <div class="s-num">{metrics.forks}</div>
            <div class="s-lbl">Forks</div>
          </div>
          <div class="s-card">
            <div class="s-num">{metrics.publications}</div>
            <div class="s-lbl">Publications</div>
          </div>
          <div class="s-card">
            <div class="s-num">{metrics.talks}</div>
            <div class="s-lbl">Talks</div>
          </div>
        </div>
      </div>
      <div class="footer-strip">
        <span>$ npx skills add ktwu01/benchmark-radar</span>
        <span class="gh-link">https://BenchmarkRadar.AI</span>
      </div>
    </div>
    <div class="right-col">
      <div class="top-right-bar">
        <div class="pubs-callout">
          <div class="pubs-callout-title">Open Evaluation Ecosystem</div>
          <div class="pubs-callout-list">
            Radar · Benchmarks' First Exam · Big Bench Theory · Bench Book
          </div>
        </div>
        <img class="hf-badge" src="{hf_uri}" alt="Hugging Face #1 Paper of the Day">
      </div>
      <div class="proof-box">
        <div class="box-head">
          <div class="box-title">
            <strong>{n_contrib}</strong> Open-source contributors on GitHub
          </div>
          <div class="box-mono">arXiv:2609.11115</div>
        </div>
        <div class="avatars-grid">
          {render_avatars(avatars, 28)}
        </div>
      </div>
      <div class="proof-box">
        <div class="box-head">
          <div class="box-title">
            Viewed or used by researchers at <strong>60+</strong> institutions
          </div>
          <div class="box-mono">BenchmarkRadar.AI/media</div>
        </div>
        <div class="logos-wrap">
          {render_logos(FEATURED_LOGOS_COMPACT, 16)}
          <span class="more-chip">+{more_inst} more</span>
        </div>
      </div>
    </div>
  </div>
</body>
</html>
"""


def build_3x4(
    icon_uri: str,
    hf_uri: str,
    avatars: list[tuple[str, str]],
    metrics: SocialMetrics,
) -> str:
    """1080x1440 vertical poster (Xiaohongshu / WeChat / LinkedIn mobile one-pager)."""
    n_contrib = len(avatars)
    more_inst = max(0, metrics.institutions_total - len(FEATURED_LOGOS_POSTER))
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
{SHARED_FONTS}
<style>
  :root {{
    --paper: #f4f0e6;
    --card: #ffffff;
    --ink: #142120;
    --muted: #52615f;
    --accent: #dc633f;
    --teal: #1d6b66;
    --line: rgba(20, 33, 32, 0.11);
  }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: 1080px;
    height: 1440px;
    overflow: hidden;
    background: var(--paper);
    color: var(--ink);
    font-family: 'IBM Plex Sans', -apple-system, BlinkMacSystemFont, sans-serif;
    -webkit-font-smoothing: antialiased;
  }}
  .canvas {{
    position: relative;
    width: 1080px;
    height: 1440px;
    padding: 52px 54px 46px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    background:
      radial-gradient(circle at 90% 8%, rgba(220, 99, 63, 0.09), transparent 36%),
      radial-gradient(circle at 10% 92%, rgba(29, 107, 102, 0.08), transparent 40%),
      var(--paper);
  }}
  .radar-watermark {{
    position: absolute;
    top: 0;
    right: 0;
    width: 640px;
    height: 640px;
    pointer-events: none;
  }}
  .hero {{
    position: relative;
    z-index: 2;
    display: flex;
    flex-direction: column;
    gap: 16px;
  }}
  .top-bar {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 20px;
  }}
  .brand-row {{
    display: flex;
    align-items: center;
    gap: 15px;
  }}
  .brand-icon {{
    width: 54px;
    height: 54px;
  }}
  .brand-title-wrap {{
    display: flex;
    flex-direction: column;
    gap: 4px;
  }}
  .brand-name {{
    font-size: 42px;
    font-weight: 700;
    letter-spacing: -0.028em;
    line-height: 1.04;
  }}
  .domain-row {{
    display: flex;
    align-items: center;
    gap: 10px;
  }}
  .domain-pill {{
    font-family: 'JetBrains Mono', monospace;
    font-size: 13.5px;
    font-weight: 600;
    color: var(--teal);
    background: rgba(29, 107, 102, 0.10);
    border: 1px solid rgba(29, 107, 102, 0.24);
    padding: 4px 12px;
    border-radius: 999px;
    white-space: nowrap;
  }}
  .repo-pill {{
    font-family: 'JetBrains Mono', monospace;
    font-size: 13px;
    color: var(--muted);
  }}
  .hf-badge {{
    height: 78px;
    width: auto;
    filter: drop-shadow(0 8px 18px rgba(128, 86, 25, 0.12));
  }}
  .headline {{
    font-size: 23px;
    font-weight: 400;
    line-height: 1.42;
    color: var(--muted);
    max-width: 940px;
  }}
  .headline strong {{
    color: var(--ink);
    font-weight: 600;
  }}
  .metrics-grid {{
    position: relative;
    z-index: 2;
    display: flex;
    flex-direction: column;
    gap: 14px;
  }}
  .hero-4 {{
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 14px;
  }}
  .m-card {{
    background: var(--card);
    border: 1px solid var(--line);
    border-top: 4px solid var(--accent);
    border-radius: 15px;
    padding: 18px 20px 17px;
    box-shadow: 0 10px 26px -16px rgba(20, 33, 32, 0.18);
  }}
  .m-card.teal {{
    border-top-color: var(--teal);
  }}
  .m-num {{
    font-size: 42px;
    font-weight: 700;
    letter-spacing: -0.03em;
    line-height: 1.05;
    color: var(--ink);
  }}
  .m-lbl {{
    font-size: 15px;
    font-weight: 500;
    color: var(--muted);
    margin-top: 5px;
  }}
  .dev-3 {{
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    gap: 14px;
  }}
  .d-card {{
    background: rgba(255, 255, 255, 0.84);
    border: 1px solid var(--line);
    border-radius: 14px;
    padding: 15px 20px;
    display: flex;
    align-items: baseline;
    justify-content: space-between;
  }}
  .d-num {{
    font-size: 32px;
    font-weight: 700;
    letter-spacing: -0.025em;
    color: var(--ink);
  }}
  .d-lbl {{
    font-size: 15px;
    font-weight: 500;
    color: var(--muted);
  }}
  .scholarship-row {{
    position: relative;
    z-index: 2;
    display: grid;
    grid-template-columns: 1.24fr 0.76fr;
    gap: 16px;
  }}
  .panel {{
    background: var(--card);
    border: 1px solid var(--line);
    border-radius: 16px;
    padding: 20px 22px;
    box-shadow: 0 10px 26px -16px rgba(20, 33, 32, 0.18);
    display: flex;
    flex-direction: column;
    gap: 11px;
  }}
  .panel-header {{
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: 10px;
  }}
  .panel-heading {{
    font-size: 16px;
    font-weight: 500;
    color: var(--muted);
  }}
  .panel-heading strong {{
    font-size: 22px;
    font-weight: 700;
    color: var(--ink);
    margin-right: 4px;
  }}
  .panel-url {{
    font-family: 'JetBrains Mono', monospace;
    font-size: 12px;
    color: var(--teal);
    font-weight: 600;
  }}
  .item-list {{
    list-style: none;
    display: flex;
    flex-direction: column;
    gap: 8px;
  }}
  .item-list li {{
    font-size: 13.8px;
    line-height: 1.34;
    color: var(--muted);
    padding-left: 13px;
    position: relative;
  }}
  .item-list li::before {{
    content: "";
    position: absolute;
    left: 0;
    top: 7px;
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: var(--accent);
  }}
  .item-list.teal-dots li::before {{
    background: var(--teal);
  }}
  .item-list li strong {{
    color: var(--ink);
    font-weight: 600;
  }}
  .contrib-panel, .inst-panel {{
    position: relative;
    z-index: 2;
  }}
  .avatars-grid {{
    display: flex;
    flex-wrap: wrap;
    gap: 8.5px;
    align-items: center;
  }}
  .avatar {{
    border-radius: 50%;
    object-fit: cover;
    border: 2px solid #e7e2d6;
    display: block;
  }}
  .logos-wrap {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 14px 20px;
  }}
  .inst-logo {{
    display: inline-flex;
    align-items: center;
  }}
  .inst-logo img {{
    display: block;
    width: auto;
    max-width: 96px;
    object-fit: contain;
  }}
  .more-chip {{
    font-family: 'JetBrains Mono', monospace;
    font-size: 12.5px;
    font-weight: 600;
    color: var(--muted);
    background: var(--paper);
    border: 1px solid var(--line);
    padding: 4px 11px;
    border-radius: 999px;
  }}
  .bottom-cta {{
    position: relative;
    z-index: 2;
    display: flex;
    align-items: center;
    justify-content: space-between;
    background: #142120;
    color: #f4f0e6;
    border-radius: 14px;
    padding: 15px 22px;
  }}
  .cta-left {{
    font-size: 15px;
    color: #c9d6d4;
  }}
  .cta-left strong {{
    color: #ffffff;
    font-weight: 600;
  }}
  .cta-cmd {{
    font-family: 'JetBrains Mono', monospace;
    font-size: 14px;
    font-weight: 600;
    color: #5fd0c2;
    background: rgba(255, 255, 255, 0.07);
    border: 1px solid rgba(95, 208, 194, 0.28);
    padding: 6px 13px;
    border-radius: 8px;
  }}
</style>
</head>
<body>
  <div class="canvas">
    {RADAR_BG_SVG}
    <header class="hero">
      <div class="top-bar">
        <div class="brand-row">
          <img class="brand-icon" src="{icon_uri}" alt="BenchmarkRadar.AI">
          <div class="brand-title-wrap">
            <h1 class="brand-name">BenchmarkRadar.AI</h1>
            <div class="domain-row">
              <span class="domain-pill">https://github.com/ktwu01/benchmark-radar</span>
            </div>
          </div>
        </div>
        <img class="hf-badge" src="{hf_uri}" alt="Hugging Face #1 Paper of the Day">
      </div>
      <p class="headline">
        The open living database &amp; search engine for AI benchmarks: tracking
        <strong>{metrics.records}</strong> benchmark &amp; evaluation records daily across
        <strong>{metrics.sources}</strong> public sources, with source-cited model score histories
        and saturation trajectories.
      </p>
    </header>
    <section class="metrics-grid">
      <div class="hero-4">
        <div class="m-card">
          <div class="m-num">{metrics.stars}</div>
          <div class="m-lbl">GitHub stars</div>
        </div>
        <div class="m-card">
          <div class="m-num">{metrics.community}</div>
          <div class="m-lbl">Community</div>
        </div>
        <div class="m-card teal">
          <div class="m-num">{metrics.media_views}</div>
          <div class="m-lbl">Media views</div>
        </div>
        <div class="m-card teal">
          <div class="m-num">{metrics.media_mentions}</div>
          <div class="m-lbl">Media mentions</div>
        </div>
      </div>
      <div class="dev-3">
        <div class="d-card">
          <span class="d-num">{metrics.commits}</span>
          <span class="d-lbl">Commits</span>
        </div>
        <div class="d-card">
          <span class="d-num">{metrics.prs}</span>
          <span class="d-lbl">Pull requests</span>
        </div>
        <div class="d-card">
          <span class="d-num">{metrics.forks}</span>
          <span class="d-lbl">Forks</span>
        </div>
      </div>
    </section>
    <section class="scholarship-row">
      <div class="panel">
        <div class="panel-header">
          <div class="panel-heading"><strong>{metrics.publications}</strong> Publications</div>
          <div class="panel-url">BenchmarkRadar.AI/publications</div>
        </div>
        <ul class="item-list">
          <li><strong>Benchmark Radar</strong> &mdash; living AI benchmark database
            (<span style="white-space:nowrap">arXiv:2609.11115</span>)</li>
          <li><strong>Benchmarks' First Exam</strong> &mdash; 13 capability levels L0&ndash;L12
            (<span style="white-space:nowrap">arXiv:2612.02337</span>)</li>
          <li><strong>Big Bench Theory</strong> &mdash; benchmark audit &amp; Goodhart
            (<span style="white-space:nowrap">bigbenchtheory.com</span>)</li>
          <li><strong>Understanding AI Benchmarks</strong> &mdash; 14-chapter monograph
            (<span style="white-space:nowrap">ai-benchmark-book.com</span>)</li>
        </ul>
      </div>
      <div class="panel">
        <div class="panel-header">
          <div class="panel-heading"><strong>{metrics.talks}</strong> Talks &amp; Demos</div>
          <div class="panel-url">BenchmarkRadar.AI/talks</div>
        </div>
        <ul class="item-list teal-dots">
          <li><strong>Cohere Labs</strong> Open Science Community talk</li>
          <li><strong>NeurIPS 2026</strong> AI-Native Academia poster</li>
          <li><strong>EZ 2027</strong> 4,525-benchmark seminar</li>
          <li><strong>CLI &amp; Agent Skill</strong> video walkthrough</li>
        </ul>
      </div>
    </section>
    <section class="panel contrib-panel">
      <div class="panel-header">
        <div class="panel-heading"><strong>{n_contrib}</strong> GitHub Contributors</div>
        <div class="panel-url">Open-source collaboration</div>
      </div>
      <div class="avatars-grid">
        {render_avatars(avatars, 42)}
      </div>
    </section>
    <section class="panel inst-panel">
      <div class="panel-header">
        <div class="panel-heading">
          Viewed or used by researchers at <strong>60+</strong> institutions
        </div>
        <div class="panel-url">BenchmarkRadar.AI/media</div>
      </div>
      <div class="logos-wrap">
        {render_logos(FEATURED_LOGOS_POSTER, 21)}
        <span class="more-chip">+{more_inst} more</span>
      </div>
    </section>
    <footer class="bottom-cta">
      <div class="cta-left">
        Explore live at <strong>BenchmarkRadar.AI</strong> or install the local agent skill:
      </div>
      <div class="cta-cmd">npx skills add ktwu01/benchmark-radar</div>
    </footer>
  </div>
</body>
</html>
"""


def write_html_cards(out_dir: Path, metrics: SocialMetrics | None = None) -> dict[str, Path]:
    """Write self-contained 16:9, 3:1, and 3:4 HTML social card templates into ``out_dir``."""
    resolved = metrics or SocialMetrics()
    out_dir.mkdir(parents=True, exist_ok=True)
    icon_uri = data_uri(ICON_SVG)
    hf_uri = data_uri(HF_BADGE_SVG)
    avatars = extract_human_avatars(CONTRIBUTORS_SVG)

    outputs = {
        "16x9": out_dir / "card-16x9.html",
        "3x1": out_dir / "card-3x1.html",
        "3x4": out_dir / "card-3x4.html",
    }
    outputs["16x9"].write_text(build_16x9(icon_uri, hf_uri, avatars, resolved), encoding="utf-8")
    outputs["3x1"].write_text(build_3x1(icon_uri, hf_uri, avatars, resolved), encoding="utf-8")
    outputs["3x4"].write_text(build_3x4(icon_uri, hf_uri, avatars, resolved), encoding="utf-8")
    return outputs


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--html-dir",
        type=Path,
        default=Path("out/social-cards"),
        help="Directory to write self-contained HTML templates into.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    written = write_html_cards(args.html_dir)
    for ratio, path in written.items():
        print(f"{ratio}: {path}")


if __name__ == "__main__":
    main()
