"""Model catalog & runtime selection registry.

Supports built-in preset profiles (backed by env keys) and user-imported custom profiles
persisted in `storage/model_settings.json` (gitignored).
"""
from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Literal

from ..config import STORAGE_DIR, settings

Slot = Literal["llm", "image", "video", "tts"]
SLOTS: tuple[Slot, ...] = ("llm", "image", "video", "tts")
SETTINGS_PATH = STORAGE_DIR / "model_settings.json"


@dataclass
class ModelProfile:
    id: str
    slot: Slot
    label: str
    provider_type: str  # openai_compatible | ark_image | ark_video | siliconflow_tts | openai_tts | edge_tts | volc_tts | mock
    provider_label: str
    model: str
    vlm_model: str = ""  # optional vision model override for llm slot
    base_url: str = ""
    api_key: str = ""  # empty for preset -> resolved dynamically from env_key_name
    env_key_name: str = ""  # e.g. siliconflow_api_key | ark_agent_plan_api_key | ark_api_key
    voice: str = ""
    voice_reference_audio: str = ""  # optional voice clone reference path/URI (kaikou-inspired)
    extra: dict = field(default_factory=dict)  # e.g. resolution, supports_last_frame, int_duration, appid, cluster
    is_preset: bool = False
    is_mock: bool = False
    description: str = ""


def _env_key(name: str) -> str:
    if not name:
        return ""
    return getattr(settings, name, "") or ""


def builtin_presets() -> list[ModelProfile]:
    sf_base = settings.siliconflow_base_url
    plan_base = settings.ark_agent_plan_base_url
    ark_base = settings.ark_base_url
    return [
        # ---- Slot 1: LLM / VLM (SOTA SiliconFlow + Volcengine Agent Plan presets)
        ModelProfile(
            id="preset_sf_deepseek_v41_flash",
            slot="llm",
            label="硅基流动 · DeepSeek-V4.1-Flash（推荐 · 最新 V4.1 多模态）",
            provider_type="openai_compatible",
            provider_label="SiliconFlow",
            model="deepseek-ai/DeepSeek-V4.1-Flash",
            vlm_model="deepseek-ai/DeepSeek-V4.1-Flash",
            base_url=sf_base,
            env_key_name="siliconflow_api_key",
            is_preset=True,
            description="最新 DeepSeek-V4.1 原生多模态，文案创意、结构化分镜与商品识图一体化",
        ),
        ModelProfile(
            id="preset_sf_deepseek_v4_pro",
            slot="llm",
            label="硅基流动 · DeepSeek-V4-Pro（旗舰推理）+ DeepSeek-V4.1-Flash（识图）",
            provider_type="openai_compatible",
            provider_label="SiliconFlow",
            model="deepseek-ai/DeepSeek-V4-Pro",
            vlm_model="deepseek-ai/DeepSeek-V4.1-Flash",
            base_url=sf_base,
            env_key_name="siliconflow_api_key",
            is_preset=True,
            description="DeepSeek V4 旗舰版写创意与分镜，商品识图自动调用 DeepSeek-V4.1-Flash",
        ),
        ModelProfile(
            id="preset_plan_deepseek_v41_flash",
            slot="llm",
            label="Agent Plan · DeepSeek-V4.1-Flash（最新 V4.1 多模态）",
            provider_type="openai_compatible",
            provider_label="Volcengine Agent Plan",
            model="deepseek-v4.1-flash",
            vlm_model="deepseek-v4.1-flash",
            base_url=plan_base,
            env_key_name="ark_agent_plan_api_key",
            is_preset=True,
            description="火山方舟 Agent Plan 专属通道，1M 上下文，支持文本+图片输入",
        ),
        ModelProfile(
            id="preset_plan_doubao_seed_21_pro",
            slot="llm",
            label="Agent Plan · Doubao-Seed-2.1-Pro（豆包旗舰多模态）",
            provider_type="openai_compatible",
            provider_label="Volcengine Agent Plan",
            model="doubao-seed-2.1-pro",
            vlm_model="doubao-seed-2.1-pro",
            base_url=plan_base,
            env_key_name="ark_agent_plan_api_key",
            is_preset=True,
            description="字节新一代旗舰多模态模型，中文商业广告文案与商品识图表现极佳",
        ),
        ModelProfile(
            id="preset_plan_glm_54",
            slot="llm",
            label="Agent Plan · GLM-5.4（旗舰多模态）",
            provider_type="openai_compatible",
            provider_label="Volcengine Agent Plan",
            model="glm-5.4",
            vlm_model="glm-5.4",
            base_url=plan_base,
            env_key_name="ark_agent_plan_api_key",
            is_preset=True,
            description="最新 GLM-5.4 旗舰，原生多模态视觉理解与长文策划",
        ),
        ModelProfile(
            id="preset_plan_kimi_k31_pro",
            slot="llm",
            label="Agent Plan · Kimi-K3.1-Pro（旗舰多模态）",
            provider_type="openai_compatible",
            provider_label="Volcengine Agent Plan",
            model="kimi-k3.1-pro",
            vlm_model="kimi-k3.1-pro",
            base_url=plan_base,
            env_key_name="ark_agent_plan_api_key",
            is_preset=True,
            description="最新 Kimi-K3.1-Pro，强文风与创意表现，原生支持识图",
        ),
        ModelProfile(
            id="preset_plan_doubao_evolving",
            slot="llm",
            label="Agent Plan · Doubao-Seed-Evolving（持续进化多模态）",
            provider_type="openai_compatible",
            provider_label="Volcengine Agent Plan",
            model="doubao-seed-evolving",
            vlm_model="doubao-seed-evolving",
            base_url=plan_base,
            env_key_name="ark_agent_plan_api_key",
            is_preset=True,
            description="高频自动升级的 Agent 主力多模态模型",
        ),
        ModelProfile(
            id="preset_sf_glm_53",
            slot="llm",
            label="硅基流动 · GLM-5.3 + Qwen3-VL-32B（识图）",
            provider_type="openai_compatible",
            provider_label="SiliconFlow",
            model="zai-org/GLM-5.3",
            vlm_model="Qwen/Qwen3-VL-32B-Instruct",
            base_url=sf_base,
            env_key_name="siliconflow_api_key",
            is_preset=True,
            description="硅基流动 GLM-5.3 旗舰文案 + Qwen3-VL-32B 视觉识图",
        ),
        ModelProfile(
            id="preset_sf_qwen3_vl_32b",
            slot="llm",
            label="硅基流动 · Qwen3-VL-32B-Instruct（视觉多模态备选）",
            provider_type="openai_compatible",
            provider_label="SiliconFlow",
            model="Qwen/Qwen3-VL-32B-Instruct",
            vlm_model="Qwen/Qwen3-VL-32B-Instruct",
            base_url=sf_base,
            env_key_name="siliconflow_api_key",
            is_preset=True,
            description="无长思考延迟、响应极快的视觉多模态备选模型",
        ),
        ModelProfile(
            id="preset_mock_llm",
            slot="llm",
            label="内置模板（Mock · 无需 Key）",
            provider_type="mock",
            provider_label="mock",
            model="mock-templates",
            is_preset=True,
            is_mock=True,
            description="离线确定性模板，仅用于无密钥联调",
        ),

        # ---- Slot 2: Keyframe Image (Volcengine Agent Plan presets)
        ModelProfile(
            id="preset_plan_seedream_55",
            slot="image",
            label="Agent Plan · Doubao Seedream 5.5（推荐）",
            provider_type="ark_image",
            provider_label="Volcengine Agent Plan",
            model="doubao-seedream-5.5",
            base_url=plan_base,
            env_key_name="ark_agent_plan_api_key",
            extra={"size": "1440x2560"},
            is_preset=True,
            description="最新旗舰生图，参考图商品保真与自然光质感最强",
        ),
        ModelProfile(
            id="preset_plan_seedream_50_pro",
            slot="image",
            label="Agent Plan · Doubao Seedream 5.0 Pro",
            provider_type="ark_image",
            provider_label="Volcengine Agent Plan",
            model="doubao-seedream-5-0-pro",
            base_url=plan_base,
            env_key_name="ark_agent_plan_api_key",
            extra={"size": "1440x2560"},
            is_preset=True,
            description="5.0 高画质专业版，构图与光影稳定",
        ),
        ModelProfile(
            id="preset_plan_seedream_50_flash",
            slot="image",
            label="Agent Plan · Doubao Seedream 5.0 Flash（高速）",
            provider_type="ark_image",
            provider_label="Volcengine Agent Plan",
            model="doubao-seedream-5.0-flash",
            base_url=plan_base,
            env_key_name="ark_agent_plan_api_key",
            extra={"size": "1440x2560"},
            is_preset=True,
            description="速度快、消耗 AFP 积分更低，适合快速抽首帧",
        ),
        ModelProfile(
            id="preset_mock_image",
            slot="image",
            label="Pillow 合成占位图（Mock）",
            provider_type="mock",
            provider_label="mock",
            model="mock-pillow",
            is_preset=True,
            is_mock=True,
            description="带 MOCK 水印的开发占位首帧",
        ),

        # ---- Slot 3: Video Generation (Volcengine Ark Pay-as-you-go Seedance 2.5/2.0 + Agent Plan presets)
        ModelProfile(
            id="preset_ark_seedance_25_flash",
            slot="video",
            label="火山方舟按量 · Seedance 2.5 Flash（推荐 · 最新高速）",
            provider_type="ark_video",
            provider_label="Volcengine Ark",
            model="doubao-seedance-2-5-flash-261115",
            base_url=ark_base,
            env_key_name="ark_api_key",
            extra={"resolution": "720p", "supports_last_frame": True, "int_duration": True},
            is_preset=True,
            description="2.5 最新高速高性价比版，画质接近旗舰、速度翻倍，支持首尾帧与 9:16 竖屏",
        ),
        ModelProfile(
            id="preset_ark_seedance_25_pro",
            slot="video",
            label="火山方舟按量 · Seedance 2.5 旗舰（720p 代表作）",
            provider_type="ark_video",
            provider_label="Volcengine Ark",
            model="doubao-seedance-2-5-260628",
            base_url=ark_base,
            env_key_name="ark_api_key",
            extra={"resolution": "720p", "supports_last_frame": True, "int_duration": True},
            is_preset=True,
            description="Seedance 2.5 旗舰满血版（最高 720p，导出时自动叠加 1080×1920 高清贴片），适合拍最终参赛成片",
        ),
        ModelProfile(
            id="preset_ark_seedance_20_fast",
            slot="video",
            label="火山方舟按量 · Seedance 2.0 Fast",
            provider_type="ark_video",
            provider_label="Volcengine Ark",
            model="doubao-seedance-2-0-fast-260128",
            base_url=ark_base,
            env_key_name="ark_api_key",
            extra={"resolution": "720p", "supports_last_frame": True, "int_duration": True},
            is_preset=True,
            description="Seedance 2.0 极速版（720p），稳定快速出片",
        ),
        ModelProfile(
            id="preset_ark_seedance_20",
            slot="video",
            label="火山方舟按量 · Seedance 2.0 标准版",
            provider_type="ark_video",
            provider_label="Volcengine Ark",
            model="doubao-seedance-2-0-260128",
            base_url=ark_base,
            env_key_name="ark_api_key",
            extra={"resolution": "720p", "supports_last_frame": True, "int_duration": True},
            is_preset=True,
            description="Seedance 2.0 标准版（720p）",
        ),
        ModelProfile(
            id="preset_ark_seedance_20_mini",
            slot="video",
            label="火山方舟按量 · Seedance 2.0 Mini（低成本联调）",
            provider_type="ark_video",
            provider_label="Volcengine Ark",
            model="doubao-seedance-2-0-mini-260615",
            base_url=ark_base,
            env_key_name="ark_api_key",
            extra={"resolution": "720p", "supports_last_frame": True, "int_duration": True},
            is_preset=True,
            description="轻量省费版本，适合反复调试镜头提示词",
        ),
        ModelProfile(
            id="preset_plan_seedance_25_flash",
            slot="video",
            label="Agent Plan · Seedance 2.5 Flash（需 Large/Max 套餐）",
            provider_type="ark_video",
            provider_label="Volcengine Agent Plan",
            model="doubao-seedance-2.5-flash",
            base_url=plan_base,
            env_key_name="ark_agent_plan_api_key",
            extra={"resolution": "720p", "supports_last_frame": True, "int_duration": True},
            is_preset=True,
            description="走 Agent Plan 套餐积分抵扣（需 Large/Max 档位）",
        ),
        ModelProfile(
            id="preset_mock_video",
            slot="video",
            label="FFmpeg 推镜动画（Mock）",
            provider_type="mock",
            provider_label="mock",
            model="mock-ffmpeg-kenburns",
            is_preset=True,
            is_mock=True,
            description="带 MOCK 水印的开发占位视频",
        ),

        # ---- Slot 4: TTS (Kaikou-inspired: SiliconFlow CosyVoice2 + audio polish + Edge + Volc)
        ModelProfile(
            id="preset_sf_cosyvoice2_claire",
            slot="tts",
            label="硅基流动 · CosyVoice2 温柔女声 claire（推荐 · Kaikou 润色）",
            provider_type="siliconflow_tts",
            provider_label="SiliconFlow CosyVoice2",
            model="FunAudioLLM/CosyVoice2-0.5B",
            voice="FunAudioLLM/CosyVoice2-0.5B:claire",
            base_url=sf_base,
            env_key_name="siliconflow_api_key",
            extra={"speed": 1.04, "kaikou_polish": True},
            is_preset=True,
            description="复用硅基流动 Key，开源 CosyVoice2 + 去静音/响度拉平/轻压缩人声润色",
        ),
        ModelProfile(
            id="preset_sf_cosyvoice2_diana",
            slot="tts",
            label="硅基流动 · CosyVoice2 欢快女声 diana（Kaikou 润色）",
            provider_type="siliconflow_tts",
            provider_label="SiliconFlow CosyVoice2",
            model="FunAudioLLM/CosyVoice2-0.5B",
            voice="FunAudioLLM/CosyVoice2-0.5B:diana",
            base_url=sf_base,
            env_key_name="siliconflow_api_key",
            extra={"speed": 1.06, "kaikou_polish": True},
            is_preset=True,
            description="适合校园新品打卡、轻快活泼氛围",
        ),
        ModelProfile(
            id="preset_sf_cosyvoice2_anna",
            slot="tts",
            label="硅基流动 · CosyVoice2 稳重女声 anna（Kaikou 润色）",
            provider_type="siliconflow_tts",
            provider_label="SiliconFlow CosyVoice2",
            model="FunAudioLLM/CosyVoice2-0.5B",
            voice="FunAudioLLM/CosyVoice2-0.5B:anna",
            base_url=sf_base,
            env_key_name="siliconflow_api_key",
            extra={"speed": 1.03, "kaikou_polish": True},
            is_preset=True,
            description="温和克制、有商业短片旁白质感",
        ),
        ModelProfile(
            id="preset_sf_cosyvoice2_alex",
            slot="tts",
            label="硅基流动 · CosyVoice2 稳重男声 alex（Kaikou 润色）",
            provider_type="siliconflow_tts",
            provider_label="SiliconFlow CosyVoice2",
            model="FunAudioLLM/CosyVoice2-0.5B",
            voice="FunAudioLLM/CosyVoice2-0.5B:alex",
            base_url=sf_base,
            env_key_name="siliconflow_api_key",
            extra={"speed": 1.03, "kaikou_polish": True},
            is_preset=True,
            description="低沉温和男声，适合手冲/特调咖啡",
        ),
        ModelProfile(
            id="preset_edge_xiaoxiao",
            slot="tts",
            label="Edge TTS · 晓晓女声（免费兜底 · Kaikou 润色）",
            provider_type="edge_tts",
            provider_label="Edge TTS",
            model="edge-tts",
            voice=settings.edge_tts_voice,
            extra={"kaikou_polish": True},
            is_preset=True,
            description="免 API Key，适合开发阶段免费测试",
        ),
        ModelProfile(
            id="preset_volc_tts",
            slot="tts",
            label="豆包语音 · Volc TTS（需配置 AppID/Token）",
            provider_type="volc_tts",
            provider_label="Volcengine TTS",
            model="volcano_tts",
            voice=settings.volc_tts_voice,
            env_key_name="volc_tts_token",
            extra={"appid": settings.volc_tts_appid, "cluster": settings.volc_tts_cluster, "kaikou_polish": True},
            is_preset=True,
            description="火山引擎豆包大模型语音合成",
        ),
        ModelProfile(
            id="preset_mock_tts",
            slot="tts",
            label="静音占位（Mock）",
            provider_type="mock",
            provider_label="mock",
            model="mock-silence",
            is_preset=True,
            is_mock=True,
            description="不生成真实人声，仅用于静音联调",
        ),
    ]


def _default_active() -> dict[str, str]:
    sf_ok = bool(settings.siliconflow_api_key)
    plan_ok = bool(settings.ark_agent_plan_api_key)
    ark_ok = bool(settings.ark_api_key)
    return {
        "llm": "preset_sf_deepseek_v41_flash" if sf_ok else ("preset_plan_doubao_seed_21_pro" if plan_ok else "preset_mock_llm"),
        "image": "preset_plan_seedream_55" if plan_ok else "preset_mock_image",
        "video": "preset_ark_seedance_25_flash" if ark_ok else ("preset_plan_seedance_25_flash" if plan_ok else "preset_mock_video"),
        "tts": "preset_sf_cosyvoice2_claire" if sf_ok else "preset_edge_xiaoxiao",
    }


def _load_raw() -> dict:
    if SETTINGS_PATH.exists():
        try:
            return json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"active": _default_active(), "custom": [], "preset_overrides": {}}


def _save_raw(data: dict) -> None:
    SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = SETTINGS_PATH.with_suffix(".tmp.json")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(SETTINGS_PATH)


def _mask_key(key: str) -> str:
    if not key:
        return ""
    if len(key) <= 10:
        return "•" * len(key)
    return f"{key[:5]}••••{key[-4:]}"


def all_profiles() -> list[ModelProfile]:
    raw = _load_raw()
    overrides = raw.get("preset_overrides") or {}
    out: list[ModelProfile] = []
    for p in builtin_presets():
        ov = overrides.get(p.id)
        if isinstance(ov, dict):
            if ov.get("api_key"):
                p.api_key = ov["api_key"]
            if ov.get("base_url"):
                p.base_url = ov["base_url"]
            if ov.get("model"):
                p.model = ov["model"]
            if ov.get("voice") is not None:
                p.voice = ov["voice"]
            if ov.get("extra"):
                p.extra = {**p.extra, **ov["extra"]}
        out.append(p)
    for item in raw.get("custom") or []:
        try:
            out.append(ModelProfile(
                id=item["id"],
                slot=item["slot"],
                label=item.get("label") or item.get("model") or "自定义模型",
                provider_type=item.get("provider_type") or _default_provider_type(item["slot"]),
                provider_label=item.get("provider_label") or "Custom",
                model=item.get("model") or "",
                vlm_model=item.get("vlm_model") or "",
                base_url=item.get("base_url") or "",
                api_key=item.get("api_key") or "",
                env_key_name=item.get("env_key_name") or "",
                voice=item.get("voice") or "",
                voice_reference_audio=item.get("voice_reference_audio") or "",
                extra=item.get("extra") or {},
                is_preset=False,
                is_mock=(item.get("provider_type") == "mock"),
                description=item.get("description") or "用户自定义导入",
            ))
        except Exception:
            continue
    return out


def _default_provider_type(slot: str) -> str:
    return {
        "llm": "openai_compatible",
        "image": "ark_image",
        "video": "ark_video",
        "tts": "openai_tts",
    }.get(slot, "openai_compatible")


def resolve_api_key(profile: ModelProfile) -> str:
    if profile.api_key:
        return profile.api_key
    return _env_key(profile.env_key_name)


def get_profile(profile_id: str) -> ModelProfile | None:
    for p in all_profiles():
        if p.id == profile_id:
            return p
    return None


def get_active_profile(slot: Slot) -> ModelProfile:
    raw = _load_raw()
    active_map = {**_default_active(), **(raw.get("active") or {})}
    pid = active_map.get(slot)
    profiles = [p for p in all_profiles() if p.slot == slot]
    for p in profiles:
        if p.id == pid:
            return p
    return profiles[0]


def set_active(slot: Slot, profile_id: str) -> ModelProfile:
    p = get_profile(profile_id)
    if not p or p.slot != slot:
        raise ValueError(f"模型配置不存在或不属于 {slot} 槽位")
    raw = _load_raw()
    active = {**_default_active(), **(raw.get("active") or {})}
    active[slot] = profile_id
    raw["active"] = active
    _save_raw(raw)
    return p


def upsert_custom(data: dict) -> ModelProfile:
    slot = data.get("slot")
    if slot not in SLOTS:
        raise ValueError(f"不支持的槽位：{slot}")
    raw = _load_raw()
    custom: list[dict] = list(raw.get("custom") or [])
    pid = data.get("id") or f"custom_{slot}_{uuid.uuid4().hex[:8]}"
    existing = next((c for c in custom if c.get("id") == pid), None)
    # Keep existing key if user left api_key blank during edit
    api_key = (data.get("api_key") or "").strip()
    if not api_key and existing:
        api_key = existing.get("api_key") or ""
    entry = {
        "id": pid,
        "slot": slot,
        "label": (data.get("label") or data.get("model") or "自定义模型").strip(),
        "provider_type": data.get("provider_type") or _default_provider_type(slot),
        "provider_label": (data.get("provider_label") or "自定义导入").strip(),
        "model": (data.get("model") or "").strip(),
        "vlm_model": (data.get("vlm_model") or "").strip(),
        "base_url": (data.get("base_url") or "").strip().rstrip("/"),
        "api_key": api_key,
        "env_key_name": (data.get("env_key_name") or "").strip(),
        "voice": (data.get("voice") or "").strip(),
        "voice_reference_audio": (data.get("voice_reference_audio") or "").strip(),
        "extra": data.get("extra") if isinstance(data.get("extra"), dict) else {},
        "description": (data.get("description") or "用户自定义导入").strip(),
    }
    if existing:
        custom = [entry if c.get("id") == pid else c for c in custom]
    else:
        custom.append(entry)
    raw["custom"] = custom
    if data.get("activate"):
        active = {**_default_active(), **(raw.get("active") or {})}
        active[slot] = pid
        raw["active"] = active
    _save_raw(raw)
    return get_profile(pid)  # type: ignore[return-value]


def import_custom_batch(items: list[dict]) -> list[ModelProfile]:
    imported = []
    for item in items:
        if isinstance(item, dict) and item.get("slot") in SLOTS and item.get("model"):
            imported.append(upsert_custom(item))
    return imported


def delete_custom(profile_id: str) -> bool:
    raw = _load_raw()
    custom: list[dict] = list(raw.get("custom") or [])
    new_custom = [c for c in custom if c.get("id") != profile_id]
    if len(new_custom) == len(custom):
        return False
    raw["custom"] = new_custom
    # Reset active to default if deleted item was active
    active = {**_default_active(), **(raw.get("active") or {})}
    defaults = _default_active()
    for slot in SLOTS:
        if active.get(slot) == profile_id:
            active[slot] = defaults[slot]
    raw["active"] = active
    _save_raw(raw)
    return True


def serialize_profile(p: ModelProfile) -> dict:
    resolved_key = resolve_api_key(p)
    d = asdict(p)
    d.pop("api_key", None)
    d["has_api_key"] = bool(resolved_key)
    d["api_key_masked"] = _mask_key(resolved_key)
    d["key_source"] = "custom" if p.api_key else ("env" if resolved_key else "missing")
    return d


def registry_state() -> dict:
    raw = _load_raw()
    active_map = {**_default_active(), **(raw.get("active") or {})}
    profiles = all_profiles()
    grouped: dict[str, list[dict]] = {s: [] for s in SLOTS}
    for p in profiles:
        grouped[p.slot].append(serialize_profile(p))
    # Ensure active points to an existing profile per slot
    resolved_active = {}
    for s in SLOTS:
        resolved_active[s] = get_active_profile(s).id
    return {
        "active": resolved_active,
        "slots": grouped,
    }
