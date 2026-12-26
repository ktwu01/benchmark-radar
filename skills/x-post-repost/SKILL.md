---
name: x-post-repost
description: Turn an X post, thread, or X Article into a Benchmark Radar blog post in English and Chinese, and archive the original. Use when kw gives an X URL and says repost, 转载, cover it on the blog, or "post this to Radar".
---

# Repost an X post on the Radar blog

The post exists so that benchmark researchers, model-training teams, and
newcomers finish it thinking Benchmark Radar understands the field. What earns
that is speed and our own insight: why the post matters and what it means in
plain words. Do not check the author's facts against primary sources.

A URL from kw is the whole request. kw approved the procedure on 2026-12-21, so
run every step below without asking. Stop only for the conditions under
"Stop and report".

## 1. Check for a duplicate

Search for the status ID and the author handle, including open PRs that are
not on `main` yet:

```bash
gh issue list -R ktwu01/benchmark-radar --state all --search "<status id>"
gh issue list -R ktwu01/benchmark-radar --state all --search "<handle>"
gh pr list -R ktwu01/benchmark-radar --state all --search "<status id>"
gh pr list -R ktwu01/benchmark-radar --state all --search "<handle>"
git grep -il "<status id>\|<handle>" origin/main -- data/blog_posts data/x_post_archive
```

If a post or open PR already covers this URL, stop and report its link.

In every path and branch name below, `<handle>` is the X handle in lowercase
with `_` replaced by `-` (`akshay_pachaar` becomes `akshay-pachaar`). The blog
build rejects a post folder name with uppercase letters or underscores.

## 2. Capture the original

Read the post in signed-in Chrome, then Aside, as
`~/.codex/skills/browser-chrome-first/SKILL.md` says. Capture all of:

- the full text, with every "Show more" expanded; for an X Article, the article
  view, not the preview card;
- every post in the author's own thread, in order;
- quoted posts and the links the post cites;
- author display name, handle, one-line bio, post date, and capture time (CT);
- every image. Request the original size (`name=orig` on `pbs.twimg.com` URLs).

Write the text to the archive in the repository. Keep the folder outside
`data/blog_posts/`: the blog build copies every extra file in a post folder onto
the public page, and the original must not appear on the site.

```
data/x_post_archive/<handle>-<status id>/
  source.json   url, author, handle, bio, posted_at, captured_at, kind
                (post | thread | article), links, quoted posts, and for each
                image: original URL, file name, sha256
  text.md       the verbatim text, thread posts in order, one line per image
                saying what it shows
```

Images stay out of the public repository. Download them to
`~/benchmark-radar-archive/x-posts/<handle>-<status id>/` on the Mac, then copy
that folder to the same path on `ktwu-ubuntu`:

```bash
rsync -a ~/benchmark-radar-archive/x-posts/<handle>-<status id> ktwu-ubuntu:benchmark-radar-archive/x-posts/
```

If `ktwu-ubuntu` does not answer, keep the Mac copy and continue. Retry the
rsync before opening the PR. If it still fails, add the Mac folder path under
"Images not yet on Ubuntu" in the PR body, so the copy stays visible after the
run ends.

## 3. Find the insight

Before writing, answer these in notes for each of the three readers:

1. What is the one idea a reader should remember?
2. Why does it matter now? Connect it to what benchmarks, leaderboards, or
   model releases are doing this month.
3. What does it change for a benchmark builder, for a team that trains models,
   and for a newcomer?
4. What would a 16-year-old need explained? Pick one concrete example that
   makes the idea click.
5. Which Radar benchmark pages does it touch? Find them with
   `benchmark-radar search "<topic>" --json` (set up the CLI as
   `skills/benchmark-radar/SKILL.md` says). Link each matching result as
   `/benchmarks/<slug>/`, using the result's `slug` field; skip results whose
   `slug` is null.

Do not check the author's numbers. Attribute each claim and number to the
author ("Majjigi reports 17.5%"), so the post never states them as our own
findings. Copy names, numbers, and links exactly from the capture. Add no
number that is not in the capture or in Radar data.

## 4. Write the post

Create `data/blog_posts/<handle>-<short-slug>/` from the latest `origin/main`,
in the format `src/benchmark_radar/blog_articles.py` documents:

- `post.json`: `title`, `title_zh`, `description`, `published` (today, CT),
  `tags`, and `sources` with the X URL first. Each source is an object:
  `{"title": "<Author> (@<handle>), \"<post title>\" (X post), <date>", "url": "https://x.com/..."}`.
- `body.html` and `body.zh.html`, in this order:
  1. A credit line in italics: author, handle, link, date, and "This is our
     reading of the post in our own words. The original is not reproduced here."
  2. The takeaway in two or three plain sentences.
  3. What the post says, summarized in our words, each claim attributed. Quote
     at most a sentence or two at a time, in quotation marks.
  4. Why it matters, for each of the three readers.
  5. What it means in plain words, with the concrete example.
  6. Links to the Radar benchmark pages from step 3.

Write the Chinese with the haohao-shuohua skill, as its own text and not a
line-by-line translation. Use no em dashes in either language.

## 5. Ship

1. Open an issue, English only: `Add Radar blog post: <Author> on <topic>`,
   with the X URL.
2. Branch `blog-<handle>-<short-slug>` from the latest `origin/main`. Commit
   the post folder and the archive folder together.
3. Run only `uv run pytest tests/test_blog_articles.py` locally. GitHub Actions
   runs the rest.
4. Open the PR ready for review with the repository template and `Closes #N`.
   Fill "Before and after" with a screenshot of the rendered post. Skip the
   four questions when the contributor is `ktwu01`. Comment `330226 <model-id>`
   on it.
5. Wait for `gh pr checks <N> --watch` and fix failures until all checks pass.
   Do not merge.

## If the author asks for removal

Remove `data/x_post_archive/<handle>-<status id>/` in a PR, trash the image
folder on the Mac and on `ktwu-ubuntu`, and ask kw whether the blog post stays.

## Stop and report

Stop only when the post cannot be read (deleted, private, or login fails), a
duplicate exists, or CI fails for a reason outside the post. Report:

- what the post says, in two lines;
- issue link, PR link, and CI status;
- the link to the rendered post, after you open it yourself (the local preview
  before merge, `https://benchmark-radar.org/blog/<slug>/` after merge);
- images not yet on Ubuntu, if any.
