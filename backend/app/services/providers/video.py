"""Image-to-video adapters (Volcengine Agent Plan / Ark Seedance / Custom) with permanent archiving."""
from __future__ import annotations

import asyncio
import json
import shutil
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

import httpx
from PIL import Image

from ...config import STORAGE_DIR, settings
from ..archive import archive_media, archive_video_submission
from ..media import run_ffmpeg
from ..model_registry import ModelProfile, resolve_api_key
from .common import download, image_data_url
from .image import draw_mock_badge


@dataclass
class PollResult:
    status: str  # running | succeeded | failed
    result_url: str | None = None
    error: str = ""


class VideoProvider:
    name = "base"
    is_mock = False
    model = ""

    async def submit(self, prompt: str, first_frame: Path, last_frame: Path | None, duration: int, seed: int | None) -> str:
        raise NotImplementedError

    async def poll(self, external_id: str) -> PollResult:
        raise NotImplementedError

    async def fetch(self, result_url: str, out_path: Path) -> None:
        raise NotImplementedError

    def gen_duration(self, wanted: int) -> int:
        """Duration actually requested from the model (render step trims to `wanted`)."""
        return 5


# ------------------------------------------------------------------ mock
MOCK_DIR = STORAGE_DIR / "cache" / "mock_video"


def _mock_watermark() -> Path:
    p = MOCK_DIR / "wm.png"
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        img = Image.new("RGBA", (300, 90), (0, 0, 0, 0))
        draw_mock_badge(img, "MOCK 视频")
        img.save(p)
    return p


def _render_mock(job: dict, out: Path) -> None:
    frames = int(job["duration"] * 30)
    if job.get("motion", 0) % 2 == 0:
        zp = f"zoompan=z='1+0.16*on/{frames}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=720x1280:fps=30"
    else:
        zp = f"zoompan=z='1.12':x='iw/2-(iw/zoom/2)':y='(ih-ih/zoom)*(1-on/{frames})':d={frames}:s=720x1280:fps=30"
    tmp = out.with_suffix(".part.mp4")
    run_ffmpeg([
        "-i", job["first_frame"], "-i", str(_mock_watermark()),
        "-filter_complex", f"[0:v]scale=1440:2560,{zp}[v];[v][1:v]overlay=W-w-10:120,format=yuv420p",
        "-frames:v", str(frames), "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", str(tmp),
    ])
    tmp.replace(out)


class MockVideo(VideoProvider):
    """Ken-Burns animation of the keyframe via FFmpeg, watermarked MOCK. Dev only."""

    name = "mock"
    is_mock = True
    model = "mock-ffmpeg-kenburns"

    async def submit(self, prompt, first_frame, last_frame, duration, seed):
        MOCK_DIR.mkdir(parents=True, exist_ok=True)
        jid = uuid.uuid4().hex[:12]
        job = {"first_frame": str(first_frame), "duration": duration, "motion": seed or 0, "created": time.time()}
        (MOCK_DIR / f"{jid}.json").write_text(json.dumps(job), encoding="utf-8")
        return f"mock-{jid}"

    async def poll(self, external_id):
        jid = external_id.removeprefix("mock-")
        meta = MOCK_DIR / f"{jid}.json"
        out = MOCK_DIR / f"{jid}.mp4"
        if not meta.exists():
            return PollResult("failed", error="mock job lost")
        job = json.loads(meta.read_text(encoding="utf-8"))
        if time.time() - job["created"] < settings.mock_video_delay_sec:
            return PollResult("running")
        if not out.exists():
            try:
                await asyncio.to_thread(_render_mock, job, out)
            except Exception as e:  # noqa: BLE001
                return PollResult("failed", error=str(e)[:500])
        return PollResult("succeeded", result_url=str(out))

    async def fetch(self, result_url, out_path):
        out_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(result_url, out_path)


# ------------------------------------------------------------------ Seedance (Agent Plan & Ark Pay-as-you-go)
class ArkSeedanceVideo(VideoProvider):
    """Volcengine Ark / Agent Plan Seedance image-to-video (contents/generations/tasks)."""

    def __init__(self, profile: ModelProfile):
        self.profile = profile
        self.name = profile.provider_label or "ark_video"
        self.is_mock = False
        self.model = profile.model
        extra = profile.extra or {}
        res = str(extra.get("resolution") or settings.ark_video_resolution or "720p").lower()
        # Seedance series supports up to 720p max; clamp higher values safely
        if "seedance" in (self.model or "").lower() and res not in ("480p", "720p"):
            res = "720p"
        self.resolution = res
        self.supports_last_frame = bool(extra.get("supports_last_frame", settings.ark_video_supports_last_frame))
        self.int_duration = bool(extra.get("int_duration", settings.ark_video_int_duration))

    def _headers(self) -> dict:
        key = resolve_api_key(self.profile)
        if not key:
            raise RuntimeError(f"视频模型「{self.profile.label}」未配置 API Key")
        return {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}

    def _is_v2(self) -> bool:
        m = (self.model or "").lower()
        return any(tag in m for tag in ("2.0", "2-0", "2.5", "2-5"))

    def gen_duration(self, wanted: int) -> int:
        if self._is_v2():
            return max(4, min(12, wanted))
        return max(2, min(12, wanted)) if self.int_duration else (5 if wanted <= 5 else 10)

    async def submit(self, prompt, first_frame, last_frame, duration, seed):
        if not self.model:
            raise RuntimeError(f"视频模型「{self.profile.label}」未配置 Model ID")
        base = self.profile.base_url.rstrip("/")

        first: dict = {"type": "image_url", "image_url": {"url": image_data_url(first_frame, 1920)}}
        if self._is_v2():
            content: list[dict] = [{"type": "text", "text": prompt}]
            if last_frame and self.supports_last_frame:
                first["role"] = "first_frame"
                content.append(first)
                content.append({"type": "image_url", "image_url": {"url": image_data_url(last_frame, 1920)}, "role": "last_frame"})
            else:
                first["role"] = "first_frame"
                content.append(first)
            payload: dict = {
                "model": self.model,
                "content": content,
                "duration": duration,
                "resolution": self.resolution,
                "watermark": False,
                "generate_audio": False,
            }
            if seed is not None:
                payload["seed"] = seed
        else:
            cmd = f" --resolution {self.resolution} --ratio adaptive --duration {duration} --camerafixed false --watermark false"
            if seed is not None:
                cmd += f" --seed {seed}"
            content = [{"type": "text", "text": prompt + cmd}]
            if last_frame and self.supports_last_frame:
                first["role"] = "first_frame"
                content.append(first)
                content.append({"type": "image_url", "image_url": {"url": image_data_url(last_frame, 1920)}, "role": "last_frame"})
            else:
                content.append(first)
            payload = {"model": self.model, "content": content}

        async with httpx.AsyncClient(timeout=60) as client:
            for _ in range(4):
                r = await client.post(f"{base}/contents/generations/tasks", headers=self._headers(), json=payload)
                if r.status_code != 400 or not self._is_v2():
                    break
                err_low = r.text.lower()
                changed = False
                for opt in ("ratio", "generate_audio", "seed", "watermark"):
                    if opt in err_low and opt in payload:
                        payload.pop(opt, None)
                        changed = True
                if not changed:
                    break
            if r.status_code >= 400:
                hint = ""
                if "does not support the agent plan feature" in r.text:
                    hint = "（提示：火山方舟 Agent Plan 视频模型需 Large/Max 套餐；如为 Small/Medium，请在「模型配置」中导入按量付费 Ark Key 或其他视频模型）"
                raise RuntimeError(f"{self.name} ({self.model}) 提交失败 {r.status_code}: {r.text[:400]}{hint}")
            ext_id = r.json()["id"]

        archive_video_submission(
            {
                "profile_id": self.profile.id,
                "provider": self.name,
                "model": self.model,
                "base_url": base,
                "external_task_id": ext_id,
                "prompt": prompt,
                "first_frame": str(first_frame),
                "last_frame": str(last_frame) if last_frame else None,
                "duration": duration,
                "seed": seed,
            },
            tag=ext_id,
        )
        return ext_id

    async def poll(self, external_id):
        base = self.profile.base_url.rstrip("/")
        async with httpx.AsyncClient(timeout=30) as client:
            r = await client.get(f"{base}/contents/generations/tasks/{external_id}", headers=self._headers())
            if r.status_code >= 400:
                return PollResult("running", error=f"poll http {r.status_code}")
            data = r.json()
        status = data.get("status")
        if status == "succeeded":
            return PollResult("succeeded", result_url=(data.get("content") or {}).get("video_url"))
        if status in ("failed", "cancelled", "expired"):
            err = data.get("error") or {}
            return PollResult("failed", error=f"{err.get('code', status)}: {err.get('message', '')}")
        return PollResult("running")

    async def fetch(self, result_url, out_path):
        await download(result_url, out_path, timeout=300)
        archive_media(
            "videos",
            out_path,
            meta={
                "profile_id": self.profile.id,
                "provider": self.name,
                "model": self.model,
                "source_url": result_url,
            },
            tag=out_path.stem,
        )
