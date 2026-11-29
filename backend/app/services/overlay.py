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
SAFE_RIGHT = int(W * 0.85)      # x beyond this may be covered by like/comment buttons in the lower half
SAFE_BOTTOM = int(H * 0.82)     # y beyond this may be covered by captions/nav
LEFT = 64
BROWN = (74, 50, 34)
OAT = (239, 231, 221)
CREAM = (250, 248, 245)
OVERLAY_VERSION = 5


def _theme_for(name: str, category: str = "") -> dict:
    """Pick a subtle, appetizing color palette matching the product instead of one fixed brown card."""
    text = f"{name or ''}{category or ''}"
    if any(w in text for w in ("抹茶", "青提", "青柠", "绿茶", "碧螺春", "薄荷", "牛油果", "开心果")):
        return {
            "card": (252, 250, 245, 238),
            "border": (104, 138, 84, 72),
            "shadow": (28, 42, 24, 54),
            "dot": (64, 118, 52, 255),
            "shop": (74, 94, 64, 235),
            "title": (36, 48, 32, 255),
            "price": (192, 122, 38, 255),
            "tag_bg": (231, 242, 224, 255),
            "tag_fg": (52, 102, 42, 255),
            "chip_bg": (242, 246, 238, 255),
            "chip_border": (104, 138, 84, 68),
            "chip_fg": (58, 82, 48, 240),
            "badge_bg": (52, 92, 46, 232),
            "badge_fg": (244, 248, 240, 255),
        }
    if any(w in text for w in ("柠檬", "香橙", "橙", "芒果", "西柚", "百香果", "桃", "草莓", "果茶", "气泡")):
        return {
            "card": (254, 251, 244, 238),
            "border": (208, 152, 64, 76),
            "shadow": (52, 36, 16, 54),
            "dot": (214, 132, 36, 255),
            "shop": (118, 82, 42, 235),
            "title": (56, 38, 22, 255),
            "price": (206, 112, 28, 255),
            "tag_bg": (252, 240, 214, 255),
            "tag_fg": (156, 86, 18, 255),
            "chip_bg": (252, 246, 234, 255),
            "chip_border": (208, 152, 64, 70),
            "chip_fg": (112, 74, 34, 240),
            "badge_bg": (152, 86, 26, 232),
            "badge_fg": (255, 248, 236, 255),
        }
    return {
        "card": (252, 249, 244, 238),
        "border": (146, 110, 78, 70),
        "shadow": (40, 25, 10, 56),
        "dot": (148, 92, 46, 255),
        "shop": (106, 78, 56, 235),
        "title": (58, 38, 24, 255),
        "price": (196, 126, 44, 255),
        "tag_bg": (244, 235, 224, 255),
        "tag_fg": (106, 66, 36, 255),
        "chip_bg": (248, 242, 234, 255),
        "chip_border": (146, 110, 78, 66),
        "chip_fg": (94, 66, 46, 240),
        "badge_bg": BROWN + (232,),
        "badge_fg": OAT + (255,),
    }


def overlay_inputs(shot, brief, is_last: bool) -> dict:
    points = [p.strip() for p in (getattr(brief, "selling_points", None) or []) if isinstance(p, str) and 2 <= len(p.strip()) <= 8][:3]
    return {
        "v": OVERLAY_VERSION,
        "subtitle": shot.subtitle_text or "",
        "badge": shot.overlay_badge_text or "",
        "outro": bool(is_last or shot.shot_type == "outro"),
        "name": brief.name if brief else "",
        "category": getattr(brief, "category", "") if brief else "",
        "price": brief.price_text if brief else "",
        "promo": brief.promo_text if brief else "",
        "shop": brief.shop_name if brief else "",
        "points": points,
    }


def overlay_path(shot_id: str, inputs: dict) -> Path:
    return STORAGE_DIR / "overlays" / f"{shot_id}_{short_hash(inputs)}.png"


def ensure_overlay(shot, brief, is_last: bool, with_subtitle: bool = True, *, badge: str | None = None) -> Path:
    """with_subtitle=False -> the "frame" layer (badge / outro card) burned into renders;
    subtitles are rendered separately as animated ASS (services/subtitles.py)."""
    inputs = overlay_inputs(shot, brief, is_last)
    if not with_subtitle:
        inputs["subtitle"] = ""
    if badge is not None:
        inputs["badge"] = badge
    path = overlay_path(shot.id, inputs)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        render_overlay(inputs).save(path)
    return path


def _shadowed(img: Image.Image, box, radius, fill, shadow_alpha=60, blur=18, offset=8,
              shadow_rgb=(40, 25, 10), outline=None, outline_width=0):
    sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
    x0, y0, x1, y1 = box
    ImageDraw.Draw(sh).rounded_rectangle([x0, y0 + offset, x1, y1 + offset], radius=radius, fill=shadow_rgb + (shadow_alpha,))
    img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(blur)))
    card = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(card).rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=outline_width)
    img.alpha_composite(card)


def render_overlay(o: dict) -> Image.Image:
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    theme = _theme_for(o.get("name", ""), o.get("category", ""))

    # --- top-left badge capsule (used mainly in sound-only mode or custom badges)
    if o["badge"] and not o["outro"]:
        f = font(42, "bold")
        tw = f.getlength(o["badge"])
        box = (LEFT, 290, LEFT + int(tw) + 64, 290 + 82)
        _shadowed(img, box, 41, theme["badge_bg"], shadow_alpha=48, blur=16, offset=6, shadow_rgb=theme["shadow"][:3])
        d = ImageDraw.Draw(img)
        d.text((LEFT + 32, 290 + 14), o["badge"], font=f, fill=theme["badge_fg"])

    # --- compact, symmetric, auto-height outro card in the upper clean safe zone
    subtitle_bottom = SAFE_BOTTOM - 20
    if o["outro"]:
        x0, x1 = 84, W - 84
        px = x0 + 52
        inner_w = x1 - x0 - 104
        card_top = 235

        has_top_row = bool(o["shop"] or o["promo"])
        name_f = font(66, "black")
        price_num = (o["price"] or "").replace("元", "").replace("¥", "").replace("￥", "").strip()
        yen_f = font(46, "bold")
        num_f = font(92, "black")
        price_w = (int(yen_f.getlength("¥")) + 8 + int(num_f.getlength(price_num))) if price_num else 0
        name_max_w = inner_w - (price_w + 28 if price_w else 0)
        name_lines = wrap_text(o["name"] or "", name_f, max(280, name_max_w))[:2]

        points = [p for p in (o.get("points") or []) if p and p != o.get("promo")][:3]
        cf = font(30, "medium")
        visible_chips: list[tuple[str, int]] = []
        used_w = 0
        for ch in points:
            cw = int(cf.getlength(ch)) + 36
            if visible_chips and used_w + 16 + cw > inner_w:
                break
            visible_chips.append((ch, cw))
            used_w += (16 if visible_chips and len(visible_chips) > 1 else 0) + cw

        # Compute exact compact height (zero awkward dead space)
        y_cursor = card_top + 38
        top_row_y = y_cursor
        if has_top_row:
            y_cursor += 68
        name_row_y = y_cursor + 4
        name_block_h = max(92, len(name_lines) * 82)
        y_cursor = name_row_y + name_block_h
        div_y = y_cursor + 18
        if visible_chips:
            y_cursor = div_y + 26 + 54 + 34
        else:
            y_cursor += 34
        card_bot = y_cursor

        _shadowed(
            img, (x0, card_top, x1, card_bot), 42, theme["card"],
            shadow_alpha=theme["shadow"][3], blur=28, offset=12,
            shadow_rgb=theme["shadow"][:3], outline=theme["border"], outline_width=2,
        )
        d = ImageDraw.Draw(img)

        if has_top_row:
            if o["shop"]:
                dot_y = top_row_y + 20
                d.ellipse([px, dot_y - 8, px + 16, dot_y + 8], fill=theme["dot"])
                d.text((px + 28, top_row_y), o["shop"], font=font(34, "bold"), fill=theme["shop"])
            if o["promo"]:
                pf = font(28, "bold")
                pw = int(pf.getlength(o["promo"]))
                tx1 = x1 - 52
                tx0 = tx1 - pw - 40
                d.rounded_rectangle([tx0, top_row_y - 2, tx1, top_row_y + 44], radius=22, fill=theme["tag_bg"])
                d.text((tx0 + 20, top_row_y + 6), o["promo"], font=pf, fill=theme["tag_fg"])

        ny = name_row_y + (8 if len(name_lines) == 1 else 0)
        for ln in name_lines:
            d.text((px, ny), ln, font=name_f, fill=theme["title"])
            ny += 82

        if price_num:
            num_w = int(num_f.getlength(price_num))
            yen_w = int(yen_f.getlength("¥"))
            num_x = x1 - 52 - num_w
            yen_x = num_x - yen_w - 8
            d.text((yen_x, name_row_y + 24), "¥", font=yen_f, fill=theme["price"])
            d.text((num_x, name_row_y - 10), price_num, font=num_f, fill=theme["price"])

        if visible_chips:
            d.line([(px, div_y), (x1 - 52, div_y)], fill=theme["border"][:3] + (44,), width=2)
            cx = px
            cy = div_y + 26
            for ch, cw in visible_chips:
                d.rounded_rectangle([cx, cy, cx + cw, cy + 54], radius=27, fill=theme["chip_bg"], outline=theme["chip_border"], width=1)
                d.text((cx + 18, cy + 10), ch, font=cf, fill=theme["chip_fg"])
                cx += cw + 16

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
