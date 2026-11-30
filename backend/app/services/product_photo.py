"""Reuse a styled product reference across a film's shots."""
from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Literal
from uuid import uuid4
from weakref import WeakValueDictionary

from PIL import Image, ImageEnhance, ImageFilter, ImageOps

from ..config import BASE_DIR, STORAGE_DIR
from ..framing import LANDSCAPE, PORTRAIT, AspectRatio
from . import critic, templates
from .media import short_hash
from .providers.image import ImageProvider

log = logging.getLogger(__name__)
_locks: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()
_defaults = {"drink": "new-light", "dessert": "cake-details", "generic": "retail"}
_ART_VERSION = "studio-photography-v4"
PhotoRatio = Literal["9:16", "16:9", "3:4"]

_CAMPUS_DIRECTION = (
    "晴朗蓝天，绿荫、草坪和浅色校园建筑退到远景。用侧逆光提亮原商品的透光质感，"
    "阳光在微暖或淡粉的桌面落下自然叶影。让靠镜头的叶子或淡粉花瓣在边缘形成自然散景，背景有层次且能辨认校园。"
    "留白里的蓝天与柔焦绿荫相间，避免留成整块空旷天空。"
)


def _template_art(template_id: str | None, pack: str, ratio: PhotoRatio) -> tuple[dict, Path | None]:
    builtin = next((item for item in templates.BUILTINS if item["id"] == template_id), None)
    if builtin is None:
        builtin = next(item for item in templates.BUILTINS if item["id"] == _defaults[pack])
    url = builtin["covers"][LANDSCAPE if ratio == LANDSCAPE else PORTRAIT].lstrip("/")
    frontend = BASE_DIR.parent / "frontend"
    paths = (frontend / directory / url for directory in ("public", "dist"))
    return builtin, next((path for path in paths if path.is_file()), None)


def _local_photo(source: Path, out: Path) -> None:
    with Image.open(source) as original:
        photo = original.convert("RGB")
    # Mild grading improves the reference without changing the product's composition or hue.
    finished = Image.blend(photo, ImageOps.autocontrast(photo, cutoff=0.6, preserve_tone=True), 0.24)
    finished = ImageEnhance.Contrast(finished).enhance(1.04)
    finished = finished.filter(ImageFilter.UnsharpMask(radius=1.4, percent=45, threshold=4))
    finished.save(out, "JPEG", quality=95)


def _style_detail(art: Path, ratio: PhotoRatio, out: Path) -> None:
    # Builtin posters already contain titles. Keep only the photographic part as a model reference.
    with Image.open(art) as image:
        w, h = image.size
        box = (round(w * 0.56), 0, w, h) if ratio == LANDSCAPE else (0, round(h * 0.32), w, h)
        image.convert("RGB").crop(box).save(out, "JPEG", quality=94)


def _prompt(
    template: dict, has_art: bool, ratio: PhotoRatio, lighting: str, *, cover: bool, has_shop: bool,
) -> tuple[str, str]:
    if cover and ratio == LANDSCAPE:
        layout = (
            "把完整商品放在右侧，中心在画面约宽度 70% 处，商品占画面高度约 75–84%，从杯口到杯底都在框内。"
            "左侧宽度约 9–49%、高度 19–64% 是自然的空景。保持同一场景的绿色或中深色柔焦背景，没有醒目的前景物体。"
        )
    elif cover:
        footer = "画面最下方留一条自然略暗的桌面给店铺小字。" if has_shop else ""
        layout = (
            "上方高度约 8–31% 是自然的空景，只见同一场景的柔焦景物。"
            f"完整商品放在中轴偏下，主体从约 34% 到 84% 的高度，底部有落在桌面上的接触阴影。{footer}"
        )
    else:
        layout = "完整商品居中略偏下，占画面高度约 60–72%，杯口、杯底和外轮廓清晰，四周宽松，便于之后从不同机位取景。"
    reference = (
        "图2只用于参考光线方向、明暗色调、桌面和远景、柔焦前景及空气感。按下文指定的画幅重新构图。"
        "不要复制图2的杯子、装饰和配料。画面里的商品只能来自图1。"
        if has_art else ""
    )
    direction = _CAMPUS_DIRECTION if template["id"] == "campus" else f"摄影基调：{lighting}。"
    intent = f"广告摄影照片。{layout}有自然光、近处的光学散景、清楚的商品和同一场景的背景。"
    prompt = (
        f"只生成一张无字摄影照片，{'横屏' if ratio == LANDSCAPE else '竖屏'} {ratio}。画面四边满版、同一个连贯的真实场景。"
        "图1是商品唯一外观标准。沿用图1的商品、外包装、容器形状、比例、材质、本色、层次顺序和可见装饰，禁止新添薄荷、冰块、吸管或配料。"
        "只以图1里最清楚的一份商品为主角，图1拍摄背景或后期文字不属于商品。"
        f"{reference}{direction}{layout}"
        "清晰焦平面落在商品，真实反射、透光和材质纹理；远景和紧贴镜头的边缘前景自然失焦，"
        "预留区仍是连贯真实布景。不要铺色块、贴图拼接、发白渐变、局部糊墙、边框或大面积空白底。"
        "整张图片不绘制任何标题、字母、促销贴片、Logo 或水印，只交付无字摄影底图。"
    )
    return prompt, intent


def _photo_key(provider: ImageProvider, source: Path, ratio: PhotoRatio, template: dict, lighting: str, *settings) -> str:
    model = getattr(provider, "profile", None)
    return short_hash(_ART_VERSION, source.name, ratio, template["id"], lighting, settings,
                      provider.name, provider.model, getattr(model, "id", ""), getattr(model, "extra", {}))


async def _photograph(
    provider: ImageProvider, source: Path, art: Path | None, template: dict, out: Path, *,
    ratio: PhotoRatio, lighting: str, anchors: str, cover: bool, has_shop: bool = False,
) -> bool:
    prompt, intent = _prompt(template, art is not None, ratio, lighting, cover=cover, has_shop=has_shop)
    candidate = out.with_suffix(f".{uuid4().hex}.png")
    style_detail = candidate.with_suffix(".style.jpg")
    try:
        if art:
            await asyncio.to_thread(_style_detail, art, ratio, style_detail)
        ctx = {"aspect_ratio": LANDSCAPE if ratio == LANDSCAPE else PORTRAIT,
               "purpose": "cover_art" if cover else "product_photo", "template": template["id"]}
        if ratio == "3:4":
            ctx.update(requested_size="1728x2304", output_size=(1080, 1440))
        await provider.generate(prompt, [source, style_detail] if art else [source], candidate, ctx)
        if not critic.readable_keyframe(candidate):
            return False
        review = await critic.review_studio_photo(source, candidate, intent, anchors)
        if review is not None and not (review.product_matches and review.clean_artwork and review.composition_ok):
            log.info("Rejected %s for %s: %s", "cover art" if cover else "product photo", template["id"], review.summary)
            return False
        candidate.replace(out)
        return True
    except Exception:  # noqa: BLE001 — the original photo/hero frame remains usable
        log.warning("Image model did not deliver %s", "cover art" if cover else "a styled product photo", exc_info=True)
        return False
    finally:
        candidate.unlink(missing_ok=True)
        candidate.with_suffix(".raw.png").unlink(missing_ok=True)
        style_detail.unlink(missing_ok=True)


async def prepare(
    provider: ImageProvider, source: Path, *, ratio: AspectRatio, template_id: str | None,
    pack: str, lighting: str, anchors: str,
) -> tuple[Path, bool]:
    template, art = _template_art(template_id, pack, ratio)
    style = lighting or template["style_bible"]["lighting"]
    key = _photo_key(provider, source, ratio, template, style, anchors)
    directory = STORAGE_DIR / "keyframes"
    studio = directory / f"product_{key}.png"
    local = directory / f"product_{key}.jpg"

    async with _locks.setdefault(key, asyncio.Lock()):
        if critic.readable_keyframe(studio):
            return studio, True
        if critic.readable_keyframe(local):
            return local, False
        directory.mkdir(parents=True, exist_ok=True)
        if provider.supports_references and await _photograph(
            provider, source, art, template, studio, ratio=ratio, lighting=style, anchors=anchors, cover=False,
        ):
            return studio, True
        backup = local.with_suffix(f".{uuid4().hex}.jpg")
        try:
            await asyncio.to_thread(_local_photo, source, backup)
            backup.replace(local)
            return local, False
        finally:
            backup.unlink(missing_ok=True)


async def cover_art(
    provider: ImageProvider, source: Path, *, ratio: PhotoRatio, template_id: str | None,
    pack: str, lighting: str, anchors: str, has_shop: bool,
) -> Path | None:
    if not provider.supports_references:
        return None
    template, art = _template_art(template_id, pack, ratio)
    style = lighting or template["style_bible"]["lighting"]
    key = _photo_key(provider, source, ratio, template, style, "cover", anchors, has_shop)
    out = STORAGE_DIR / "cache" / "poster_art" / f"{key}.png"
    async with _locks.setdefault(f"poster_{key}", asyncio.Lock()):
        if critic.readable_keyframe(out):
            return out
        out.parent.mkdir(parents=True, exist_ok=True)
        if await _photograph(provider, source, art, template, out, ratio=ratio, lighting=style, anchors=anchors,
                             cover=True, has_shop=has_shop):
            return out
    return None
