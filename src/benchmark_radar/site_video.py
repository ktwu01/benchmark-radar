"""Video walkthroughs shown on /faq/ and in the CLI dialog, and their VideoObject data.

YouTube is blocked in mainland China, so a reader on the Chinese page gets the
Bilibili upload and a reader on the English page gets YouTube, each with a
plain link to the other. The Bilibili card links out to bilibili.com instead
of embedding its player: no source says an embedded Bilibili play counts as a
view, and a play on the site also lets the reader like, coin, and follow.

A page ships only a committed thumbnail and plain links. The YouTube player
loads from youtube-nocookie.com after the reader clicks (blog.js), so a visit
makes no third-party request and sets no cookie before the analytics consent
choice, and a reader without JavaScript still reaches the video.
"""

from __future__ import annotations

from typing import Any, NamedTuple

from .feed import SITE_URL
from .site_shell import esc


class Video(NamedTuple):
    youtube_id: str
    bilibili_id: str  # BV id; share links carry the sharer's account and device ids
    title: str
    creator: str
    description: str
    upload_date: str  # ISO date, as YouTube shows it
    duration: str  # ISO 8601, e.g. PT1M57S
    minutes: int
    thumbnail: str  # site path of the committed 16:9 JPEG
    language: str  # BCP 47 tag of the spoken language

    @property
    def watch_url(self) -> str:
        return f"https://www.youtube.com/watch?v={self.youtube_id}"

    @property
    def bilibili_url(self) -> str:
        return f"https://www.bilibili.com/video/{self.bilibili_id}/"


CLI_TUTORIAL = Video(
    youtube_id="yKLfTTwv-CU",
    bilibili_id="BV1hr2YzjEHi",
    title="Benchmark Radar CLI 使用教程：让 AI 为研究思路找到可验证的 benchmark",
    creator="Junjie Zhou",
    description=(
        "A two-minute walkthrough by Junjie Zhou, in Chinese with Chinese and English subtitles: "
        "paste the blog post "
        "Beating Neural Nets with Code into an agent with the Benchmark Radar skill and ask "
        "for AI4Science benchmarks that can test its idea."
    ),
    upload_date="2026-12-31",
    duration="PT1M57S",
    minutes=2,
    thumbnail="/assets/video/cli-tutorial.jpg",
    language="zh-Hans",
)


def video_embed(video: Video, label: str) -> str:
    """A click-to-play YouTube thumbnail, with a link to the Bilibili upload.

    One line, so callers can splice it into any block.
    """
    return (
        '<figure class="video-embed">'
        f'<a href="{esc(video.watch_url)}" rel="noopener" '
        f'data-youtube-id="{esc(video.youtube_id)}" '
        f'aria-label="{esc(label)}">'
        f'<img src="{esc(video.thumbnail)}" alt="" width="1280" height="720" loading="lazy">'
        '<span class="video-play" aria-hidden="true"></span>'
        "</a>"
        f"<figcaption>{esc(label)} "
        f'<a href="{esc(video.bilibili_url)}" rel="noopener">Also on Bilibili</a></figcaption>'
        "</figure>"
    )


def video_link_zh(video: Video, label: str) -> str:
    """A thumbnail that opens the Bilibili upload, with a link to YouTube."""
    return (
        '<figure class="video-embed">'
        f'<a href="{esc(video.bilibili_url)}" rel="noopener" aria-label="{esc(label)}">'
        f'<img src="{esc(video.thumbnail)}" alt="" width="1280" height="720" loading="lazy">'
        '<span class="video-play" aria-hidden="true"></span>'
        "</a>"
        f"<figcaption>{esc(label)} "
        f'<a href="{esc(video.watch_url)}" rel="noopener">也可在 YouTube 观看</a></figcaption>'
        "</figure>"
    )


def video_schema(video: Video) -> dict[str, Any]:
    return {
        "@context": "https://schema.org",
        "@type": "VideoObject",
        "name": video.title,
        "description": video.description,
        "thumbnailUrl": SITE_URL + video.thumbnail,
        "uploadDate": video.upload_date,
        "duration": video.duration,
        "inLanguage": video.language,
        "creator": {"@type": "Person", "name": video.creator},
        "contentUrl": video.watch_url,
        "sameAs": [video.bilibili_url],
        "embedUrl": f"https://www.youtube-nocookie.com/embed/{video.youtube_id}",
    }
