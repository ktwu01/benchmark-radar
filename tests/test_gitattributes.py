"""Byte-pinned snapshots must not be line-ending converted (#1411)."""

import subprocess
from pathlib import Path

import pytest

SNAPSHOTS = "data/leaderboard_snapshots"


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout


def test_every_byte_pinned_snapshot_is_never_line_ending_converted():
    """Every committed file under data/leaderboard_snapshots/ is pinned by
    SHA-256. With core.autocrlf=true, Git rewrites line endings on checkout
    unless the file's text attribute is unset, and the digest checks fail."""
    if not Path(".git").exists():
        pytest.skip("not a git checkout")
    files = _git("ls-files", "--", SNAPSHOTS).split()
    assert files, "no committed snapshot files found"
    lines = _git("check-attr", "text", "--", *files).splitlines()
    converted = [line for line in lines if not line.endswith(": text: unset")]
    assert not converted, converted
