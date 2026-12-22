"""Regression checks for #953 interaction responsiveness optimizations."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest


def test_inp_optimizations_preserve_filtering_formatting_and_drawer_state() -> None:
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    harness = Path(__file__).with_name("inp_perf_harness.mjs")
    result = subprocess.run(
        [node, str(harness)],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stderr or result.stdout
