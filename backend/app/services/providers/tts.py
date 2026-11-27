"""Text-to-speech adapters. synth(text, out_path) writes an audio file (mp3/m4a)."""
from __future__ import annotations

import base64
import uuid
from pathlib import Path

import httpx

from ...config import settings
from ..media import run_ffmpeg


class TTSProvider:
    name = "base"
    is_mock = False

    async def synth(self, text: str, out_path: Path) -> Path:
        raise NotImplementedError


class MockTTS(TTSProvider):
    """Silent placeholder with a realistic length (~4.5 chars/sec)."""

    name = "mock"
    is_mock = True

    async def synth(self, text, out_path):
        dur = max(0.8, len(text) / 4.5)
        out = out_path.with_suffix(".m4a")
        run_ffmpeg(["-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", f"{dur:.2f}", "-c:a", "aac", str(out)])
        return out


class EdgeTTS(TTSProvider):
    """Dev fallback only (unofficial endpoint). Falls back to MockTTS on network failure."""

    name = "edge"

    async def synth(self, text, out_path):
        out = out_path.with_suffix(".mp3")
        try:
            import edge_tts

            await edge_tts.Communicate(text, settings.edge_tts_voice, rate="+8%").save(str(out))
            if out.stat().st_size < 1000:
                raise RuntimeError("empty audio")
            return out
        except Exception:  # noqa: BLE001
            return await MockTTS().synth(text, out_path)


class VolcTTS(TTSProvider):
    """Volcengine (Doubao) speech synthesis HTTP API v1."""

    name = "volc"

    async def synth(self, text, out_path):
        if not (settings.volc_tts_appid and settings.volc_tts_token):
            raise RuntimeError("未配置 VOLC_TTS_APPID / VOLC_TTS_TOKEN")
        body = {
            "app": {"appid": settings.volc_tts_appid, "token": "access_token", "cluster": settings.volc_tts_cluster},
            "user": {"uid": "shopfilm"},
            "audio": {"voice_type": settings.volc_tts_voice, "encoding": "mp3", "speed_ratio": 1.05},
            "request": {"reqid": uuid.uuid4().hex, "text": text, "operation": "query"},
        }
        async with httpx.AsyncClient(timeout=60) as client:
            r = await client.post(
                "https://openspeech.bytedance.com/api/v1/tts",
                headers={"Authorization": f"Bearer;{settings.volc_tts_token}"},
                json=body,
            )
            r.raise_for_status()
            data = r.json()
        if data.get("code") != 3000:
            raise RuntimeError(f"豆包 TTS 失败: {data.get('message')}")
        out = out_path.with_suffix(".mp3")
        out.write_bytes(base64.b64decode(data["data"]))
        return out
