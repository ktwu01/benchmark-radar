"""Font choice for the daily share images (issue #1538).

The English images draw with DejaVu, which has no CJK glyphs. The Chinese
images (top3-zh.png, card-NN-zh.png) need a CJK face, found here: Noto Sans
CJK in CI (the daily workflow installs fonts-noto-cjk), or a desktop face.
"""

from __future__ import annotations

from generate_og_image import font
from PIL import ImageFont

Font = ImageFont.FreeTypeFont | ImageFont.ImageFont
# (path, face index) for the regular and the bold face, in order of
# preference. Noto Sans CJK is what CI installs (fonts-noto-cjk); index 2 of
# its collection is the Simplified Chinese face, whose glyph shapes differ
# from the Japanese and Traditional ones. The rest are desktop locations.
_NOTO = "/usr/share/fonts/opentype/noto/NotoSansCJK-{}.ttc"
_CJK_FONTS: tuple[tuple[tuple[str, int], tuple[str, int]], ...] = (
    ((_NOTO.format("Regular"), 2), (_NOTO.format("Bold"), 2)),
    (("NotoSansCJK-Regular.ttc", 2), ("NotoSansCJK-Bold.ttc", 2)),
    (("NotoSansCJKsc-Regular.otf", 0), ("NotoSansCJKsc-Bold.otf", 0)),
    (("NotoSansSC-Regular.otf", 0), ("NotoSansSC-Bold.otf", 0)),
    (("NotoSansSC-Regular.ttf", 0), ("NotoSansSC-Bold.ttf", 0)),
    (("/System/Library/Fonts/PingFang.ttc", 0), ("/System/Library/Fonts/PingFang.ttc", 0)),
    (
        ("/System/Library/Fonts/Hiragino Sans GB.ttc", 0),
        ("/System/Library/Fonts/Hiragino Sans GB.ttc", 2),
    ),
    (
        ("/System/Library/Fonts/STHeiti Light.ttc", 0),
        ("/System/Library/Fonts/STHeiti Medium.ttc", 0),
    ),
)

CjkFonts = tuple[tuple[str, int], tuple[str, int]]


def cjk_font_paths() -> CjkFonts | None:
    """The first (regular, bold) CJK pair that loads here, or None."""
    for pair in _CJK_FONTS:
        try:
            for path, index in pair:
                ImageFont.truetype(path, size=12, index=index)
        except OSError:
            continue
        return pair
    return None


class Faces:
    """The faces one image draws with: DejaVu for English, a CJK face for Chinese."""

    def __init__(self, cjk: CjkFonts | None = None) -> None:
        self.cjk = cjk

    @property
    def zh(self) -> bool:
        return self.cjk is not None

    def __call__(self, size: int, *, bold: bool = False) -> Font:
        if self.cjk is None:
            return font(size, bold=bold)
        path, index = self.cjk[1] if bold else self.cjk[0]
        return ImageFont.truetype(path, size=size, index=index)


ENGLISH = Faces()
