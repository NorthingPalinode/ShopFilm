"""The single shop profile and its generated end card."""
from __future__ import annotations

import io
import json
import re
import subprocess
from hashlib import sha256
from pathlib import Path
from threading import RLock
from uuid import uuid4

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps
from pydantic import BaseModel, Field

from ..config import MAX_TOTAL, STORAGE_DIR
from ..framing import AspectRatio, LANDSCAPE, PORTRAIT, frame_size
from .media import FFmpegError, run_ffmpeg, short_hash
from .overlay import (
    INK, IVORY, Layer, _shadowed, artwork_layer, blend, brand_palette,
    fit_lines, read_metadata, save_image as save_png,
)

SHOP_DIR = STORAGE_DIR / "shop"
PROFILE_PATH = SHOP_DIR / "profile.json"
CARD_SECONDS = 3
CARD_VERSION = 5
MAX_IMAGE_BYTES = 12 * 1024 * 1024
_lock = RLock()


class ShopSettings(BaseModel):
    name: str = Field(default="", max_length=50)
    branch: str = Field(default="", max_length=50)
    address: str = Field(default="", max_length=100)
    hours: str = Field(default="", max_length=60)
    tagline: str = Field(default="", max_length=70)
    brand_color: str = Field(default="#5A3726", pattern=r"^#[0-9a-fA-F]{6}$")
    auto_end_card: bool = False


def _profile() -> dict:
    settings = ShopSettings().model_dump() | {"logo_url": None, "qr_url": None}
    try:
        return settings | json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return settings


def load() -> dict:
    return _profile() | {"end_card_seconds": CARD_SECONDS, "max_shots_duration": MAX_TOTAL - CARD_SECONDS}


def update(values: dict) -> dict:
    with _lock:
        data = _profile() | {k: v.strip() if isinstance(v, str) else v for k, v in values.items()}
        if data["auto_end_card"] and not data["name"]:
            raise ValueError("请先填写店名，再开启门店卡")
        SHOP_DIR.mkdir(parents=True, exist_ok=True)
        tmp = PROFILE_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(PROFILE_PATH)
        return load()


def _brand_color(image: Image.Image) -> str:
    sample = Image.new("RGB", image.size, "white")
    sample.paste(image, mask=image.getchannel("A"))
    sample.thumbnail((96, 96))
    histogram = sample.quantize(colors=12).convert("RGB").getcolors(16) or []
    colors = sorted(histogram, reverse=True)
    for _, color in colors:
        if max(color) - min(color) >= 24 and min(color) < 220:
            return "#" + "".join(f"{channel:02X}" for channel in color)
    return "#5A3726"


def save_image(kind: str, data: bytes) -> dict:
    with Image.open(io.BytesIO(data)) as original:
        if original.width * original.height > 24_000_000:
            raise ValueError("图片尺寸过大")
        image = ImageOps.exif_transpose(original).convert("RGBA")
    image.thumbnail((1000, 1000), Image.Resampling.NEAREST if kind == "qr" else Image.Resampling.LANCZOS)
    SHOP_DIR.mkdir(parents=True, exist_ok=True)
    path = SHOP_DIR / f"{kind}_{sha256(data).hexdigest()[:16]}.png"
    if not path.exists():
        with _lock:
            tmp = path.with_suffix(".tmp")
            image.save(tmp, format="PNG")
            tmp.replace(path)
    values = {f"{kind}_url": f"/media/shop/{path.name}"}
    if kind == "logo":
        values["brand_color"] = _brand_color(image)
    return update(values)


def active_card(profile: dict | None = None) -> dict | None:
    data = load() if profile is None else profile
    return data if data.get("name") and data.get("auto_end_card") else None


def draw_card(data: dict, is_mock: bool = False, *, aspect_ratio: AspectRatio = PORTRAIT) -> Path:
    """Build the backdrop and carry the render job's shop snapshot to the compositor."""
    size = frame_size(aspect_ratio)
    key = short_hash(CARD_VERSION, data, is_mock, aspect_ratio) if aspect_ratio == LANDSCAPE else short_hash(CARD_VERSION, data, is_mock)
    out = SHOP_DIR / f"card_{key}.png"
    if out.exists():
        return out
    brand, _ = brand_palette(data.get("brand_color", ""))
    light = Image.linear_gradient("L").rotate(33, resample=Image.Resampling.BICUBIC)
    light = light.crop((45, 45, 211, 211)).resize(size, Image.Resampling.BICUBIC)
    paper = ImageOps.colorize(light, blend(brand, INK, 0.91), blend(brand, INK, 0.12))
    # Subtle luminance dither keeps the dark gradient smooth through 8-bit output.
    grain = Image.effect_noise(size, 3.3)
    paper = ImageChops.add(paper, Image.merge("RGB", (grain, grain, grain)), offset=-128)
    if is_mock:
        from .providers.image import draw_mock_badge

        draw_mock_badge(paper)
    save_png(out, paper, {"shop": data})
    return out


def product_frame(source: Path | None, source_key: str, is_still: bool) -> Path | None:
    if not source or not source.is_file():
        return None
    out = STORAGE_DIR / "overlays" / f"shop_frame_{short_hash(CARD_VERSION, source_key, source)}.png"
    if out.is_file():
        return out
    tmp = out.with_suffix(f".{uuid4().hex}.part.png")
    try:
        if is_still:
            with Image.open(source) as image:
                save_png(out, ImageOps.exif_transpose(image).convert("RGB"))
        else:
            out.parent.mkdir(parents=True, exist_ok=True)
            run_ffmpeg(["-threads", "2", "-i", str(source), "-map", "0:v:0", "-frames:v", "1",
                        "-vf", "scale='min(1080,iw)':-2:flags=lanczos", "-threads", "1", str(tmp)], timeout=15)
            tmp.replace(out)
        return out
    except (FFmpegError, OSError, subprocess.TimeoutExpired):
        return None
    finally:
        tmp.unlink(missing_ok=True)


def photo_backdrop(backdrop: Path, frame: Path, color: str, is_mock: bool, *,
                   aspect_ratio: AspectRatio = PORTRAIT) -> Path:
    out = SHOP_DIR / f"photo_{short_hash(CARD_VERSION, backdrop.stem, frame.stem)}.png"
    if not out.exists():
        brand, _ = brand_palette(color)
        w, h = frame_size(aspect_ratio)
        with Image.open(frame) as im:
            photo = ImageOps.fit(im.convert("RGB"), (w // 2, h // 2)).filter(ImageFilter.GaussianBlur(26))
        tint = Image.new("RGB", photo.size, blend(brand, INK, 0.78))
        ramp = Image.new("L", (1, 5))
        ramp.putdata([220, 188, 160, 196, 225])
        paper = Image.composite(tint, photo, ramp.resize(photo.size, Image.Resampling.BICUBIC))
        paper = paper.resize((w, h), Image.Resampling.BICUBIC)
        if is_mock:
            from .providers.image import draw_mock_badge

            draw_mock_badge(paper)
        save_png(out, paper)
    return out


def _asset(data: dict, kind: str, side: int) -> Image.Image | None:
    name = (data.get(f"{kind}_url") or "").strip()
    if not name:
        return None
    try:
        with Image.open(SHOP_DIR / Path(name).name) as im:
            method = Image.Resampling.NEAREST if kind == "qr" else Image.Resampling.LANCZOS
            return ImageOps.contain(im.convert("RGBA"), (side, side), method)
    except OSError:
        return None


def _detail_icon(draw: ImageDraw.ImageDraw, kind: str, x: int, y: int, color: tuple) -> None:
    if kind == "address":
        draw.arc((x + 4, y, x + 28, y + 25), 146, 394, fill=color, width=3)
        draw.line([(x + 5, y + 17), (x + 16, y + 31), (x + 27, y + 17)], fill=color, width=3, joint="curve")
        draw.ellipse((x + 12, y + 7, x + 20, y + 15), outline=color, width=2)
    else:
        draw.ellipse((x + 1, y + 1, x + 31, y + 31), outline=color, width=3)
        draw.line([(x + 16, y + 7), (x + 16, y + 17), (x + 23, y + 21)], fill=color, width=3, joint="curve")


def card_layers(backdrop: Path, facts: dict, frame: Path | None = None, *,
                aspect_ratio: AspectRatio = PORTRAIT) -> list[Layer]:
    data = read_metadata(backdrop, "shop")
    if not data:
        return []
    brand, accent = brand_palette(data.get("brand_color", ""))
    accent = blend(accent, IVORY, 0.22)
    groups: list[tuple[str, Image.Image, int]] = []

    def copy(values: dict, key: str) -> str:
        value = " ".join((values.get(key) or "").split())
        return "" if re.fullmatch(r"\{\{[^{}]+\}\}", value) else value

    def text_row(kind: str, value: str, size: int, weight: str, ink: tuple, gap: int) -> None:
        if value:
            f, lines = fit_lines(value, size, 824, 1, weight)
            img = Image.new("RGBA", (840, size + 10))
            ImageDraw.Draw(img).text((420, img.height // 2), lines[0], font=f, fill=ink, anchor="mm")
            groups.append((kind, img, gap))

    if logo := _asset(data, "logo", 174):
        badge = Image.new("RGBA", (182, 182), IVORY)
        badge.alpha_composite(logo, ((182 - logo.width) // 2, (182 - logo.height) // 2))
        mask = Image.new("L", (182 * 3, 182 * 3))
        ImageDraw.Draw(mask).ellipse((0, 0, mask.width - 1, mask.height - 1), fill=255)
        badge.putalpha(mask.resize(badge.size, Image.Resampling.LANCZOS))
        ImageDraw.Draw(badge).ellipse((1, 1, 180, 180), outline=accent, width=3)
        groups.append(("logo", badge, 0))

    name, branch = (copy(data, k) for k in ("name", "branch"))
    text_row("name", name, 92, "black", IVORY, 9)
    text_row("branch", branch, 37, "bold", accent, 0)
    if name or branch:
        rule = Image.new("RGBA", (218, 4))
        draw = ImageDraw.Draw(rule)
        draw.line((0, 2, 217, 2), fill=accent + (125,), width=2)
        draw.rounded_rectangle((87, 0, 130, 3), radius=2, fill=accent)
        groups.append(("rule", rule, 14))

    if frame:
        photo = Image.new("RGBA", (876, 724))
        _shadowed(photo, (30, 15, 845, 688), 42, accent, shadow_alpha=165, blur=19, offset=12)
        with Image.open(frame) as im:
            bitmap = ImageOps.fit(im.convert("RGB"), (810, 668), Image.Resampling.LANCZOS, centering=(0.5, 0.60))
        mask = Image.new("L", bitmap.size)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, bitmap.width - 1, bitmap.height - 1), radius=39, fill=255)
        photo.paste(bitmap, (33, 18), mask)
        groups.append(("photo", photo, 9))

    product, price, promo = (copy(facts, k) for k in ("name", "price", "promo"))
    if product or price:
        match = re.fullmatch(r"[¥￥]?\s*(\d+(?:\.\d+)?)\s*元?", price)
        price = f"¥{match[1]}" if match else price
        price_f, prices = fit_lines(price, 82, 300 if product else 824, 1)
        price_width = price_f.getlength(prices[0]) if price else 0
        gap = 32 if product and price else 0
        product_f, products = fit_lines(product, 60, int(824 - price_width - gap), 1, "bold")
        side = (840 - product_f.getlength(products[0]) - price_width - gap) / 2
        offer = Image.new("RGBA", (840, 98 if price else 74))
        draw = ImageDraw.Draw(offer)
        if product:
            draw.text((side, offer.height // 2), products[0], font=product_f, fill=IVORY, anchor="lm")
        if price:
            draw.text((840 - side, offer.height // 2 - 1), prices[0], font=price_f, fill=accent, anchor="rm")
        groups.append(("product", offer, 0 if frame else 15))

    if promo:
        pf, promos = fit_lines(promo, 36, 725, 1, "bold")
        pill = Image.new("RGBA", (round(pf.getlength(promos[0])) + 64, 58))
        draw = ImageDraw.Draw(pill)
        draw.rounded_rectangle((0, 0, pill.width - 1, pill.height - 1), radius=29, fill=accent)
        draw.text((pill.width // 2, 29), promos[0], font=pf, fill=blend(brand, INK, 0.70), anchor="mm")
        groups.append(("promo", pill, 1))

    for kind in ("address", "hours"):
        if value := copy(data, kind):
            f, lines = fit_lines(value, 37, 744, 2 if kind == "address" else 1, "medium")
            line_h = f.size + 6
            text_width = max(f.getlength(line) for line in lines)
            detail = Image.new("RGBA", (round(text_width) + 48, line_h * len(lines) + 4))
            draw = ImageDraw.Draw(detail)
            _detail_icon(draw, kind, 1, (line_h - 32) // 2, accent)
            for i, line in enumerate(lines):
                draw.text((48, line_h // 2 + i * line_h + 1), line, font=f, fill=IVORY, anchor="lm")
            groups.append((kind, detail, 13 if kind == "address" else 5))

    tagline, qr = copy(data, "tagline"), _asset(data, "qr", 98)
    if qr:
        footer = Image.new("RGBA", (810, 120))
        qr_x = footer.width - 120 if tagline else (footer.width - 120) // 2
        draw = ImageDraw.Draw(footer)
        draw.rounded_rectangle((qr_x, 0, qr_x + 119, 119), radius=8, fill="white")
        footer.alpha_composite(qr, (qr_x + (120 - qr.width) // 2, (120 - qr.height) // 2))
        if tagline:
            f, lines = fit_lines(tagline, 38, qr_x - 24, 2, "medium")
            for i, line in enumerate(lines):
                y = 60 + (i - (len(lines) - 1) / 2) * (f.size + 6)
                draw.text((qr_x // 2 - 6, y), line, font=f, fill=accent, anchor="mm")
        groups.append(("footer", footer, 10))
    else:
        text_row("tagline", tagline, 39, "medium", accent, 13)

    w, h = frame_size(aspect_ratio)
    split_photo = aspect_ratio == LANDSCAPE and frame is not None
    top, bottom = round(h * 0.08) + 4, round(h * 0.88)
    height = sum(bitmap.height + gap for kind, bitmap, gap in groups if not (split_photo and kind == "photo"))
    y = top + (bottom - top - height) // 2
    layers = []
    for i, (kind, image, gap) in enumerate(groups):
        if split_photo and kind == "photo":
            left, y_item = (w * 3 // 2 - image.width) // 2, (h - image.height) // 2
        else:
            y += gap
            left, y_item = ((w // 2 if split_photo else w) - image.width) // 2, y
            y += image.height
        key = short_hash(CARD_VERSION, backdrop.stem, facts, frame.stem if frame else "", kind)
        layers.append(artwork_layer(image, f"shop_{kind}", key, (left, y_item),
                                    0.05 + i * 0.15, rise=max(0, min(32, bottom - y_item - image.height))))
    return layers
