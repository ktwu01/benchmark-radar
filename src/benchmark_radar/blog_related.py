"""Choose the related posts listed at the end of every blog post (#1590).

Daily briefs and written posts are compared the same way on every build, so a
new post gets its links, and older posts can link to it, without a list anyone
has to keep. Two posts are related when they share uncommon words: a benchmark
or lab named in a few posts counts for more than a word most posts use. The
words are read from the title, description, tags and English body, which every
post has, so a post's Chinese page ranks the same posts as its English one.
"""

from __future__ import annotations

import html
import math
import re
from collections import Counter

from .blog_shell import BlogPost
from .site_shell import esc

RELATED_POST_LIMIT = 3

_HEADING = {"en": "Related posts", "zh": "相关文章"}
# Names keep their hyphens and dots (terminal-bench, gpt-5.6). A brief's
# citation, E011 for evidence or S011 for a statistic, is only a position in one
# day's list, so it is not a word here.
_WORD = re.compile(r"[a-z][a-z0-9]*(?:[-.][a-z0-9]+)*")
_EVIDENCE_ID = re.compile(r"[es]\d{3}")


def _words(post: BlogPost) -> Counter[str]:
    body = html.unescape(re.sub(r"<[^>]+>", " ", post.body_en))
    text = " ".join((post.title, post.description, *post.tags, body)).lower()
    return Counter(word for word in _WORD.findall(text) if not _EVIDENCE_ID.fullmatch(word))


def rank_related(posts: list[BlogPost]) -> dict[str, list[BlogPost]]:
    """Every post's slug, with the posts that share its words, closest first."""
    counts = [_words(post) for post in posts]
    seen_in = Counter(word for words in counts for word in words)
    vectors = []
    for words in counts:
        # One more than the number of posts keeps a word that every post uses
        # just above zero, so the only two posts of a blog still find each other.
        weights = {
            word: (1 + math.log(count)) * math.log((len(posts) + 1) / seen_in[word])
            for word, count in words.items()
            if seen_in[word] > 1
        }
        length = math.sqrt(sum(weight * weight for weight in weights.values())) or 1.0
        vectors.append({word: weight / length for word, weight in weights.items()})

    ranked = {}
    for post, vector in zip(posts, vectors, strict=True):
        scored = [
            (sum(weight * other[word] for word, weight in vector.items() if word in other), rival)
            for rival, other in zip(posts, vectors, strict=True)
            if rival is not post
        ]
        # The sort is stable and write_blog passes the newest post first, so
        # of two equally close posts the newer one leads.
        scored.sort(key=lambda pair: pair[0], reverse=True)
        ranked[post.slug] = [rival for score, rival in scored if score > 0]
    return ranked


def related_section(related: list[BlogPost], language: str) -> str:
    """The closest posts with a page in ``language``, each linked to that page."""
    zh = language == "zh"
    shown = [post for post in related if post.has_zh_page or not zh][:RELATED_POST_LIMIT]
    if not shown:
        return ""
    cards = []
    for post in shown:
        path = post.zh_path if zh else post.path
        title = (post.title_zh or post.title) if zh else post.title
        # A written post stores no Chinese description. Its title alone is
        # clearer on a Chinese page than a title above an English summary.
        description = post.description_zh if zh else post.description
        summary = f"<p>{esc(description)}</p>" if description else ""
        cards.append(f'<li class="blog-card"><a href="{esc(path)}">{esc(title)}</a>{summary}</li>')
    return (
        '<section class="blog-section" data-related-posts>'
        f'<div class="blog-section-heading"><h2>{esc(_HEADING[language])}</h2></div>'
        f'<ol class="blog-index">{"".join(cards)}</ol></section>'
    )
