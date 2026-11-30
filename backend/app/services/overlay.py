"""Pillow artwork for shot previews and the shared preview/export compositor."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from PIL import Image, ImageColor, ImageDraw, ImageFilter
from PIL.PngImagePlugin import PngInfo

from ..config import STORAGE_DIR
from ..framing import AspectRatio, LANDSCAPE, PORTRAIT, frame_size
from .fonts import balanced_wrap, font, wrap_text
from .media import short_hash

W, H = 1080, 1920
SAFE_RIGHT = int(W * 0.85)      # x beyond this may be covered by like/comment buttons in the lower half
SAFE_BOTTOM = int(H * 0.82)     # y beyond this may be covered by captions/nav
LEFT = 64
BROWN = (74, 50, 34)
OAT = (239, 231, 221)
CREAM = (250, 248, 245)
OVERLAY_VERSION = 7
INK = (32, 22, 18)
IVORY = (255, 248, 230)


@dataclass(frozen=True)
class Layer:
    path: Path
    box: tuple[int, int, int, int]  # left, top, width, height in the composition's design coordinates
    start: float = 0.0
    end: float | None = None
    rise: int = 38
    intro_scale: float = 1.0


def blend(a: tuple, b: tuple, t: float) -> tuple:
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def brand_palette(color: str) -> tuple[tuple[int, int, int], tuple[int, int, int]]:
    brand = ImageColor.getrgb(color) if re.fullmatch(r"#[0-9a-fA-F]{6}", color or "") else (90, 55, 38)
    return brand, blend(brand, IVORY, 0.60)


def fit_lines(text: str, size: int, width: int, rows: int, weight: str = "black"):
    """Fit the supplied copy without clipping, including for long shop and product names."""
    for pt in range(size, 11, -2):
        f = font(pt, weight)
        lines = wrap_text(text, f, width)
        if len(lines) <= rows:
            return f, lines
    return f, lines


def save_image(path: Path, img: Image.Image, metadata: dict | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    info = PngInfo()
    for key, value in (metadata or {}).items():
        info.add_itxt(key, json.dumps(value, ensure_ascii=False))
    tmp = path.with_suffix(f".{uuid4().hex}.part.png")
    try:
        img.save(tmp, pnginfo=info)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def read_metadata(path: Path, key: str) -> dict:
    with Image.open(path) as img:
        return json.loads(img.info.get(key, "{}"))


def artwork_layer(image: Image.Image, kind: str, key: str, at: tuple[int, int], start: float,
                  end: float | None = None, rise: int = 38, intro_scale: float = 1.0) -> Layer:
    path = STORAGE_DIR / "overlays" / f"{kind}_{key}.png"
    if not path.exists():
        save_image(path, image)
    return Layer(path, (*at, *image.size), start, end, rise, intro_scale)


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


def launch_label(brief) -> bool:
    return bool(re.search(r"刚上新|全新上市|新品|新上市|上新", getattr(brief, "raw_prompt", "") or ""))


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
        "new": launch_label(brief),
        "shop": brief.shop_name if brief else "",
        "points": points,
    }


def overlay_path(shot_id: str, inputs: dict) -> Path:
    return STORAGE_DIR / "overlays" / f"{shot_id}_{short_hash(inputs)}.png"


def ensure_overlay(shot, brief, is_last: bool, with_subtitle: bool = True, *, badge: str | None = None,
                   aspect_ratio: AspectRatio = PORTRAIT) -> Path:
    """with_subtitle=False -> the "frame" layer (badge / outro card) burned into renders;
    subtitles are rendered separately as animated ASS (services/subtitles.py)."""
    inputs = overlay_inputs(shot, brief, is_last)
    if not with_subtitle:
        inputs["subtitle"] = ""
    if badge is not None:
        inputs["badge"] = badge
    if aspect_ratio == LANDSCAPE:
        inputs["aspect_ratio"] = aspect_ratio
    path = overlay_path(shot.id, inputs)
    if not path.exists():
        artwork = render_overlay(inputs)
        if aspect_ratio == LANDSCAPE:
            w, h = frame_size(aspect_ratio)
            wide = Image.new("RGBA", (w, h))
            for artwork_part, bottom in ((artwork.crop((0, 0, W, H // 2)), False),
                                         (artwork.crop((0, H // 2, W, H)), True)):
                if bounds := artwork_part.getbbox():
                    artwork_part = artwork_part.crop(bounds)
                    x = (w - artwork_part.width) // 2 if bottom else 68
                    wide.alpha_composite(artwork_part, (x, h - 110 - artwork_part.height if bottom else 72))
            artwork = wide
        save_image(path, artwork, {"film": {
            key: inputs[key] for key in ("name", "price", "promo", "badge", "outro", "new")
        }})
    return path


def hook_layers(facts: dict, color: str, end: float, *, aspect_ratio: AspectRatio = PORTRAIT) -> list[Layer]:
    brand, accent = brand_palette(color)
    name = facts["name"].strip()
    promo = (facts.get("promo") or "").strip()
    label = promo or ("新品上市" if facts.get("new") else "")
    if facts.get("new") and promo and "新品" not in promo:
        label = f"新品 · {promo}"

    w, _ = frame_size(aspect_ratio)
    landscape = aspect_ratio == LANDSCAPE
    shade = Image.new("RGBA", (w, 355 if landscape else 630), blend(brand, INK, 0.82))
    # Fade through the top third while leaving the product's central and lower detail clear.
    ramp = Image.new("L", (1, 7))
    ramp.putdata([122, 180, 195, 168, 95, 32, 0])
    shade.putalpha(ramp.resize(shade.size, Image.Resampling.BICUBIC))
    layers = [artwork_layer(shade, "hook_shade", short_hash(OVERLAY_VERSION, color, shade.size), (0, 0),
                            0.0, end, rise=0)]

    title_width = 984
    size = 94 if landscape else 142 if len(name) <= 6 else 126
    f, lines = fit_lines(name, size, title_width - 42, 2)
    line_height = f.size + 4
    title_top = 76 if landscape else 156
    img = Image.new("RGBA", (title_width, line_height * len(lines) + 28))
    shadow = Image.new("RGBA", img.size)
    shadow_draw, title_draw = ImageDraw.Draw(shadow), ImageDraw.Draw(img)
    for index, line in enumerate(lines):
        y = 9 + index * line_height
        shadow_draw.text((title_width // 2, y + 6), line, font=f, fill=(19, 12, 9, 180),
                         anchor="mt", stroke_width=4)
        title_draw.text((title_width // 2, y), line, font=f, fill=IVORY, anchor="mt")
    shadow = shadow.filter(ImageFilter.GaussianBlur(8))
    shadow.alpha_composite(img)
    layers.append(artwork_layer(shadow, "hook_title", short_hash(OVERLAY_VERSION, name, size),
                                ((w - title_width) // 2, title_top), 0.03, end, rise=42, intro_scale=0.94))

    if label:
        label_f, labels = fit_lines(label, 44, 740, 1, "bold")
        width = round(label_f.getlength(labels[0])) + 100
        pill = Image.new("RGBA", (width, 104))
        _shadowed(pill, (14, 8, width - 15, 80), 36, accent, shadow_alpha=140, blur=11, offset=7)
        ImageDraw.Draw(pill).text((width // 2, 44), labels[0], font=label_f, fill=INK, anchor="mm")
        layers.append(artwork_layer(pill, "hook_promo", short_hash(OVERLAY_VERSION, label, color),
                                    ((w - width) // 2, title_top + img.height + 9), 0.20, end,
                                    rise=35, intro_scale=0.72))
    return layers


def price_layer(price: str, promo: str, color: str, start: float, end: float) -> Layer:
    brand, accent = brand_palette(color)
    num = re.fullmatch(r"\s*(?:[¥￥]\s*)?(\d+(?:\.\d+)?)\s*(?:元)?\s*", price)
    value = num[1] if num else (price or promo)
    suffix = promo if price else ""
    f, lines = fit_lines(value, 134 if num else 74, 342 if num else 414, 1)
    pf, labels = fit_lines(suffix, 40, 414, 1, "bold")
    price_text = lines[0]
    num_w = round(f.getlength(price_text)) + (65 if num else 0)
    label_w = round(pf.getlength(labels[0])) if suffix else 0
    width = max(252, num_w, label_w) + 66
    height = 186 + (77 if suffix else 0)
    img = Image.new("RGBA", (width + 28, height + 36))
    body = blend(brand, INK, 0.68)
    _shadowed(img, (14, 12, width + 14, height + 12), 34, body,
              shadow_alpha=125, blur=9, offset=9, outline=accent, outline_width=2)
    d = ImageDraw.Draw(img)
    if num:
        d.text((44, 147), "¥", font=font(62, "bold"), fill=accent, anchor="ls")
    d.text((108 if num else 45, 147), price_text, font=f, fill=IVORY, anchor="ls")
    if suffix:
        d.rounded_rectangle((15, 185, width + 13, height + 11), radius=31, fill=accent)
        d.rectangle((15, 185, width + 13, 213), fill=accent)
        d.text((45, 225), labels[0], font=pf, fill=INK, anchor="lm")
    key = short_hash(OVERLAY_VERSION, price, promo, color)
    return artwork_layer(img, "offer", key, (58, 171), start, end, rise=50)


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
