"""Hover motion only for pointers that can hover (#422).

Touch screens fire `:hover` on tap and keep it until the next tap elsewhere,
so a hover that lifts, slides or scales an element leaves it stuck in that
state on a phone. emil-design-eng's rule is to gate such hovers behind
`@media (hover: hover) and (pointer: fine)`. This checks the rule for every
stylesheet, not any particular value: a hover that only changes a colour is
untouched, and any new hover that moves something must sit inside the gate.
"""

import re
from pathlib import Path

ASSETS = Path("site/assets")
MOTION = ("transform", "translate", "scale", "rotate")
GATE = re.compile(r"\(\s*hover\s*:\s*hover\s*\)")


def _blocks(css: str):
    """Yield (selector, declarations, enclosing at-rule preludes) for each rule."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    stack: list[str] = []
    start = 0
    for index, char in enumerate(css):
        if char == "{":
            stack.append(css[start:index].strip())
            start = index + 1
        elif char == "}":
            if not stack:
                start = index + 1
                continue
            head = stack.pop()
            if not head.startswith("@"):
                body = css[start:index]
                if "{" not in body:
                    yield head, body, [h for h in stack if h.startswith("@")]
            start = index + 1


def _moves(declarations: str) -> bool:
    names = {
        part.split(":", 1)[0].strip().lower() for part in declarations.split(";") if ":" in part
    }
    return bool(names & set(MOTION))


def _hover_dependent(selector: str) -> bool:
    """True when the selector only matches while hovered. A `:hover` inside
    `:not()` matches when *not* hovered, and inside `:is()`/`:where()` it is one
    alternative among others, so neither depends on hovering."""
    stripped = selector
    previous = None
    while previous != stripped:
        previous = stripped
        stripped = re.sub(r":(not|is|where)\([^()]*\)", "", stripped)
    return ":hover" in stripped


def test_ungated_hover_motion_is_flagged_by_the_check():
    css = ".a:hover { transform: translateY(-1px); } .b:hover { color: red; }"
    found = [
        selector
        for selector, body, _ in _blocks(css)
        if _hover_dependent(selector) and _moves(body)
    ]
    assert found == [".a:hover"]
    gated = "@media (hover: hover) and (pointer: fine) { .a:hover { scale: 1.1; } }"
    assert all(GATE.search(" ".join(at)) for _, _, at in _blocks(gated))


def test_every_hover_that_moves_an_element_is_gated():
    ungated = []
    for path in sorted(ASSETS.glob("*.css")):
        for selector, body, at_rules in _blocks(path.read_text(encoding="utf-8")):
            if not _moves(body) or GATE.search(" ".join(at_rules)):
                continue
            hovered = [part for part in selector.split(",") if _hover_dependent(part)]
            if hovered:
                ungated.append(f"{path.name}: {', '.join(p.strip() for p in hovered)}")
    assert ungated == []
