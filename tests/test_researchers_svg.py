"""The researchers logo strip: every listed logo exists, and one logo's CSS
classes cannot repaint another's (issue #1096)."""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _builder():
    spec = importlib.util.spec_from_file_location(
        "build_researchers_svg", ROOT / "scripts" / "build_researchers_svg.py"
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_every_logo_in_the_strip_exists():
    # No CI job runs the builder, so this is the only check that catches a
    # logo named in ROWS but missing or misspelled on disk. Row placement is a
    # design choice reviewers see in the image, so it is deliberately unpinned.
    builder = _builder()
    logos = ROOT / "assets" / "researchers-logos"
    missing = [name for row in builder.ROWS for name in row if not (logos / name).is_file()]
    assert missing == []


def test_logo_css_classes_are_scoped_per_logo():
    builder = _builder()
    fragment = (
        '<style type="text/css">.st0{fill:#E2E4E7;}.st23{fill:#2D2D2D;}</style>'
        '<path class="st23" d="M0 0h1v1H0z"/>'
    )
    scoped = builder.prefix_classes(fragment, "l15_")
    assert ".l15_st0{fill:#E2E4E7;}" in scoped
    assert ".l15_st23{fill:#2D2D2D;}" in scoped
    assert 'class="l15_st23"' in scoped
    assert ".st0{" not in scoped


def test_the_built_strip_keeps_both_definitions_of_st0():
    """Tsinghua's .st0 is purple, Z.ai's is light grey; the built strip must
    carry both under different names, not one definition for both logos."""
    strip = (ROOT / "assets" / "researchers.svg").read_text(encoding="utf-8")
    assert not re.search(r"(?<![\w-])\.st\d+\s*\{", strip)
    assert re.search(r"\.l\d+_st0\{fill:#930084;\}", strip)
    assert re.search(r"\.l\d+_st0\{opacity:0\.3;fill:#E2E4E7;\}", strip)


def test_load_svg_preserves_root_class_and_nonzero_viewbox(tmp_path: Path):
    """Visio/Illustrator exports put inherited styles on the root <svg> and
    non-zero viewBox origins (e.g. USTC, mittwald); load_svg must keep both."""
    builder = _builder()
    sample = tmp_path / "sample.svg"
    sample.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="10 20 100 50" class="st4">'
        "<style>.st4{fill:none;fill-rule:evenodd}</style>"
        '<path d="M10 20h10v10z"/>'
        "</svg>",
        encoding="utf-8",
    )
    inner, w, h = builder.load_svg(sample)
    assert (w, h) == (100.0, 50.0)
    assert 'transform="translate(-10,-20)"' in inner
    assert 'class="st4"' in inner
    scoped = builder.prefix_classes(inner, "l7_")
    assert 'class="l7_st4"' in scoped
    assert ".l7_st4{" in scoped
