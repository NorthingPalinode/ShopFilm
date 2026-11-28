"""The single shop profile and its generated end card."""
from __future__ import annotations

import io
import json
import re
from hashlib import sha256
from pathlib import Path
from threading import RLock

from PIL import Image, ImageDraw, ImageOps
from pydantic import BaseModel, Field

from ..config import STORAGE_DIR
from .fonts import font, wrap_text
from .media import short_hash

SHOP_DIR = STORAGE_DIR / "shop"
PROFILE_PATH = SHOP_DIR / "profile.json"
CARD_SECONDS = 2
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


def load() -> dict:
    settings = ShopSettings().model_dump() | {"logo_url": None, "qr_url": None}
    try:
        return settings | json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return settings


def update(values: dict) -> dict:
    with _lock:
        data = load() | {k: v.strip() if isinstance(v, str) else v for k, v in values.items()}
        if data["auto_end_card"] and not data["name"]:
            raise ValueError("请先填写店名，再开启门店卡")
        SHOP_DIR.mkdir(parents=True, exist_ok=True)
        tmp = PROFILE_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(PROFILE_PATH)
        return data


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


def draw_card(data: dict, is_mock: bool = False) -> Path:
    out = SHOP_DIR / f"card_{short_hash('v1', data, is_mock)}.png"
    if out.exists():
        return out
    w, h = 1080, 1920
    paper = Image.new("RGB", (w, h), "#F7F2EC")
    draw = ImageDraw.Draw(paper)
    color = data["brand_color"] if re.fullmatch(r"#[0-9a-fA-F]{6}", data["brand_color"]) else "#5A3726"
    draw.rectangle((0, 0, w, 658), fill=color)
    draw.rounded_rectangle((67, 250, 1013, 1663), radius=58, fill="#FFFDFA")

    def paste_asset(url: str | None, size: tuple[int, int], at: tuple[int, int]) -> bool:
        path = SHOP_DIR / Path(url or "").name
        if not url or not path.is_file():
            return False
        with Image.open(path) as asset:
            bitmap = ImageOps.contain(asset.convert("RGBA"), size, Image.Resampling.NEAREST)
            x, y = at
            paper.paste(bitmap, (x + (size[0] - bitmap.width) // 2, y + (size[1] - bitmap.height) // 2), bitmap)
        return True

    draw.rounded_rectangle((420, 353, 660, 593), radius=52, fill="#F3E6D8")
    if not paste_asset(data.get("logo_url"), (196, 196), (442, 375)):
        draw.text((540, 474), data["name"][:1], font=font(104, "black"), fill="#5A3726", anchor="mm")

    def lines(text: str, pt: int, y: int, color: str = "#66503F", weight: str = "regular", count: int = 2) -> int:
        f = font(pt, weight)
        for line in wrap_text(text, f, 810)[:count]:
            draw.text((540, y), line, font=f, fill=color, anchor="mt")
            y += pt + 17
        return y

    y = lines(data["name"], 83, 661, "#3A2418", "black")
    y = lines(data.get("tagline", ""), 45, y + 20)
    y += 36
    for key in ("branch", "address", "hours"):
        if data.get(key):
            y = lines(data[key], 42, y, count=2)
    if paste_asset(data.get("qr_url"), (300, 300), (624, 1260)):
        draw.text((774, 1570), "扫码查看门店", font=font(34), fill="#66503F", anchor="mt")
    if is_mock:
        from .providers.image import draw_mock_badge

        draw_mock_badge(paper)
    SHOP_DIR.mkdir(parents=True, exist_ok=True)
    paper.save(out)
    return out
