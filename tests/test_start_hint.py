"""The first visit's pointer to the Getting started page (issue #498)."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

DASHBOARD = Path("site/index.html")
APP = Path("site/assets/app.js")


def _hint(page: str) -> str:
    match = re.search(r'<p class="start-hint"[^>]*>(.*?)</p>', page, re.S)
    assert match, "the homepage has no Getting started tip"
    return match.group(0)


def test_the_tip_links_to_the_getting_started_page_and_starts_hidden():
    hint = _hint(DASHBOARD.read_text(encoding="utf-8"))
    assert 'href="/start/"' in hint
    assert re.match(r"<p [^>]*\bhidden\b", hint)
    assert Path("src/benchmark_radar/site_start.py").exists()


def test_every_tip_label_switches_language():
    hint = _hint(DASHBOARD.read_text(encoding="utf-8"))
    app = APP.read_text(encoding="utf-8")
    keys = re.findall(r'data-i18n(?:-aria)?="([^"]+)"', hint)
    assert keys
    for key in keys:
        assert re.search(rf'^\s*"{re.escape(key)}":\s*"', app, re.M), key


def test_the_tip_shows_once_and_stays_gone_once_dismissed_or_followed():
    if shutil.which("node") is None:
        pytest.skip("node is not installed")
    done = subprocess.run(
        ["node", "tests/start_hint_harness.mjs"],
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    assert json.loads(done.stdout) == {
        "first_visit": True,
        "after_dismiss": False,
        "next_visit_after_dismiss": False,
        "after_following_same_page": False,
        "next_visit_after_following": False,
        # It could not stay dismissed, so it never shows.
        "without_storage": False,
        "readable_but_full": False,
    }
