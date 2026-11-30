"""Keyframe image generation with permanent archiving."""
from __future__ import annotations

import asyncio
import base64
import re
from pathlib import Path

import httpx
from PIL import Image, ImageDraw, ImageFilter

from ...framing import LANDSCAPE, PORTRAIT, frame_size
from ..archive import archive_media
from ..fonts import font, wrap_text
from ..media import fit_cover
from ..model_registry import ModelProfile, resolve_api_key
from .common import download, image_data_url, post_retry_connect

KEYFRAME_SIZE = (1080, 1920)
IMAGE_TEXT_REJECTION = "InputTextSensitiveContentDetected"


def image_request_id(message: str) -> str | None:
    match = re.search(r"\brequest id:\s*([a-z0-9_-]+)", message, re.IGNORECASE)
    return match.group(1) if match else None


def image_text_rejected(message: str) -> bool:
    return re.search(rf"\b{IMAGE_TEXT_REJECTION}(?![\w.])", message) is not None


class ImageProvider:
    name = "base"
    is_mock = False
    model = ""
    supports_references = False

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
        W, H = frame_size(ctx.get("aspect_ratio", PORTRAIT), *KEYFRAME_SIZE)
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
                    back = fit_cover(src, (W, H)).filter(ImageFilter.GaussianBlur(26))
                    bg = Image.blend(bg, back, 0.55)
                    crop_box = (src.width * 0.2, src.height * (0.25 + 0.1 * (idx % 2)), src.width * 0.8, src.height * (0.75 + 0.05 * (idx % 2)))
                    inner_size = (1240, 680) if W > H else (880, 1240)
                    inner = fit_cover(src.crop(tuple(int(v) for v in crop_box)), inner_size)
                    mask = Image.new("L", inner.size, 0)
                    ImageDraw.Draw(mask).rounded_rectangle([0, 0, *inner.size], radius=48, fill=255)
                    bg.paste(inner, ((W - inner.width) // 2, 255 if W > H else 300), mask)
                else:
                    bg = Image.blend(bg, fit_cover(src, (W, H)), 0.85)
        draw = ImageDraw.Draw(bg, "RGBA")
        title = ctx.get("title") or ""
        desc = ctx.get("description") or ""
        f1, f2 = font(44, "bold"), font(30)
        lines = wrap_text(desc, f2, W - 160)[:3]
        box_h = 90 + 44 * len(lines)
        top = 110
        draw.rounded_rectangle([60, top, W - 60, top + box_h], radius=24, fill=(255, 255, 255, 170))
        draw.text((90, top + 20), f"镜头 {idx + 1} · {title}", font=f1, fill=(74, 50, 34, 255))
        for i, ln in enumerate(lines):
            draw.text((90, top + 86 + i * 44), ln, font=f2, fill=(74, 50, 34, 230))
        draw_mock_badge(bg, "MOCK 首帧")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        bg.save(out_path)


class ArkSeedreamImage(ImageProvider):
    """Volcengine Ark / Agent Plan Seedream & OpenAI-compatible images/generations."""

    def __init__(self, profile: ModelProfile):
        self.profile = profile
        self.name = profile.provider_label or "ark_image"
        self.is_mock = False
        self.model = profile.model
        self.supports_references = profile.provider_type == "ark_image"

    async def generate(self, prompt, refs, out_path, ctx):
        key = resolve_api_key(self.profile)
        if not key:
            raise RuntimeError(f"生图模型「{self.profile.label}」未配置 API Key")
        if not self.profile.model:
            raise RuntimeError(f"生图模型「{self.profile.label}」未配置 Model ID")
        base = self.profile.base_url.rstrip("/")
        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}

        size = ctx.get("requested_size") or (self.profile.extra or {}).get("size") or "1440x2560"
        ratio = ctx.get("aspect_ratio", PORTRAIT)
        output_size = ctx.get("output_size") or frame_size(ratio, *KEYFRAME_SIZE)
        if ratio == LANDSCAPE and (match := re.fullmatch(r"(\d+)[xX×](\d+)", str(size))):
            width, height = map(int, match.groups())
            size = f"{max(width, height)}x{min(width, height)}"
        body: dict = {
            "model": self.profile.model,
            "prompt": prompt,
            "size": size,
            "response_format": "url",
            "watermark": False,
        }
        if refs and self.supports_references:
            imgs = [image_data_url(p) for p in refs[:4]]
            body["image"] = imgs if len(imgs) > 1 else imgs[0]
            # Only Seedream 4.x uses sequential_image_generation; Seedream 5.0/5.5 reject it
            if "4-0" in self.model or "4.0" in self.model or "4-5" in self.model or "4.5" in self.model:
                body["sequential_image_generation"] = "disabled"

        async with httpx.AsyncClient(timeout=180) as client:
            for _ in range(4):
                r = await post_retry_connect(client, f"{base}/images/generations", headers=headers, json=body)
                if r.status_code != 400:
                    break
                try:
                    error = r.json().get("error")
                except (ValueError, AttributeError):
                    error = None
                if isinstance(error, dict) and error.get("code") == IMAGE_TEXT_REJECTION:
                    request_id = image_request_id(str(error.get("message", "")))
                    raise RuntimeError(f"{IMAGE_TEXT_REJECTION} Request ID: {request_id}" if request_id else IMAGE_TEXT_REJECTION)
                err_low = r.text.lower()
                changed = False
                if "sequential_image_generation" in err_low and "sequential_image_generation" in body:
                    body.pop("sequential_image_generation", None)
                    changed = True
                if "watermark" in err_low and "watermark" in body:
                    body.pop("watermark", None)
                    changed = True
                if ("size" in err_low or "pixel" in err_low) and body.get("size") != "2K":
                    body["size"] = "2K"
                    changed = True
                if not changed:
                    break
            if r.status_code >= 400:
                raise RuntimeError(f"{self.name} ({self.model}) 生图失败 {r.status_code}: {r.text[:500]}")
            resp_json = r.json()
            data = (resp_json.get("data") or resp_json.get("images") or [{}])[0]

        raw = out_path.with_suffix(".raw.png")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        if data.get("url"):
            await download(data["url"], raw)
        elif data.get("b64_json"):
            raw.write_bytes(base64.b64decode(data["b64_json"]))
        else:
            raise RuntimeError(f"{self.name} 未返回图片数据: {str(resp_json)[:300]}")

        # Archive raw high-res original before normalizing, so nothing generated is ever lost
        archive_media(
            "images",
            raw,
            meta={
                "profile_id": self.profile.id,
                "provider": self.name,
                "model": self.model,
                "prompt": prompt,
                "size_requested": body.get("size"),
                "refs": [str(p) for p in refs],
                "ctx": ctx,
                "kind": ctx.get("purpose", "keyframe") + "_raw",
            },
            tag=f"{out_path.stem}_raw",
        )

        def _normalize():
            with Image.open(raw) as im:
                fit_cover(im.convert("RGB"), output_size).save(out_path)
            raw.unlink(missing_ok=True)

        await asyncio.to_thread(_normalize)
        archive_media(
            "images",
            out_path,
            meta={
                "profile_id": self.profile.id,
                "provider": self.name,
                "model": self.model,
                "prompt": prompt,
                "refs": [str(p) for p in refs],
                "ctx": ctx,
                "kind": ctx.get("purpose", "keyframe") + "_" + "x".join(map(str, output_size)),
            },
            tag=out_path.stem,
        )
