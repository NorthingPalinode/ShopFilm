"""AI provider adapters driven dynamically by model_registry."""
from __future__ import annotations

import httpx

from ..model_registry import ModelProfile, get_active_profile, get_profile, resolve_api_key
from .image import ArkSeedreamImage, ImageProvider, MockImage
from .tts import EdgeTTS, MockTTS, PlanTTS, SiliconFlowTTS, TTSProvider, VolcTTS
from .video import ArkSeedanceVideo, MiniMaxVideo, MockVideo, VideoProvider


def get_llm_profile() -> ModelProfile:
    return get_active_profile("llm")


def get_image_provider() -> ImageProvider:
    p = get_active_profile("image")
    if p.is_mock or p.provider_type == "mock":
        return MockImage()
    return ArkSeedreamImage(p)


def get_video_provider(profile_id: str | None = None, resolution: str | None = None) -> VideoProvider:
    from ..model_registry import video_profile

    p = video_profile(profile_id, resolution)
    if p.is_mock or p.provider_type == "mock":
        return MockVideo()
    if p.provider_type == "minimax_video":
        return MiniMaxVideo(p)
    return ArkSeedanceVideo(p)


def get_tts_provider(voice_key: str | None = None, style: str | None = None, speech_rate: int | None = None) -> TTSProvider:
    from ..model_registry import project_voice

    p = project_voice(voice_key, style, speech_rate)
    if p.is_mock or p.provider_type == "mock":
        return MockTTS()
    if p.provider_type == "plan_tts":
        return PlanTTS(p)
    if p.provider_type in ("siliconflow_tts", "openai_tts"):
        return SiliconFlowTTS(p)
    if p.provider_type == "volc_tts":
        return VolcTTS(p)
    if p.provider_type == "edge_tts":
        return EdgeTTS(p)
    return MockTTS()


PREVIEW_TEXT = "你看这杯，分层多清楚。喝前搅一搅，香味就上来了。新品第二杯半价，挺适合下午茶。"


async def preview_voice(key: str, style: str | None, speech_rate: int | None, text: str | None) -> str:
    """Synthesize a short sample with a catalog voice without changing the active selection."""
    import dataclasses

    from ...config import STORAGE_DIR
    from ..media import short_hash
    from ..model_registry import VOICE_CATALOG

    v = next((x for x in VOICE_CATALOG if x["key"] == key), None)
    if not v:
        raise ValueError("音色不存在")
    base = get_profile(v["profile_id"])
    if not base:
        raise ValueError("音色对应的模型配置不存在")
    extra = {**(base.extra or {})}
    if style is not None:
        extra["style"] = style
    if speech_rate is not None:
        extra["speech_rate"] = speech_rate
    prof = dataclasses.replace(base, voice=v["voice"], extra=extra)
    provider = PlanTTS(prof) if prof.provider_type == "plan_tts" else EdgeTTS(prof)
    sample = (text or PREVIEW_TEXT).strip()[:120]
    out = STORAGE_DIR / "cache" / "voice_preview" / short_hash(provider.cache_key, sample)
    final = out.with_suffix(".m4a")
    if not final.exists():
        raw, _ = await provider.synth_tokens(sample, out.with_suffix(".raw.mp3"))
        import asyncio

        from .tts import _polish
        await asyncio.to_thread(_polish, raw, final)
        raw.unlink(missing_ok=True)
    return f"/media/cache/voice_preview/{final.name}"


def _voice_label(p: ModelProfile) -> str:
    from ..model_registry import VOICE_CATALOG

    v = next((x for x in VOICE_CATALOG if x["profile_id"] == p.id and x["voice"] == p.voice), None)
    return v["name"] if v else (p.voice or p.model)


def providers_info(project=None) -> dict:
    from ..model_registry import model_display_name, project_voice, video_profile
    llm = get_active_profile("llm")
    img = get_active_profile("image")
    vid = video_profile(project.video_profile_id, project.video_resolution) if project else get_active_profile("video")
    tts = project_voice(project.voice_key) if project else get_active_profile("tts")
    return {
        "llm": {"provider": llm.provider_label, "model": llm.model, "is_mock": llm.is_mock, "profile_id": llm.id},
        "vlm": {"provider": llm.provider_label, "model": llm.vlm_model or llm.model, "is_mock": llm.is_mock, "profile_id": llm.id},
        "image": {"provider": img.provider_label, "model": img.model, "is_mock": img.is_mock, "profile_id": img.id},
        "video": {"provider": vid.provider_label, "model": model_display_name(vid), "is_mock": vid.is_mock, "profile_id": vid.id},
        "tts": {"provider": tts.provider_label, "model": _voice_label(tts), "is_mock": tts.is_mock, "profile_id": tts.id},
    }


async def test_profile_connection(profile_id: str) -> dict:
    """Zero/minimal-cost connectivity & auth check for a configured profile."""
    p = get_profile(profile_id)
    if not p:
        raise ValueError("模型配置不存在")
    if p.is_mock or p.provider_type == "mock":
        return {"ok": True, "message": "Mock 模式无需外部连接，随时可用"}
    if p.provider_type == "plan_tts":
        try:
            import tempfile
            from pathlib import Path
            with tempfile.TemporaryDirectory() as d:
                await PlanTTS(p).synth_tokens("你好", Path(d) / "t.mp3")
            return {"ok": True, "message": f"豆包语音 2.0 合成正常（音色 {p.voice}）"}
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "message": str(e)[:300]}
    if p.provider_type == "edge_tts":
        return {"ok": True, "message": f"Edge TTS 免费音色（{p.voice}）已就绪"}

    key = resolve_api_key(p)
    if not key and p.provider_type not in ("openai_tts",):
        return {"ok": False, "message": "未配置 API Key"}
    base = p.base_url.rstrip("/")
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"} if key else {"Content-Type": "application/json"}

    try:
        async with httpx.AsyncClient(timeout=20) as client:
            if p.slot == "llm":
                r = await client.post(
                    f"{base}/chat/completions",
                    headers=headers,
                    json={"model": p.model, "messages": [{"role": "user", "content": "hi"}], "max_tokens": 5},
                )
                if r.status_code == 200:
                    return {"ok": True, "message": f"连接成功，模型 {p.model} 响应正常"}
                return {"ok": False, "message": f"HTTP {r.status_code}: {r.text[:260]}"}
            if p.slot == "image":
                # Zero-cost validation probe: missing prompt passes model auth with 400 MissingParameter
                r = await client.post(f"{base}/images/generations", headers=headers, json={"model": p.model, "prompt": ""})
                if r.status_code == 200 or (r.status_code == 400 and "MissingParameter" in r.text):
                    return {"ok": True, "message": f"鉴权与模型白名单通过（{p.model} 可用，未消耗额度）"}
                return {"ok": False, "message": f"HTTP {r.status_code}: {r.text[:260]}"}
            if p.slot == "video" and p.provider_type == "minimax_video":
                # Zero-cost probe: a request without text is rejected with 400 after auth; no task is created
                r = await client.post(f"{base}/v2/video_generation", headers=headers,
                                      json={"model": p.model, "content": [], "resolution": "480P", "duration": 4})
                if r.status_code == 400:
                    return {"ok": True, "message": f"MiniMax 鉴权通过（{p.model}，未消耗额度）"}
                hint = "（国内账号用 https://api.minimax.cn，海外账号用 https://api.minimax.io）" if r.status_code == 401 else ""
                return {"ok": False, "message": f"HTTP {r.status_code}: {r.text[:220]}{hint}"}
            if p.slot == "video":
                # Zero-cost validation probe: empty content checks auth + model eligibility
                r = await client.post(f"{base}/contents/generations/tasks", headers=headers, json={"model": p.model, "content": []})
                if r.status_code == 200 or (r.status_code == 400 and "UnsupportedModel" not in r.text):
                    return {"ok": True, "message": f"鉴权与视频模型通过（{p.model} 可用，未消耗额度）"}
                hint = ""
                if "does not support the agent plan feature" in r.text:
                    hint = "（注：Agent Plan 视频模型仅支持 Large/Max 套餐，Small/Medium 请导入按量付费 Ark Key）"
                return {"ok": False, "message": f"HTTP {r.status_code}: {r.text[:220]}{hint}"}
            if p.slot == "tts":
                if p.provider_type == "volc_tts":
                    appid = (p.extra or {}).get("appid")
                    if not appid:
                        return {"ok": False, "message": "未配置豆包 TTS 的 AppID"}
                    return {"ok": True, "message": f"豆包 TTS 配置完整（AppID: {appid[:4]}•••，音色: {p.voice}）"}
                # SiliconFlow / OpenAI-compatible TTS: check /models or tiny probe
                r = await client.get(f"{base}/models", headers=headers)
                if r.status_code == 200:
                    return {"ok": True, "message": f"语音服务鉴权通过（{p.model} · {p.voice}）"}
                return {"ok": False, "message": f"HTTP {r.status_code}: {r.text[:240]}"}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "message": f"连接异常：{e}"}
    return {"ok": True, "message": "配置已检查"}
