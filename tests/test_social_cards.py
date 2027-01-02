"""Structural checks for project social media overview cards (#1943)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SOCIAL_DIR = ROOT / "assets" / "social"

_SPEC = importlib.util.spec_from_file_location(
    "build_social_cards", ROOT / "scripts" / "build_social_cards.py"
)
assert _SPEC and _SPEC.loader
build_social_cards = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = build_social_cards
_SPEC.loader.exec_module(build_social_cards)


def test_committed_social_cards_match_aspect_ratios_and_resolutions():
    expected = {
        "benchmark-radar-16x9-1200x675.png": (1200, 675),
        "benchmark-radar-16x9-1200x675@2x.png": (2400, 1350),
        "benchmark-radar-3x1-1500x500.png": (1500, 500),
        "benchmark-radar-3x1-1500x500@2x.png": (3000, 1000),
        "benchmark-radar-3x4-1080x1440.png": (1080, 1440),
        "benchmark-radar-3x4-1080x1440@2x.png": (2160, 2880),
    }
    for filename, size in expected.items():
        card = SOCIAL_DIR / filename
        assert card.is_file(), f"Missing social card: {card}"
        with Image.open(card) as image:
            assert image.size == size, f"{filename} has size {image.size}, expected {size}"


def test_social_card_builder_excludes_bots_and_inlines_committed_assets(tmp_path: Path):
    avatars = build_social_cards.extract_human_avatars()
    assert len(avatars) >= 30
    logins = {login.lower() for login, _ in avatars}
    assert "claude" not in logins
    assert not any(login.endswith("[bot]") for login in logins)

    for _, logo_file in build_social_cards.FEATURED_LOGOS_POSTER:
        assert (build_social_cards.LOGO_DIR / logo_file).is_file(), logo_file

    outputs = build_social_cards.write_html_cards(tmp_path)
    assert set(outputs) == {"16x9", "3x1", "3x4"}
    for path in outputs.values():
        html = path.read_text(encoding="utf-8")
        assert "data:image/svg+xml;base64," in html
        for placeholder in (">undefined<", ">NaN<", ">None<", ">null<"):
            assert placeholder not in html
