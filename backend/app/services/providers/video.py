"""Image-to-video adapters. Contract: submit -> external_task_id, poll -> PollResult, fetch -> local file."""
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
from ..media import run_ffmpeg
from .common import ark_headers, download, image_data_url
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


# ------------------------------------------------------------------ Seedance
class ArkSeedanceVideo(VideoProvider):
    """Volcengine Ark Seedance image-to-video (contents/generations/tasks).

    NOTE: written against the public Ark API; verify params (ratio/duration/last_frame)
    on the day the key is available (see design doc §7.4).
    """

    name = "ark"
    is_mock = False

    @property
    def model(self):  # type: ignore[override]
        return settings.ark_video_model

    def gen_duration(self, wanted: int) -> int:
        return max(2, min(12, wanted)) if settings.ark_video_int_duration else (5 if wanted <= 5 else 10)

    async def submit(self, prompt, first_frame, last_frame, duration, seed):
        if not settings.ark_video_model:
            raise RuntimeError("未配置 ARK_VIDEO_MODEL")
        cmd = f" --resolution {settings.ark_video_resolution} --ratio adaptive --duration {duration} --camerafixed false --watermark false"
        if seed is not None:
            cmd += f" --seed {seed}"
        content: list[dict] = [{"type": "text", "text": prompt + cmd}]
        first = {"type": "image_url", "image_url": {"url": image_data_url(first_frame, 1920)}}
        if last_frame and settings.ark_video_supports_last_frame:
            first["role"] = "first_frame"
            content.append(first)
            content.append({"type": "image_url", "image_url": {"url": image_data_url(last_frame, 1920)}, "role": "last_frame"})
        else:
            content.append(first)
        async with httpx.AsyncClient(timeout=60) as client:
            r = await client.post(
                f"{settings.ark_base_url}/contents/generations/tasks",
                headers=ark_headers(),
                json={"model": settings.ark_video_model, "content": content},
            )
            if r.status_code >= 400:
                raise RuntimeError(f"Seedance 提交失败 {r.status_code}: {r.text[:500]}")
            return r.json()["id"]

    async def poll(self, external_id):
        async with httpx.AsyncClient(timeout=30) as client:
            r = await client.get(f"{settings.ark_base_url}/contents/generations/tasks/{external_id}", headers=ark_headers())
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
