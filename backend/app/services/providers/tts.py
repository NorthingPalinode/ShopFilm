"""Text-to-speech adapters with Kaikou-inspired audio polish & permanent archiving.

Inspired by https://github.com/syydaniel/kaikou:
- Supports SiliconFlow open-source TTS (CosyVoice2 / MOSS-TTSD) + optional voice cloning URI
- Supports user-imported OpenAI-compatible local/cloud TTS (Qwen3-TTS / VoxCPM / Kokoro / etc.)
- Post-processes each voiceover clip: silence trimming, gentle high-pass rumble removal,
  soft compression, and EBU R128 loudness normalization so shots sound natural and even.
"""
from __future__ import annotations

import asyncio
import base64
import uuid
from pathlib import Path

import httpx

from ...config import settings
from ..archive import archive_media
from ..media import run_ffmpeg
from ..model_registry import ModelProfile, resolve_api_key


def _polish_kaikou(src: Path, dst: Path) -> Path:
    """Kaikou-inspired vocal polish: trim dead silence, remove sub-80Hz rumble, even loudness."""
    tmp = dst.with_suffix(".polish.m4a")
    af = (
        "highpass=f=80,"
        "silenceremove=start_periods=1:start_duration=0.04:start_threshold=-45dB,"
        "areverse,silenceremove=start_periods=1:start_duration=0.06:start_threshold=-45dB,areverse,"
        "acompressor=threshold=-20dB:ratio=2.2:attack=15:release=120:makeup=1.5,"
        "loudnorm=I=-16:TP=-1.5:LRA=9"
    )
    try:
        run_ffmpeg(["-i", str(src), "-af", af, "-ar", "44100", "-ac", "1", "-c:a", "aac", "-b:a", "160k", str(tmp)])
        if tmp.exists() and tmp.stat().st_size > 800:
            tmp.replace(dst)
            return dst
    except Exception:
        tmp.unlink(missing_ok=True)
    return src


class TTSProvider:
    name = "base"
    is_mock = False
    model = ""
    voice = ""
    cache_key = "base"

    async def synth(self, text: str, out_path: Path) -> Path:
        raise NotImplementedError

    async def _finalize(self, raw_path: Path, out_base: Path, text: str, polish: bool) -> Path:
        final = raw_path
        if polish and settings.kaikou_audio_polish and not self.is_mock:
            polished_target = out_base.with_suffix(".m4a")
            final = await asyncio.to_thread(_polish_kaikou, raw_path, polished_target)
            if final != raw_path and raw_path.exists():
                raw_path.unlink(missing_ok=True)
        if not self.is_mock:
            archive_media(
                "audio",
                final,
                meta={"provider": self.name, "model": self.model, "voice": self.voice, "text": text, "kaikou_polish": polish},
                tag=out_base.stem,
            )
        return final


class MockTTS(TTSProvider):
    """Silent placeholder with a realistic length (~4.5 chars/sec)."""

    name = "mock"
    is_mock = True
    model = "mock-silence"
    voice = "silence"
    cache_key = "mock"

    async def synth(self, text, out_path):
        dur = max(0.8, len(text) / 4.5)
        out = out_path.with_suffix(".m4a")
        out.parent.mkdir(parents=True, exist_ok=True)
        await asyncio.to_thread(
            run_ffmpeg,
            ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", f"{dur:.2f}", "-c:a", "aac", str(out)],
        )
        return out


class EdgeTTS(TTSProvider):
    """Free Edge TTS fallback with Kaikou audio polish."""

    def __init__(self, profile: ModelProfile | None = None):
        self.profile = profile
        self.name = profile.provider_label if profile else "Edge TTS"
        self.model = "edge-tts"
        self.voice = (profile.voice if profile and profile.voice else settings.edge_tts_voice)
        self.polish = bool((profile.extra or {}).get("kaikou_polish", True)) if profile else True
        self.cache_key = f"edge:{self.voice}:{int(self.polish)}"

    async def synth(self, text, out_path):
        out_path.parent.mkdir(parents=True, exist_ok=True)
        raw = out_path.with_suffix(".raw.mp3")
        try:
            import edge_tts

            await edge_tts.Communicate(text, self.voice, rate="+6%").save(str(raw))
            if raw.stat().st_size < 1000:
                raise RuntimeError("empty audio")
            return await self._finalize(raw, out_path, text, self.polish)
        except Exception:  # noqa: BLE001
            raw.unlink(missing_ok=True)
            return await MockTTS().synth(text, out_path)


class SiliconFlowTTS(TTSProvider):
    """SiliconFlow / OpenAI-compatible /audio/speech (CosyVoice2, MOSS-TTSD, or local Qwen3-TTS/VoxCPM)."""

    def __init__(self, profile: ModelProfile):
        self.profile = profile
        self.name = profile.provider_label or "SiliconFlow TTS"
        self.model = profile.model
        self.voice = profile.voice_reference_audio or profile.voice or "FunAudioLLM/CosyVoice2-0.5B:claire"
        self.polish = bool((profile.extra or {}).get("kaikou_polish", True))
        self.speed = float((profile.extra or {}).get("speed", 1.04))
        self.cache_key = f"{profile.id}:{self.model}:{self.voice}:{self.speed}:{int(self.polish)}"

    async def synth(self, text, out_path):
        key = resolve_api_key(self.profile)
        base = self.profile.base_url.rstrip("/")
        if not base:
            raise RuntimeError(f"配音模型「{self.profile.label}」未配置 Base URL")
        headers = {"Content-Type": "application/json"}
        if key:
            headers["Authorization"] = f"Bearer {key}"
        elif self.profile.provider_type == "siliconflow_tts":
            raise RuntimeError(f"配音模型「{self.profile.label}」未配置 API Key")

        payload = {
            "model": self.model,
            "input": text.strip(),
            "voice": self.voice,
            "response_format": "mp3",
            "speed": self.speed,
        }
        out_path.parent.mkdir(parents=True, exist_ok=True)
        raw = out_path.with_suffix(".raw.mp3")
        async with httpx.AsyncClient(timeout=90) as client:
            r = await client.post(f"{base}/audio/speech", headers=headers, json=payload)
            if r.status_code >= 400:
                raise RuntimeError(f"{self.name} 配音失败 {r.status_code}: {r.text[:400]}")
            raw.write_bytes(r.content)
        if raw.stat().st_size < 800:
            raw.unlink(missing_ok=True)
            raise RuntimeError(f"{self.name} 返回空音频")
        return await self._finalize(raw, out_path, text, self.polish)


class VolcTTS(TTSProvider):
    """Volcengine (Doubao) speech synthesis HTTP API v1."""

    def __init__(self, profile: ModelProfile | None = None):
        self.profile = profile
        self.name = profile.provider_label if profile else "Volcengine TTS"
        self.model = "volcano_tts"
        self.voice = (profile.voice if profile and profile.voice else settings.volc_tts_voice)
        extra = (profile.extra if profile else {}) or {}
        self.appid = extra.get("appid") or settings.volc_tts_appid
        self.cluster = extra.get("cluster") or settings.volc_tts_cluster
        self.token = resolve_api_key(profile) if profile else settings.volc_tts_token
        self.polish = bool(extra.get("kaikou_polish", True))
        self.cache_key = f"volc:{self.voice}:{int(self.polish)}"

    async def synth(self, text, out_path):
        if not (self.appid and self.token):
            raise RuntimeError("未配置豆包 TTS 的 AppID / Token")
        body = {
            "app": {"appid": self.appid, "token": "access_token", "cluster": self.cluster},
            "user": {"uid": "shopfilm"},
            "audio": {"voice_type": self.voice, "encoding": "mp3", "speed_ratio": 1.05},
            "request": {"reqid": uuid.uuid4().hex, "text": text, "operation": "query"},
        }
        async with httpx.AsyncClient(timeout=60) as client:
            r = await client.post(
                "https://openspeech.bytedance.com/api/v1/tts",
                headers={"Authorization": f"Bearer;{self.token}"},
                json=body,
            )
            r.raise_for_status()
            data = r.json()
        if data.get("code") != 3000:
            raise RuntimeError(f"豆包 TTS 失败: {data.get('message')}")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        raw = out_path.with_suffix(".raw.mp3")
        raw.write_bytes(base64.b64decode(data["data"]))
        return await self._finalize(raw, out_path, text, self.polish)
