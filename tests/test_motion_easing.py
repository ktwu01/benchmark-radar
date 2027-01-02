"""Reduced motion keeps the loading indicators visible (#422).

The site-wide reduced-motion rule cuts every animation to one 0.01ms run. The
loading spinner and bar opt out on purpose, slowing down instead, so a reader
who asked for less motion can still tell the page is loading. Their opt-out
must beat the site-wide rule, or the indicators freeze after one instant run.
"""

import re
from pathlib import Path

STYLES = Path("site/assets/styles.css")
LOADING = (".data-loading-spinner", ".data-loading-bar")


def _reduced_motion_rules(css: str):
    """Yield (selector, declarations) inside each prefers-reduced-motion block."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    for block in re.findall(
        r"@media\s*\(prefers-reduced-motion:\s*reduce\)\s*\{(.*?)\n\}", css, flags=re.S
    ):
        yield from re.findall(r"([^{}]+)\{([^{}]*)\}", block)


def test_loading_indicators_keep_moving_under_reduced_motion():
    rules = list(_reduced_motion_rules(STYLES.read_text(encoding="utf-8")))
    opt_out = [body for selector, body in rules if all(name in selector for name in LOADING)]
    assert opt_out, "no reduced-motion rule for the loading indicators"
    # The site-wide rule is !important, so the opt-out has to be too, and it
    # has to keep looping.
    body = opt_out[0]
    assert re.search(r"animation-iteration-count:\s*infinite\s*!important", body)
    assert re.search(r"animation-duration:[^;]*!important", body)
