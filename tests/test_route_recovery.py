"""The 404 page recovers only the Models route and mixed-case record paths."""

import shutil
import subprocess
from pathlib import Path

import pytest

from benchmark_radar.site_not_found import not_found_page

ROOT = Path(__file__).resolve().parents[1]


def test_models_404_recovery_preserves_filters_and_leaves_unknown_paths_alone():
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    subprocess.run([node, "tests/route_recovery_harness.mjs"], cwd=ROOT, check=True, timeout=30)
    page = not_found_page(
        (ROOT / "site/index.html").read_text(), (ROOT / "site/assets/app.js").read_text()
    )
    assert '<script src="/assets/route-recovery.js"></script>' in page
    assert '<meta name="robots" content="noindex">' in page
    assert 'href="/?view=models"' in page
