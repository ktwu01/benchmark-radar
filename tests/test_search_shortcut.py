"""A keyboard shortcut to the search box (issue #438, after benchlm.ai's ⌘K)."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

DASHBOARD = Path("site/index.html")
APP = Path("site/assets/app.js")


@pytest.fixture(scope="module")
def presses() -> dict:
    if shutil.which("node") is None:
        pytest.skip("node is not installed")
    run = subprocess.run(
        ["node", "tests/search_shortcut_harness.mjs"], capture_output=True, text=True, check=True
    )
    return json.loads(run.stdout)


def test_slash_opens_search_only_when_the_reader_is_not_typing(presses):
    assert presses["slash_on_page"] is True
    for typing in ("slash_while_typing", "slash_in_textarea", "slash_in_editable"):
        assert presses[typing] is False, typing


def test_ctrl_or_cmd_k_opens_search_even_while_typing(presses):
    assert presses["cmd_k"] is True
    assert presses["ctrl_k_while_typing"] is True
    # Other combinations and a plain letter are left to the browser and the page.
    assert presses["ctrl_shift_k"] is False
    assert presses["plain_k"] is False


def test_a_press_already_handled_or_mid_composition_is_left_alone(presses):
    assert presses["already_handled"] is False
    assert presses["composing"] is False


def test_the_shortcut_goes_to_the_search_box_on_screen(presses):
    assert presses["picks_visible_box"] == "library"
    assert presses["skips_disabled_box"] == "models"
    assert presses["no_box_on_screen"] is None


def test_an_open_sheet_leaves_the_press_to_the_browser(presses):
    assert presses["no_target_behind_open_sheet"] is None
    assert presses["announced_behind_sheet"] is False


def test_closing_a_sheet_with_escape_restores_the_announcement(presses):
    assert presses["reannounced_after_escape"] is True


def test_only_the_box_the_shortcut_focuses_announces_it(presses):
    assert presses["announced_on"] == ["benchmark-search-input"]


def test_the_shortcut_is_bound_and_the_homepage_hint_is_decorative():
    app = APP.read_text(encoding="utf-8")
    bind = re.search(r"function bindEvents\(\) \{(.*?)\n\}", app, re.S)
    assert bind and "bindSearchShortcut();" in bind.group(1)
    page = DASHBOARD.read_text(encoding="utf-8")
    hint = re.search(r'<kbd class="search-shortcut-hint"[^>]*>', page)
    assert hint and 'aria-hidden="true"' in hint.group(0)
