"""Motion uses the site's easing token, and reduced motion keeps loading visible (#422).

emil-design-eng, which #422 points to, asks for a strong custom ease-out on UI
feedback instead of the browser's default `ease`. A transition that names no
timing function gets `ease` too, so both are caught. This checks the rule, not
any value: it accepts any `var(--ease-…)` token, `linear` and `steps()`.

The site-wide reduced-motion rule cuts every animation to one 0.01ms run. The
loading indicators opt out of that on purpose, slowing down instead, so a
reader who asked for less motion can still tell the page is loading.
"""

import re
from pathlib import Path

ASSETS = Path("site/assets")
ALLOWED = re.compile(r"var\(--ease[\w-]*|\blinear\b|\bsteps\(|\bease-in-out\b")
DURATION = re.compile(r"(?<![\w.-])(\d*\.?\d+)(m?s)\b")
LOADING = (".data-loading-spinner", ".data-loading-bar")


def _declarations(css: str, prop: str):
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    for match in re.finditer(rf"(?<![\w-]){prop}\s*:([^;{{}}]*);", css):
        yield match.group(1)


def _parts(value: str):
    """Split on top-level commas only; a fallback inside var() has its own."""
    parts, depth, current = [], 0, ""
    for char in value:
        depth += (char == "(") - (char == ")")
        if char == "," and depth == 0:
            parts.append(current)
            current = ""
        else:
            current += char
    return [part.strip() for part in [*parts, current] if part.strip()]


def _without_tokens(part: str) -> str:
    """Drop var(--ease…) calls, fallbacks included, before looking for keywords."""
    while (start := part.find("var(--ease")) >= 0:
        depth, end = 0, start
        for end in range(start, len(part)):
            depth += (part[end] == "(") - (part[end] == ")")
            if depth == 0 and part[end] == ")":
                break
        part = part[:start] + "TOKEN" + part[end + 1 :]
    return part


def _uneased(value: str) -> list[str]:
    """Transition parts that move for a nonzero time without the site's easing."""
    bad = []
    for part in _parts(value):
        durations = [float(number) for number, _ in DURATION.findall(part)]
        moves = bool(durations) and durations[0] > 0
        plain = _without_tokens(part)
        default_curve = re.search(r"(?<![\w-])ease(-in|-out)?(?![\w-])", plain)
        if moves and (default_curve or not ALLOWED.search(part)):
            bad.append(part)
    return bad


def test_the_check_flags_the_default_curve():
    assert _uneased("opacity 120ms") == ["opacity 120ms"]
    assert _uneased("color 60ms ease, transform 60ms var(--ease-out)") == ["color 60ms ease"]
    assert _uneased("background 160ms ease-out") == ["background 160ms ease-out"]
    assert _uneased("visibility 0s linear 0.3s, opacity 0.2s var(--ease-out)") == []
    assert _uneased("visibility 0s, scale 160ms var(--ease-out, cubic-bezier(0, 0, 1, 1))") == []
    assert _uneased("none") == []


def test_every_transition_uses_an_easing_token():
    found = []
    for path in sorted(ASSETS.glob("*.css")):
        for value in _declarations(path.read_text(encoding="utf-8"), "transition"):
            found += [f"{path.name}: {part}" for part in _uneased(value)]
    assert found == []


def test_loading_indicators_keep_moving_under_reduced_motion():
    css = re.sub(r"/\*.*?\*/", "", (ASSETS / "styles.css").read_text(encoding="utf-8"), flags=re.S)
    blocks = re.findall(
        r"@media\s*\(prefers-reduced-motion:\s*reduce\)\s*\{(.*?)\n\}", css, flags=re.S
    )
    # The site-wide rule is !important, so an opt-out must be too, and must
    # loop, or the indicator freezes after one instant run.
    opt_out = [
        body
        for block in blocks
        for selector, body in re.findall(r"([^{}]+)\{([^{}]*)\}", block)
        if all(name in selector for name in LOADING)
    ]
    assert opt_out, "no reduced-motion rule for the loading indicators"
    body = opt_out[0]
    assert re.search(r"animation-iteration-count:\s*infinite\s*!important", body)
    assert re.search(r"animation-duration:[^;]*!important", body)
