"""Single source of truth for on-screen text: one transparent 1080x1920 PNG per shot.

The same PNG is shown over the preview player and burned into the export.
Layout keeps clear of platform UI: right 15% and bottom 18% are avoided.
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from ..config import STORAGE_DIR
from .fonts import balanced_wrap, font, wrap_text
from .media import short_hash

W, H = 1080, 1920
SAFE_RIGHT = int(W * 0.85)      # x beyond this may be covered by like/comment buttons
SAFE_BOTTOM = int(H * 0.82)     # y beyond this may be covered by captions/nav
LEFT = 64
BROWN = (74, 50, 34)
OAT = (239, 231, 221)
CREAM = (250, 248, 245)
OVERLAY_VERSION = 4


def overlay_inputs(shot, brief, is_last: bool) -> dict:
    return {
        "v": OVERLAY_VERSION,
        "subtitle": shot.subtitle_text or "",
        "badge": shot.overlay_badge_text or "",
        "outro": bool(is_last or shot.shot_type == "outro"),
        "name": brief.name if brief else "",
        "price": brief.price_text if brief else "",
        "promo": brief.promo_text if brief else "",
        "shop": brief.shop_name if brief else "",
    }


def overlay_path(shot_id: str, inputs: dict) -> Path:
    return STORAGE_DIR / "overlays" / f"{shot_id}_{short_hash(inputs)}.png"


def ensure_overlay(shot, brief, is_last: bool, with_subtitle: bool = True) -> Path:
    """with_subtitle=False -> the "frame" layer (badge / outro card) burned into renders;
    subtitles are rendered separately as animated ASS (services/subtitles.py)."""
    inputs = overlay_inputs(shot, brief, is_last)
    if not with_subtitle:
        inputs = {**inputs, "subtitle": ""}
    path = overlay_path(shot.id, inputs)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        render_overlay(inputs).save(path)
    return path


def _shadowed(img: Image.Image, box, radius, fill, shadow_alpha=60, blur=18, offset=8):
    sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
    x0, y0, x1, y1 = box
    ImageDraw.Draw(sh).rounded_rectangle([x0, y0 + offset, x1, y1 + offset], radius=radius, fill=(40, 25, 10, shadow_alpha))
    img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(blur)))
    ImageDraw.Draw(img).rounded_rectangle(box, radius=radius, fill=fill)


def render_overlay(o: dict) -> Image.Image:
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    # --- top-left badge capsule (price / selling point)
    if o["badge"] and not o["outro"]:
        f = font(44, "bold")
        tw = f.getlength(o["badge"])
        box = (LEFT, 300, LEFT + int(tw) + 64, 300 + 84)
        _shadowed(img, box, 42, BROWN + (235,))
        d.text((LEFT + 32, 300 + 14), o["badge"], font=f, fill=OAT + (255,))

    # --- outro card
    subtitle_bottom = SAFE_BOTTOM - 20
    if o["outro"]:
        card_top, card_bot = 280, 760  # high enough to clear the product in the lower half
        card = (LEFT, card_top, SAFE_RIGHT, card_bot)
        _shadowed(img, card, 40, CREAM + (240,), shadow_alpha=80, blur=26)
        cx0 = LEFT + 48
        if o["shop"]:
            d.text((cx0, card_top + 40), o["shop"], font=font(34, "medium"), fill=BROWN + (190,))
        name_f = font(70, "black")
        name_lines = wrap_text(o["name"] or "", name_f, SAFE_RIGHT - LEFT - 96)[:2]
        y = card_top + (96 if o["shop"] else 50)
        for ln in name_lines:
            d.text((cx0, y), ln, font=name_f, fill=BROWN + (255,))
            y += 92
        if o["price"]:
            num = o["price"].replace("元", "").strip()
            d.text((cx0, y + 6), "¥", font=font(54, "bold"), fill=(201, 139, 58, 255))
            d.text((cx0 + 44, y - 18), num, font=font(110, "black"), fill=(201, 139, 58, 255))
            y += 130
        if o["promo"]:
            pf = font(44, "bold")
            pw = pf.getlength(o["promo"])
            pbox = (cx0, y + 10, cx0 + int(pw) + 60, y + 10 + 78)
            d.rounded_rectangle(pbox, radius=39, fill=BROWN + (255,))
            d.text((cx0 + 30, y + 21), o["promo"], font=pf, fill=OAT + (255,))
        subtitle_bottom = SAFE_BOTTOM - 20

    # --- subtitle (centered within safe width, above bottom UI zone)
    if o["subtitle"]:
        f = font(52, "bold")
        max_w = SAFE_RIGHT - LEFT - 40
        lines = balanced_wrap(o["subtitle"], f, max_w)[:2]
        line_h = 74
        block_h = line_h * len(lines) + 36
        y0 = subtitle_bottom - block_h
        widest = max(f.getlength(ln) for ln in lines)
        center = (LEFT + SAFE_RIGHT) // 2
        box = (int(center - widest / 2 - 36), y0, int(center + widest / 2 + 36), y0 + block_h)
        pill = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ImageDraw.Draw(pill).rounded_rectangle(box, radius=28, fill=(30, 20, 12, 120))
        img.alpha_composite(pill)
        for i, ln in enumerate(lines):
            lw = f.getlength(ln)
            x = center - lw / 2
            ty = y0 + 14 + i * line_h
            d.text((x, ty), ln, font=f, fill=(255, 255, 255, 255), stroke_width=2, stroke_fill=(40, 25, 10, 160))
    return img


def overlay_has_content(shot, is_last: bool) -> bool:
    return bool(shot.overlay_badge_text) or bool(is_last or shot.shot_type == "outro")
