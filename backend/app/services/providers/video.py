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
from .common import download, image_data_url, post_retry_connect
from .image import draw_mock_badge


@dataclass
class PollResult:
    status: str  # running | succeeded | failed
    result_url: str | None = None
    error: str = ""


class VideoSubmissionRejected(RuntimeError):
    """The request was rejected before it could create a remote task."""


class VideoProvider:
    name = "base"
    is_mock = False
    model = ""

    async def submit(self, prompt: str, first_frame: Path, last_frame: Path | None, duration: int, seed: int | None,
                     *, generate_audio: bool = False) -> str:
        raise NotImplementedError

    async def poll(self, external_id: str) -> PollResult:
        raise NotImplementedError

    async def fetch(self, result_url: str, out_path: Path) -> None:
        raise NotImplementedError

    def gen_duration(self, wanted: int) -> int:
        """Duration actually requested from the model (render step trims to `wanted`)."""
        return max(5, wanted)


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

    async def submit(self, prompt, first_frame, last_frame, duration, seed, *, generate_audio=False):
        MOCK_DIR.mkdir(parents=True, exist_ok=True)
        jid = uuid.uuid4().hex[:12]
        job = {"first_frame": str(first_frame), "duration": duration, "motion": seed or 0, "created": time.time(),
               "audio_requested": generate_audio}
        (MOCK_DIR / f"{jid}.json").write_text(json.dumps(job), encoding="utf-8")
        external_id = f"mock-{jid}"
        archive_video_submission({"provider": self.name, "model": self.model, "external_task_id": external_id,
                                  "audio_requested": generate_audio, "duration": duration}, tag=external_id)
        return external_id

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
            raise VideoSubmissionRejected(f"视频模型「{self.profile.label}」未配置 API Key")
        return {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}

    def _is_v2(self) -> bool:
        m = (self.model or "").lower()
        return any(tag in m for tag in ("2.0", "2-0", "2.5", "2-5"))

    def gen_duration(self, wanted: int) -> int:
        if self._is_v2():
            return max(4, min(12, wanted))
        return max(2, min(12, wanted)) if self.int_duration else (5 if wanted <= 5 else 10)

    async def submit(self, prompt, first_frame, last_frame, duration, seed, *, generate_audio=False):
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
                "generate_audio": generate_audio,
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
                error = VideoSubmissionRejected if 400 <= r.status_code < 500 and r.status_code not in (408, 409) else RuntimeError
                raise error(f"{self.name} ({self.model}) 提交失败 {r.status_code}: {r.text[:400]}{hint}")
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
                "audio_requested": generate_audio,
                "generate_audio_sent": payload.get("generate_audio"),
            },
            tag=ext_id,
        )
        return ext_id

    async def poll(self, external_id):
        base = self.profile.base_url.rstrip("/")
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                r = await client.get(f"{base}/contents/generations/tasks/{external_id}", headers=self._headers())
        except httpx.TransportError as exc:
            return PollResult("running", error=f"轮询网络异常：{type(exc).__name__}")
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


# ------------------------------------------------------------------ MiniMax H3 (V2 video generation)
class MiniMaxVideo(VideoProvider):
    """MiniMax H3 image-to-video via the V2 task API.

    POST {base}/v2/video_generation  ->  {"task_id"}
    GET  {base}/v2/query/video_generation/{task_id}  ->  {"task": {"status", "content": {"url"}}}
    Mainland keys use https://api.minimax.cn, international keys https://api.minimax.io.
    H3-Lite: 480P / 768P, 4-15 s, first frame or first+last frame; ratio follows the input image.
    """

    def __init__(self, profile: ModelProfile):
        self.profile = profile
        self.name = profile.provider_label or "MiniMax"
        self.is_mock = False
        self.model = profile.model or "MiniMax-H3-Lite"
        extra = profile.extra or {}
        res = str(extra.get("resolution") or "480p").lower()
        # The shared UI offers 480p/720p/1080p; map onto what H3 accepts.
        if res.startswith("480"):
            self.resolution = "480P"
        elif res in ("2k", "1080p") and self.model == "MiniMax-H3":
            self.resolution = "2K"
        else:
            self.resolution = "768P"
        self.supports_last_frame = bool(extra.get("supports_last_frame", True))

    def _base(self) -> str:
        return (self.profile.base_url or settings.minimax_base_url).rstrip("/")

    def _headers(self) -> dict:
        key = resolve_api_key(self.profile)
        if not key:
            raise VideoSubmissionRejected(f"视频模型「{self.profile.label}」未配置 MiniMax API Key")
        return {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}

    def gen_duration(self, wanted: int) -> int:
        lo = 5 if "H3-Max" in self.model else 4  # H3-Max(-Turbo) starts at 5 s
        return max(lo, min(15, int(wanted)))

    @staticmethod
    def _err(r: httpx.Response) -> str:
        try:
            e = r.json().get("error") or {}
            return f"{e.get('type', r.status_code)}: {e.get('message', '')}"
        except Exception:  # noqa: BLE001
            return r.text[:300]

    async def submit(self, prompt, first_frame, last_frame, duration, seed, *, generate_audio=False):
        content: list[dict] = [
            {"type": "text", "text": prompt[:7000]},
            {"type": "image_url", "image_url": {"url": image_data_url(first_frame, 1920)}, "role": "first_frame"},
        ]
        if last_frame and self.supports_last_frame:
            content.append({"type": "image_url", "image_url": {"url": image_data_url(last_frame, 1920)}, "role": "last_frame"})
        payload = {
            "model": self.model,
            "content": content,
            "resolution": self.resolution,
            "duration": int(duration),
            "ratio": "9:16",          # ignored for image-to-video (follows the 9:16 keyframe), kept explicit
            "generate_audio": generate_audio,
            "response_format": "flat",
        }
        url = f"{self._base()}/v2/video_generation"
        async with httpx.AsyncClient(timeout=120) as client:
            r = await post_retry_connect(client, url, headers=self._headers(), json=payload)
            if r.status_code == 400 and "ratio" in r.text.lower():
                payload.pop("ratio", None)
                r = await post_retry_connect(client, url, headers=self._headers(), json=payload)
        if r.status_code >= 400:
            hint = ""
            if r.status_code == 401:
                hint = "（提示：国内账号的 Key 用 https://api.minimax.cn，海外账号用 https://api.minimax.io）"
            elif r.status_code == 402:
                hint = "（MiniMax 账户余额不足）"
            error = VideoSubmissionRejected if 400 <= r.status_code < 500 and r.status_code not in (408, 409) else RuntimeError
            raise error(f"{self.name} ({self.model}) 提交失败 {r.status_code}: {self._err(r)}{hint}")
        data = r.json()
        ext_id = str(data.get("task_id") or (data.get("task") or {}).get("id") or data.get("id") or "")
        if not ext_id:
            raise RuntimeError(f"{self.name} 未返回 task_id：{r.text[:300]}")
        archive_video_submission(
            {
                "profile_id": self.profile.id, "provider": self.name, "model": self.model, "base_url": self._base(),
                "external_task_id": ext_id, "prompt": prompt, "first_frame": str(first_frame),
                "last_frame": str(last_frame) if last_frame else None, "duration": duration,
                "resolution": self.resolution,
                "audio_requested": generate_audio,
                "generate_audio_sent": payload["generate_audio"],
            },
            tag=ext_id,
        )
        return ext_id

    async def poll(self, external_id):
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                r = await client.get(f"{self._base()}/v2/query/video_generation/{external_id}", headers=self._headers())
        except httpx.TransportError as exc:
            return PollResult("running", error=f"轮询网络异常：{type(exc).__name__}")
        if r.status_code >= 400:
            if r.status_code == 400 and "invalid task_id" in r.text.lower():
                return PollResult("failed", error="MiniMax 任务已过期或不存在")
            return PollResult("running", error=f"poll http {r.status_code}")
        data = r.json()
        task = data.get("task") if isinstance(data.get("task"), dict) else data
        status = task.get("status")
        if status == "succeeded":
            return PollResult("succeeded", result_url=(task.get("content") or {}).get("url"))
        if status in ("failed", "cancelled"):
            err = task.get("error") or {}
            return PollResult("failed", error=f"{err.get('code', status)}: {err.get('message', '')}")
        return PollResult("running")

    async def fetch(self, result_url, out_path):
        await download(result_url, out_path, timeout=300)
        archive_media(
            "videos", out_path,
            meta={"profile_id": self.profile.id, "provider": self.name, "model": self.model, "source_url": result_url},
            tag=out_path.stem,
        )
