"""AI provider adapters driven dynamically by model_registry."""
from __future__ import annotations

import httpx

from ..model_registry import ModelProfile, get_active_profile, get_profile, resolve_api_key
from .image import ArkSeedreamImage, ImageProvider, MockImage
from .tts import EdgeTTS, MockTTS, SiliconFlowTTS, TTSProvider, VolcTTS
from .video import ArkSeedanceVideo, MockVideo, VideoProvider


def get_llm_profile() -> ModelProfile:
    return get_active_profile("llm")


def get_image_provider() -> ImageProvider:
    p = get_active_profile("image")
    if p.is_mock or p.provider_type == "mock":
        return MockImage()
    return ArkSeedreamImage(p)


def get_video_provider() -> VideoProvider:
    p = get_active_profile("video")
    if p.is_mock or p.provider_type == "mock":
        return MockVideo()
    return ArkSeedanceVideo(p)


def get_tts_provider() -> TTSProvider:
    p = get_active_profile("tts")
    if p.is_mock or p.provider_type == "mock":
        return MockTTS()
    if p.provider_type in ("siliconflow_tts", "openai_tts"):
        return SiliconFlowTTS(p)
    if p.provider_type == "volc_tts":
        return VolcTTS(p)
    if p.provider_type == "edge_tts":
        return EdgeTTS(p)
    return MockTTS()


def providers_info() -> dict:
    llm = get_active_profile("llm")
    img = get_active_profile("image")
    vid = get_active_profile("video")
    tts = get_active_profile("tts")
    return {
        "llm": {"provider": llm.provider_label, "model": llm.model, "is_mock": llm.is_mock, "profile_id": llm.id},
        "vlm": {"provider": llm.provider_label, "model": llm.vlm_model or llm.model, "is_mock": llm.is_mock, "profile_id": llm.id},
        "image": {"provider": img.provider_label, "model": img.model, "is_mock": img.is_mock, "profile_id": img.id},
        "video": {"provider": vid.provider_label, "model": vid.model, "is_mock": vid.is_mock, "profile_id": vid.id},
        "tts": {"provider": tts.provider_label, "model": tts.voice or tts.model, "is_mock": tts.is_mock, "profile_id": tts.id},
    }


async def test_profile_connection(profile_id: str) -> dict:
    """Zero/minimal-cost connectivity & auth check for a configured profile."""
    p = get_profile(profile_id)
    if not p:
        raise ValueError("模型配置不存在")
    if p.is_mock or p.provider_type == "mock":
        return {"ok": True, "message": "Mock 模式无需外部连接，随时可用"}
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
