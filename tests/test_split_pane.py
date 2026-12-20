"""Behavioral and accessibility checks for the Today split-pane divider (issue #920)."""

import shutil
import subprocess
from html.parser import HTMLParser
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


class _SeparatorParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.separators: list[dict[str, str | None]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if values.get("role") == "separator":
            self.separators.append(values)


def test_split_pane_divider_interactions_and_bounds():
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    result = subprocess.run(
        [node, "tests/split_pane_harness.mjs"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    assert "split pane harness ok" in result.stdout


def test_homepage_exposes_keyboard_accessible_vertical_separator():
    parser = _SeparatorParser()
    parser.feed((ROOT / "site/index.html").read_text(encoding="utf-8"))

    vertical = [s for s in parser.separators if s.get("aria-orientation") == "vertical"]
    assert len(vertical) == 1
    sep = vertical[0]
    assert sep.get("tabindex") == "0"
    assert sep.get("aria-valuenow") is not None
    assert sep.get("aria-valuemin") is not None
    assert sep.get("aria-valuemax") is not None
    assert sep.get("aria-label")
