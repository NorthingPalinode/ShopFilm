"""Typeset accurate Song-style copy directly on full-bleed cover photography."""
from __future__ import annotations

from pathlib import Path
from uuid import uuid4

from PIL import Image, ImageDraw, ImageOps, ImageStat

from ..config import STORAGE_DIR
from ..framing import LANDSCAPE, PORTRAIT
from .fonts import balanced_wrap, font, serif_font
from .media import short_hash

COVER_VERSION = 7
SIZES = {PORTRAIT: (1080, 1920), "3:4": (1080, 1440), LANDSCAPE: (1920, 1080)}
INK = (47, 32, 25)
IVORY = (255, 249, 227)


def _fit_text(text: str, size: int, width: int, *, serif: bool = True, rows: int = 1):
    face = serif_font if serif else font
    for current in range(size, size // 2 - 1, -3):
        f = face(current)
        lines = balanced_wrap(text, f, width)
        if len(lines) <= rows:
            return f, lines
    lines = lines[:rows]
    last = lines[-1]
    while f.getlength(last + "…") > width:
        last = last[:-1]
    return f, [*lines[:-1], last + "…"]


def _text_colors(photo: Image.Image, box: tuple[int, int, int, int], *, light_limit: int = 196) -> tuple[tuple, tuple]:
    sample = photo.crop(box).convert("L").resize((24, 24), Image.Resampling.BOX)
    if ImageStat.Stat(sample).median[0] > light_limit:
        return INK, (255, 248, 225, 120)
    return IVORY, (24, 25, 17, 120)


def compose(
    photo: Image.Image, ratio: str, theme: str, headline: str, offer: str, shop_name: str, shop_details: str,
) -> Image.Image:
    w, h = SIZES[ratio]
    wide = ratio == LANDSCAPE
    image = ImageOps.fit(photo, (w, h), Image.Resampling.LANCZOS, centering=(0.5, 0.28 if ratio == "3:4" else 0.5))
    draw = ImageDraw.Draw(image, "RGBA")
    x = round(w * 0.102) if wide else w // 2
    y = round(h * (0.208 if wide else 0.055 if ratio == "3:4" else 0.092))
    width = round(w * (0.40 if wide else 0.83))
    left = x if wide else x - width // 2
    anchor = "lt" if wide else "mt"
    ink, shadow = _text_colors(image, (left, y, left + width, round(h * (0.56 if wide else 0.31))))
    if theme == "校园打卡":
        ink, shadow = IVORY, (24, 25, 17, 55)

    def line(text: str, size: int, top: int, *, serif: bool = True, rows: int = 1) -> int:
        if not text:
            return top
        face, lines = _fit_text(text, size, width, serif=serif, rows=rows)
        for item in lines:
            draw.text((x, top + 1), item, fill=shadow, font=face, anchor=anchor)
            draw.text((x, top), item, fill=ink, font=face, anchor=anchor)
            top += round(face.size * 1.17)
        return top

    if theme and theme != headline:
        y = line(theme, 164 if wide else 118 if ratio == "3:4" else 136, y) + 13
    y = line(headline, 124 if wide else 94 if ratio == "3:4" else 105, y, rows=1 if len(headline) <= 8 else 2)
    if wide and offer:
        y = line(offer, 35, y + 13, serif=False)
    if not wide and offer:
        shop_name = " · ".join(filter(None, (offer, shop_name)))
    if shop_name or shop_details:
        y = y + 29 if wide else round(h * (0.902 if shop_name and shop_details else 0.932))
        ink, shadow = _text_colors(image, (left, y, left + width, min(h, y + 82)), light_limit=164)
        y = line(shop_name, 31, y, serif=False)
        line(shop_details, 24, y + 9, serif=False)
    return image


def write_covers(
    sources: dict[str, Path], project_id: str, theme: str, headline: str, offer: str, shop_name: str, shop_details: str,
) -> dict[str, str]:
    covers = {}
    for ratio, source in sources.items():
        key = short_hash(COVER_VERSION, source.name, ratio, theme, headline, offer, shop_name, shop_details)
        out = STORAGE_DIR / "covers" / f"pub_{project_id}_{key}.jpg"
        if not out.is_file():
            out.parent.mkdir(parents=True, exist_ok=True)
            tmp = out.with_suffix(f".{uuid4().hex}.tmp")
            try:
                with Image.open(source) as photo:
                    image = compose(photo.convert("RGB"), ratio, theme, headline, offer, shop_name, shop_details)
                    image.save(tmp, "JPEG", quality=95)
                tmp.replace(out)
            finally:
                tmp.unlink(missing_ok=True)
        covers[ratio] = f"/media/covers/{out.name}"
    return covers
