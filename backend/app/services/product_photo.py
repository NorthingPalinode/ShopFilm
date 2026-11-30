"""Reuse a styled product reference across a film's shots."""
from __future__ import annotations

import asyncio
import logging
import re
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
_ART_VERSION = "studio-photography-v5"
_WIDE_COVER_VERSION = "wide-cover-v2"
PhotoRatio = Literal["9:16", "16:9", "3:4"]

_CAMPUS_DIRECTION = (
    "晴朗蓝天，绿荫、草坪和浅色校园建筑退到远景。用侧逆光提亮原商品的透光质感，"
    "阳光在微暖或淡粉的桌面落下自然叶影。让靠镜头的叶子或淡粉花瓣在边缘形成自然散景，背景有层次且能辨认校园。"
    "留白里的蓝天与柔焦绿荫相间，避免留成整块空旷天空。"
)
_AMERICANO_DIRECTION = (
    "做一张暖调精品咖啡产品照：从略高于杯身的三分之四视角拍摄完整杯子，补全画幅裁掉的同一根吸管上端。"
    "商品落在干净的暖色圆木桌上，琥珀色侧逆光透过杯缘和咖啡，在桌面留下有方向的影子。"
    "深咖啡色咖啡馆远景低亮度化开，边缘有少量暖色光斑。透明杯壁、原圆拱塑料盖、黑色直吸管和薄泡沫都清楚，"
    "保持原有深棕咖啡和同一杯型。只呈现实拍里可见的冰与泡沫，清走人物、纸巾、座椅杂影与抢眼道具。"
)


def _americano(name: str) -> bool:
    return bool(re.search(r"冰\s*美式|iced\s+americano", name, re.IGNORECASE))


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
    name: str, coffee_studio: bool,
) -> tuple[str, str]:
    if cover and ratio == LANDSCAPE:
        footer = "左侧空景的下缘也保持柔和暗调。" if has_shop else ""
        layout = (
            "横幅实拍构图。把整个商品（含原有吸管和装饰）放在右侧，中心约在画面宽度 72%，"
            "占画面高度约四分之三，商品最上端和底部均有呼吸空间，主体不进入左半幅。"
            "左侧宽度 8–51%、高度 16–68% 只拍到同一场景中低对比、均匀的中深色自然柔焦远景。"
            "这片空景里没有窗户、日照光斑、发亮的桌面或穿过空景的桌沿。"
            f"主光只提亮商品和右侧桌面，左侧柔焦前景只在角落出现。{footer}"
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
    if coffee_studio:
        direction = _AMERICANO_DIRECTION
    elif template["id"] == "campus":
        direction = _CAMPUS_DIRECTION
    else:
        direction = f"摄影基调：{lighting}。"
    identity = f"已确认商品名称「{name}」，只用于识别拍摄对象，不把名称画进画面。" if name else ""
    continuity = "图1是已经确认的商品展示照，继承同一商品的造型、明暗、质感与主光方向，重新取景以满足海报留白。" if cover else ""
    intent = f"广告摄影照片。{layout}有自然光、近处的光学散景、清楚的商品和同一场景的背景。"
    prompt = (
        f"只生成一张无字摄影照片，{'横屏' if ratio == LANDSCAPE else '竖屏'} {ratio}。画面四边满版、同一个连贯的真实场景。"
        "图1是商品唯一外观标准。沿用图1的商品、外包装、容器形状、比例、材质、本色、层次顺序和可见装饰，禁止新添薄荷、冰块、吸管或配料。"
        "只以图1里最清楚的一份商品为主角，图1拍摄背景或后期文字不属于商品。"
        f"{identity}{continuity}{reference}{direction}{layout}"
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
    name: str, coffee_studio: bool, original: Path | None = None,
) -> bool:
    prompt, intent = _prompt(template, art is not None, ratio, lighting, cover=cover, has_shop=has_shop,
                             name=name, coffee_studio=coffee_studio)
    candidate = out.with_suffix(f".{uuid4().hex}.png")
    style_detail = candidate.with_suffix(".style.jpg")
    try:
        if art:
            await asyncio.to_thread(_style_detail, art, ratio, style_detail)
        ctx = {"aspect_ratio": LANDSCAPE if ratio == LANDSCAPE else PORTRAIT,
               "purpose": "cover_art" if cover else "product_photo", "template": template["id"]}
        if ratio == "3:4":
            ctx.update(requested_size="1728x2304", output_size=(1080, 1440))
        references = [source, style_detail] if art else [source]
        retry_wide = cover and ratio == LANDSCAPE
        for attempt in range(2 if retry_wide else 1):
            await provider.generate(prompt, references, candidate, ctx)
            if not critic.readable_keyframe(candidate):
                return False
            review = await critic.review_studio_photo(original or source, candidate, intent, anchors)
            if review is None or (review.product_matches and review.clean_artwork and review.composition_ok):
                candidate.replace(out)
                return True
            log.info("Rejected %s for %s: %s", "cover art" if cover else "product photo", template["id"], review.summary)
            if attempt or not (retry_wide and review.product_matches):
                return False
            candidate.unlink()
            prompt += "重新取景：只交付相机直出的纯摄影画面，右侧商品完整，左侧只保留均匀失焦的空景。"
        return False
    except Exception:  # noqa: BLE001 — the original photo/hero frame remains usable
        log.warning("Image model did not deliver %s", "cover art" if cover else "a styled product photo", exc_info=True)
        return False
    finally:
        candidate.unlink(missing_ok=True)
        candidate.with_suffix(".raw.png").unlink(missing_ok=True)
        style_detail.unlink(missing_ok=True)


async def prepare(
    provider: ImageProvider, source: Path, *, ratio: AspectRatio, template_id: str | None,
    pack: str, lighting: str, anchors: str, name: str = "", retry_studio: bool = False,
) -> tuple[Path, bool]:
    template, art = _template_art(template_id, pack, ratio)
    coffee_studio = not template_id and _americano(name)
    if coffee_studio:
        art = None
    style = lighting or template["style_bible"]["lighting"]
    key = _photo_key(provider, source, ratio, template, style, name, anchors, coffee_studio)
    directory = STORAGE_DIR / "keyframes"
    studio = directory / f"product_{key}.png"
    local = directory / f"product_{key}.jpg"

    async with _locks.setdefault(key, asyncio.Lock()):
        if critic.readable_keyframe(studio):
            return studio, True
        local_ready = critic.readable_keyframe(local)
        if local_ready and not (retry_studio and provider.supports_references):
            return local, False
        directory.mkdir(parents=True, exist_ok=True)
        if provider.supports_references and await _photograph(
            provider, source, art, template, studio, ratio=ratio, lighting=style, anchors=anchors, cover=False,
            name=name, coffee_studio=coffee_studio,
        ):
            return studio, True
        if local_ready:
            return local, False
        backup = local.with_suffix(f".{uuid4().hex}.jpg")
        try:
            await asyncio.to_thread(_local_photo, source, backup)
            backup.replace(local)
            return local, False
        finally:
            backup.unlink(missing_ok=True)


async def cover_art(
    provider: ImageProvider, source: Path, *, ratio: PhotoRatio, template_id: str | None,
    pack: str, lighting: str, anchors: str, has_shop: bool, name: str = "", original: Path | None = None,
) -> Path | None:
    if not provider.supports_references:
        return None
    template, art = _template_art(template_id, pack, ratio)
    coffee_studio = not template_id and _americano(name)
    if coffee_studio:
        art = None
    style = lighting or template["style_bible"]["lighting"]
    cover_version = _WIDE_COVER_VERSION if ratio == LANDSCAPE else "cover"
    key = _photo_key(provider, source, ratio, template, style, cover_version, name, anchors, has_shop, coffee_studio)
    out = STORAGE_DIR / "cache" / "poster_art" / f"{key}.png"
    async with _locks.setdefault(f"poster_{key}", asyncio.Lock()):
        if critic.readable_keyframe(out):
            return out
        out.parent.mkdir(parents=True, exist_ok=True)
        if await _photograph(provider, source, art, template, out, ratio=ratio, lighting=style, anchors=anchors,
                             cover=True, has_shop=has_shop, name=name, coffee_studio=coffee_studio, original=original):
            return out
    return None
