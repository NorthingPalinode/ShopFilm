"""Text-to-speech adapters + whole-script synthesis.

Why whole-script: synthesizing every shot line separately makes each line start/end with
"reading" intonation, so the narration sounds like stitched announcements. We synthesize the
entire narration in ONE request (continuous prosody), get word-level timestamps from the
provider, and cut the audio back into per-shot clips at the gaps between lines.

Providers:
- PlanTTS: Volcengine Ark Agent Plan · Doubao seed-tts-2.0 (word timestamps + natural-language
  style instruction via `context_texts`).  Preferred.
- EdgeTTS: free, WordBoundary timestamps.
- SiliconFlowTTS / VolcTTS (v1): kept for user-imported custom profiles; no timestamps
  (falls back to per-line synthesis).
"""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import re
import uuid
from dataclasses import dataclass, field
from pathlib import Path

import httpx

from ...config import settings
from ..archive import archive_media
from ..media import probe, run_ffmpeg, short_hash
from ..model_registry import ModelProfile, resolve_api_key

log = logging.getLogger("shopfilm.tts")
PLAN_TTS_URL = "https://openspeech.bytedance.com/api/v3/plan/tts/unidirectional"
DEFAULT_STYLE = "像街角小店的老板跟熟客随口聊天，语气轻松自然、带点笑意，不要播音腔"

# Gentle polish: rumble cut + loudness only. No compressor / silence trimming (those strip breaths
# and tails and make speech sound robotic).
LIGHT_POLISH = "highpass=f=70,loudnorm=I=-16:TP=-1.5:LRA=11"

_PUNCT_RE = re.compile(r"[\s，。！？、；：,.!?;:…—\-“”\"'‘’（）()《》【】\[\]~·]+")
_END_RE = re.compile(r"[。！？!?…~]$")


def norm_chars(s: str) -> str:
    return _PUNCT_RE.sub("", s or "")


@dataclass
class Token:
    text: str
    start: float
    end: float


@dataclass
class ScriptClip:
    path: Path | None
    duration: float = 0.0
    words: list = field(default_factory=list)  # [[text, start, end]] relative to clip start


class TTSProvider:
    name = "base"
    is_mock = False
    model = ""
    voice = ""
    cache_key = "base"
    supports_tokens = False

    async def synth(self, text: str, out_path: Path) -> Path:
        """Single utterance -> polished audio file (suffix chosen by provider)."""
        raw, _ = await self.synth_tokens(text, out_path.with_suffix(".raw.mp3"))
        return await self._finalize(raw, out_path, text)

    async def synth_tokens(self, text: str, raw_path: Path) -> tuple[Path, list[Token]]:
        raise NotImplementedError

    async def _finalize(self, raw_path: Path, out_base: Path, text: str) -> Path:
        final = raw_path
        if not self.is_mock:
            target = out_base.with_suffix(".m4a")
            final = await asyncio.to_thread(_polish, raw_path, target)
            if final != raw_path and raw_path.exists():
                raw_path.unlink(missing_ok=True)
            archive_media(
                "audio", final,
                meta={"provider": self.name, "model": self.model, "voice": self.voice, "text": text},
                tag=out_base.stem,
            )
        return final


def _polish(src: Path, dst: Path) -> Path:
    tmp = dst.with_suffix(".polish.m4a")
    try:
        run_ffmpeg(["-i", str(src), "-af", LIGHT_POLISH, "-ar", "44100", "-ac", "1", "-c:a", "aac", "-b:a", "160k", str(tmp)])
        if tmp.exists() and tmp.stat().st_size > 800:
            tmp.replace(dst)
            return dst
    except Exception:  # noqa: BLE001
        tmp.unlink(missing_ok=True)
    return src


# ================================================================ providers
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


class PlanTTS(TTSProvider):
    """Volcengine Ark Agent Plan · Doubao speech synthesis 2.0 (seed-tts-2.0)."""

    supports_tokens = True

    def __init__(self, profile: ModelProfile):
        self.profile = profile
        extra = profile.extra or {}
        self.name = profile.provider_label or "Volcengine Agent Plan"
        self.model = profile.model or "doubao-seed-tts-2.0"
        self.voice = profile.voice or "zh_female_vv_uranus_bigtts"
        self.style = (extra.get("style") or DEFAULT_STYLE).strip()
        self.speech_rate = int(extra.get("speech_rate") or 0)
        self.cache_key = f"plan:{self.voice}:{self.speech_rate}:{short_hash(self.style)}:c2"

    async def synth_tokens(self, text, raw_path):
        key = resolve_api_key(self.profile)
        if not key:
            raise RuntimeError("未配置 Agent Plan API Key（ARK_AGENT_PLAN_API_KEY）")
        req: dict = {
            "text": text,
            "speaker": self.voice,
            "audio_params": {"format": "mp3", "sample_rate": 24000, "speech_rate": self.speech_rate, "enable_subtitle": True},
        }
        if self.style:
            req["additions"] = json.dumps({"context_texts": [self.style]}, ensure_ascii=False)
        headers = {"X-Api-Key": key, "X-Api-Resource-Id": "seed-tts-2.0", "Content-Type": "application/json"}
        audio, tokens = bytearray(), []
        async with httpx.AsyncClient(timeout=120) as client:
            async with client.stream("POST", PLAN_TTS_URL, headers=headers,
                                     json={"user": {"uid": "shopfilm"}, "req_params": req}) as r:
                if r.status_code >= 400:
                    body = (await r.aread()).decode("utf-8", "replace")
                    raise RuntimeError(f"豆包语音 2.0 请求失败 {r.status_code}: {body[:300]}")
                async for line in r.aiter_lines():
                    if not line.strip():
                        continue
                    d = json.loads(line)
                    code = d.get("code", 0)
                    if code not in (0, 20000000):
                        raise RuntimeError(f"豆包语音 2.0 合成失败 {code}: {d.get('message', '')[:300]}")
                    if d.get("data"):
                        audio += base64.b64decode(d["data"])
                    for w in ((d.get("sentence") or {}).get("words") or []):
                        tokens.append(Token(w["word"], float(w["startTime"]), float(w["endTime"])))
        if len(audio) < 800:
            raise RuntimeError("豆包语音 2.0 返回空音频")
        raw_path.parent.mkdir(parents=True, exist_ok=True)
        raw_path.write_bytes(bytes(audio))
        return raw_path, tokens


class EdgeTTS(TTSProvider):
    """Free Edge TTS (WordBoundary timestamps)."""

    supports_tokens = True

    def __init__(self, profile: ModelProfile | None = None):
        self.profile = profile
        self.name = profile.provider_label if profile else "Edge TTS"
        self.model = "edge-tts"
        self.voice = (profile.voice if profile and profile.voice else settings.edge_tts_voice)
        rate = int(((profile.extra or {}) if profile else {}).get("speech_rate") or 0)
        self.rate = f"{'+' if rate >= 0 else ''}{max(-50, min(100, rate)) // 2 + 4}%"
        self.cache_key = f"edge:{self.voice}:{self.rate}"

    async def synth_tokens(self, text, raw_path):
        import edge_tts

        raw_path.parent.mkdir(parents=True, exist_ok=True)
        tokens: list[Token] = []
        with raw_path.open("wb") as f:
            async for ch in edge_tts.Communicate(text, self.voice, rate=self.rate, boundary="WordBoundary").stream():
                if ch["type"] == "audio":
                    f.write(ch["data"])
                elif ch["type"] == "WordBoundary":
                    st = ch["offset"] / 1e7
                    tokens.append(Token(ch["text"], st, st + ch["duration"] / 1e7))
        if raw_path.stat().st_size < 1000:
            raise RuntimeError("Edge TTS 返回空音频")
        return raw_path, tokens


class SiliconFlowTTS(TTSProvider):
    """OpenAI-compatible /audio/speech (user-imported custom profiles). No timestamps."""

    def __init__(self, profile: ModelProfile):
        self.profile = profile
        self.name = profile.provider_label or "OpenAI-compatible TTS"
        self.model = profile.model
        self.voice = profile.voice_reference_audio or profile.voice or ""
        self.speed = float((profile.extra or {}).get("speed", 1.0))
        self.cache_key = f"{profile.id}:{self.model}:{self.voice}:{self.speed}"

    async def synth_tokens(self, text, raw_path):
        key = resolve_api_key(self.profile)
        base = self.profile.base_url.rstrip("/")
        if not base:
            raise RuntimeError(f"配音模型「{self.profile.label}」未配置 Base URL")
        headers = {"Content-Type": "application/json"}
        if key:
            headers["Authorization"] = f"Bearer {key}"
        payload = {"model": self.model, "input": text.strip(), "voice": self.voice, "response_format": "mp3", "speed": self.speed}
        raw_path.parent.mkdir(parents=True, exist_ok=True)
        async with httpx.AsyncClient(timeout=90) as client:
            r = await client.post(f"{base}/audio/speech", headers=headers, json=payload)
            if r.status_code >= 400:
                raise RuntimeError(f"{self.name} 配音失败 {r.status_code}: {r.text[:400]}")
            raw_path.write_bytes(r.content)
        if raw_path.stat().st_size < 800:
            raise RuntimeError(f"{self.name} 返回空音频")
        return raw_path, []


class VolcTTS(TTSProvider):
    """Volcengine (Doubao) speech synthesis HTTP API v1 (AppID + Token). No timestamps."""

    def __init__(self, profile: ModelProfile | None = None):
        self.profile = profile
        self.name = profile.provider_label if profile else "Volcengine TTS"
        self.model = "volcano_tts"
        self.voice = (profile.voice if profile and profile.voice else settings.volc_tts_voice)
        extra = (profile.extra if profile else {}) or {}
        self.appid = extra.get("appid") or settings.volc_tts_appid
        self.cluster = extra.get("cluster") or settings.volc_tts_cluster
        self.token = resolve_api_key(profile) if profile else settings.volc_tts_token
        self.cache_key = f"volc:{self.voice}"

    async def synth_tokens(self, text, raw_path):
        if not (self.appid and self.token):
            raise RuntimeError("未配置豆包 TTS 的 AppID / Token")
        body = {
            "app": {"appid": self.appid, "token": "access_token", "cluster": self.cluster},
            "user": {"uid": "shopfilm"},
            "audio": {"voice_type": self.voice, "encoding": "mp3", "speed_ratio": 1.0},
            "request": {"reqid": uuid.uuid4().hex, "text": text, "operation": "query"},
        }
        async with httpx.AsyncClient(timeout=60) as client:
            r = await client.post("https://openspeech.bytedance.com/api/v1/tts",
                                  headers={"Authorization": f"Bearer;{self.token}"}, json=body)
            r.raise_for_status()
            data = r.json()
        if data.get("code") != 3000:
            raise RuntimeError(f"豆包 TTS 失败: {data.get('message')}")
        raw_path.parent.mkdir(parents=True, exist_ok=True)
        raw_path.write_bytes(base64.b64decode(data["data"]))
        return raw_path, []


# ================================================================ whole-script synthesis
def _line_spans(lines: list[str], tokens: list[Token]) -> list[tuple[float, float, list[Token]]] | None:
    """Assign provider tokens to script lines by counting (punctuation-free) characters."""
    need = [len(norm_chars(l)) for l in lines]
    if not tokens or sum(need) == 0:
        return None
    toks = [(t, len(norm_chars(t.text))) for t in tokens]
    toks = [(t, n) for t, n in toks if n > 0]
    if abs(sum(n for _, n in toks) - sum(need)) > max(2, sum(need) // 20):
        return None  # normalization mismatch (e.g. digits read out) -> caller falls back
    spans, i = [], 0
    for li, n_line in enumerate(need):
        if n_line == 0:
            spans.append(None)
            continue
        got, mine = 0, []
        while i < len(toks) and (got < n_line or li == len(need) - 1):
            t, n = toks[i]
            mine.append(t)
            got += n
            i += 1
        if not mine:
            return None
        spans.append((mine[0].start, mine[-1].end, mine))
    return spans  # type: ignore[return-value]


def _speech_end(src: Path, total: float) -> float:
    """Detect where audible speech actually ends in `src` (guards against provider tail timestamps ending early)."""
    try:
        out = run_ffmpeg(["-loglevel", "info", "-i", str(src), "-af", "silencedetect=noise=-42dB:d=0.12", "-f", "null", "-"])
    except Exception:  # noqa: BLE001
        return total
    starts = [float(m) for m in re.findall(r"silence_start:\s*([\d.]+)", out)]
    ends = [float(m) for m in re.findall(r"silence_end:\s*([\d.]+)", out)]
    if not starts:
        return total
    # Only trust a silence region that reaches the very end of the file (trailing silence).
    if len(starts) > len(ends) or (ends and abs(ends[-1] - total) <= 0.15):
        return max(0.0, min(total, starts[-1]))
    return total


def _expand_compressed_tail(toks: list[Token], actual_end: float) -> list[Token]:
    """Doubao seed-tts-2.0 sometimes emits dummy 60ms timestamps for the final 2-3 words of an utterance.

    When audible speech continues well past the last token's reported end, stretch that trailing compressed
    run across the real remaining duration so ASS karaoke subtitles stay aligned with the voice.
    """
    if not toks or actual_end <= toks[-1].end + 0.12:
        return toks
    # Walk backwards over the trailing run of suspiciously short (<= 80ms) tokens.
    j = len(toks) - 1
    while j > 0 and (toks[j].end - toks[j].start) <= 0.085:
        j -= 1
    if (toks[j].end - toks[j].start) > 0.085 and j < len(toks) - 1:
        j += 1
    anchor = toks[j].start
    span = actual_end - anchor
    count = len(toks) - j
    if count <= 0 or span <= 0:
        return toks
    out = list(toks[:j])
    for m, t in enumerate(toks[j:]):
        out.append(Token(t.text, anchor + span * m / count, anchor + span * (m + 1) / count))
    return out


def _cut(src: Path, dst: Path, start: float, end: float) -> None:
    dur = max(0.2, end - start)
    run_ffmpeg([
        "-ss", f"{start:.3f}", "-t", f"{dur:.3f}", "-i", str(src),
        "-af", f"afade=t=in:d=0.02,afade=t=out:st={max(0, dur - 0.08):.3f}:d=0.08",
        "-ar", "44100", "-ac", "1", "-c:a", "aac", "-b:a", "160k", str(dst),
    ])


async def synth_script(provider: TTSProvider, lines: list[str], base: Path) -> list[ScriptClip]:
    """Synthesize all narration lines in one pass and split into per-line clips.

    Lines that are empty yield ScriptClip(None). Falls back to per-line synthesis when the
    provider has no timestamps or the alignment fails.
    """
    base.parent.mkdir(parents=True, exist_ok=True)
    idx = [i for i, l in enumerate(lines) if (l or "").strip()]
    out: list[ScriptClip] = [ScriptClip(None) for _ in lines]
    if not idx:
        return out
    if provider.supports_tokens and not provider.is_mock and len(idx) > 0:
        parts = []
        for i in idx:
            t = lines[i].strip()
            parts.append(t if _END_RE.search(t) else t + "。")
        full_text = "".join(parts)
        try:
            raw, tokens = await provider.synth_tokens(full_text, base.with_suffix(".full.raw.mp3"))
            spans = _line_spans([lines[i] for i in idx], tokens)
            if spans:
                full = await asyncio.to_thread(_polish, raw, base.with_suffix(".full.m4a"))
                total = probe(full).get("duration") or (tokens[-1].end + 0.3)
                actual_end = await asyncio.to_thread(_speech_end, full, total)
                for k, i in enumerate(idx):
                    s0, e0, toks = spans[k]
                    is_last = k + 1 == len(spans)
                    prev_end = spans[k - 1][1] if k > 0 else 0.0
                    next_start = spans[k + 1][0] if not is_last else total
                    start = max((prev_end + s0) / 2 if k > 0 else 0.0, s0 - 0.06)
                    if is_last:
                        # Never trust a truncated tail timestamp on the final line: keep all audible speech + tail.
                        end = min(total, max(e0 + 0.25, actual_end + 0.22))
                        toks = _expand_compressed_tail(toks, min(end, actual_end))
                    else:
                        gap_mid = (e0 + next_start) / 2
                        # Give compressed line-end tokens breathing room up to midpoint (capped before next line starts).
                        end = min(max(e0 + 0.05, next_start - 0.06), max(min(gap_mid, e0 + 0.45), e0 + 0.25))
                    clip = base.parent / f"{base.name}_{i}.m4a"
                    await asyncio.to_thread(_cut, full, clip, start, end)
                    words = [[t.text, round(t.start - start, 3), round(t.end - start, 3)] for t in toks]
                    out[i] = ScriptClip(clip, probe(clip).get("duration") or round(end - start, 3), words)
                archive_media("audio", full, meta={"provider": provider.name, "model": provider.model,
                                                   "voice": provider.voice, "text": full_text}, tag=base.stem)
                raw.unlink(missing_ok=True)
                return out
        except Exception:  # noqa: BLE001
            log.warning("whole-script TTS failed, falling back to per-line synthesis", exc_info=True)
    for i in idx:
        clip_base = base.parent / f"{base.name}_{i}"
        path = await provider.synth(lines[i].strip(), clip_base)
        out[i] = ScriptClip(path, probe(path).get("duration") or 0.0, [])
    return out
