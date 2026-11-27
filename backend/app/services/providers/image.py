"""Keyframe image generation: reference image(s) -> 9:16 keyframe."""
from __future__ import annotations

import asyncio
import base64
from pathlib import Path

import httpx
from PIL import Image, ImageDraw, ImageFilter

from ...config import settings
from ..fonts import font, wrap_text
from ..media import fit_cover
from .common import ark_headers, download, image_data_url

KEYFRAME_SIZE = (1080, 1920)


class ImageProvider:
    name = "base"
    is_mock = False
    model = ""

    async def generate(self, prompt: str, refs: list[Path], out_path: Path, ctx: dict) -> None:
        raise NotImplementedError


def _hex(c: str, default=(239, 231, 221)):
    try:
        c = c.lstrip("#")
        return tuple(int(c[i : i + 2], 16) for i in (0, 2, 4))
    except Exception:
        return default


def draw_mock_badge(img: Image.Image, text: str = "MOCK") -> None:
    d = ImageDraw.Draw(img, "RGBA")
    f = font(34, "bold")
    w = int(f.getlength(text)) + 36
    x0, y0 = img.width - w - 28, 28
    d.rounded_rectangle([x0, y0, x0 + w, y0 + 56], radius=14, fill=(124, 58, 237, 210))
    d.text((x0 + 18, y0 + 8), text, font=f, fill=(255, 255, 255, 255))


class MockImage(ImageProvider):
    """Pillow composition: Style Bible gradient + product reference. Watermarked MOCK."""

    name = "mock"
    is_mock = True
    model = "mock-pillow"

    async def generate(self, prompt, refs, out_path, ctx):
        await asyncio.sleep(0.6)
        await asyncio.to_thread(self._render, refs, out_path, ctx)

    def _render(self, refs, out_path: Path, ctx: dict):
        W, H = KEYFRAME_SIZE
        palette = ctx.get("palette") or ["#F3E6D3", "#C98B3A"]
        c0, c1 = _hex(palette[0]), _hex(palette[1] if len(palette) > 1 else palette[0])
        bg = Image.new("RGB", (W, H))
        d = ImageDraw.Draw(bg)
        for y in range(H):
            t = y / (H - 1)
            d.line([(0, y), (W, y)], fill=tuple(round(c0[i] + (c1[i] - c0[i]) * t * 0.6) for i in range(3)))
        shot_type = ctx.get("shot_type", "process")
        idx = ctx.get("index", 0)
        if refs:
            with Image.open(refs[0]) as src:
                src = src.convert("RGB")
                if shot_type == "process":
                    # macro-ish crop of the product photo, blurred backdrop
                    back = fit_cover(src, (W, H)).filter(ImageFilter.GaussianBlur(26))
                    bg = Image.blend(bg, back, 0.55)
                    crop_box = (src.width * 0.2, src.height * (0.25 + 0.1 * (idx % 2)), src.width * 0.8, src.height * (0.75 + 0.05 * (idx % 2)))
                    inner = fit_cover(src.crop(tuple(int(v) for v in crop_box)), (880, 1240))
                    mask = Image.new("L", inner.size, 0)
                    ImageDraw.Draw(mask).rounded_rectangle([0, 0, *inner.size], radius=48, fill=255)
                    bg.paste(inner, (100, 300), mask)
                else:
                    bg = Image.blend(bg, fit_cover(src, (W, H)), 0.85)
        draw = ImageDraw.Draw(bg, "RGBA")
        title = ctx.get("title") or ""
        desc = ctx.get("description") or ""
        f1, f2 = font(44, "bold"), font(30)
        lines = wrap_text(desc, f2, W - 160)[:3]
        box_h = 90 + 44 * len(lines)
        top = 110  # keep clear of the subtitle zone at the bottom
        draw.rounded_rectangle([60, top, W - 60, top + box_h], radius=24, fill=(255, 255, 255, 170))
        draw.text((90, top + 20), f"镜头 {idx + 1} · {title}", font=f1, fill=(74, 50, 34, 255))
        for i, ln in enumerate(lines):
            draw.text((90, top + 86 + i * 44), ln, font=f2, fill=(74, 50, 34, 230))
        draw_mock_badge(bg, "MOCK 首帧")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        bg.save(out_path)


class ArkSeedreamImage(ImageProvider):
    """Volcengine Ark Seedream images/generations with reference images. Output normalized to 1080x1920."""

    name = "ark"
    is_mock = False

    @property
    def model(self):  # type: ignore[override]
        return settings.ark_image_model

    async def generate(self, prompt, refs, out_path, ctx):
        if not settings.ark_image_model:
            raise RuntimeError("未配置 ARK_IMAGE_MODEL")
        body: dict = {
            "model": settings.ark_image_model,
            "prompt": prompt,
            "size": "1080x1920",
            "response_format": "url",
            "watermark": False,
        }
        if refs:
            imgs = [image_data_url(p) for p in refs[:4]]
            body["image"] = imgs if len(imgs) > 1 else imgs[0]
            body["sequential_image_generation"] = "disabled"
        async with httpx.AsyncClient(timeout=180) as client:
            r = await client.post(f"{settings.ark_base_url}/images/generations", headers=ark_headers(), json=body)
            if r.status_code >= 400:
                raise RuntimeError(f"Seedream 调用失败 {r.status_code}: {r.text[:500]}")
            data = r.json()["data"][0]
        raw = out_path.with_suffix(".raw")
        if data.get("url"):
            await download(data["url"], raw)
        else:
            raw.write_bytes(base64.b64decode(data["b64_json"]))

        def _normalize():
            with Image.open(raw) as im:
                fit_cover(im.convert("RGB"), KEYFRAME_SIZE).save(out_path)
            raw.unlink(missing_ok=True)

        await asyncio.to_thread(_normalize)
