"""Model catalog & runtime selection registry.

Supports built-in preset profiles (backed by env keys) and user-imported custom profiles
persisted in `storage/model_settings.json` (gitignored).
"""
from __future__ import annotations

import json
import logging
import re
import shutil
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from threading import RLock
from typing import Literal

from ..config import STORAGE_DIR, settings
from .templates import duration_for

Slot = Literal["llm", "image", "video", "tts"]
SLOTS: tuple[Slot, ...] = ("llm", "image", "video", "tts")
SETTINGS_PATH = STORAGE_DIR / "model_settings.json"
_settings_lock = RLock()
log = logging.getLogger("shopfilm.model_registry")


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
        # ---- Slot 1: LLM / VLM (Single-model native multimodal presets)
        ModelProfile(
            id="preset_sf_deepseek_v41_flash",
            slot="llm",
            label="硅基流动 · DeepSeek-V4.1-Flash（推荐 · 多模态）",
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
            id="preset_plan_deepseek_v41_flash",
            slot="llm",
            label="Agent Plan · DeepSeek-V4.1-Flash（多模态）",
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
            label="Agent Plan · Doubao-Seed-2.1-Pro（豆包旗舰）",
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
            label="Agent Plan · Doubao-Seed-Evolving（持续进化）",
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
            id="preset_sf_qwen3_vl_32b",
            slot="llm",
            label="硅基流动 · Qwen3-VL-32B-Instruct（高速多模态）",
            provider_type="openai_compatible",
            provider_label="SiliconFlow",
            model="Qwen/Qwen3-VL-32B-Instruct",
            vlm_model="Qwen/Qwen3-VL-32B-Instruct",
            base_url=sf_base,
            env_key_name="siliconflow_api_key",
            is_preset=True,
            description="无长思考延迟、响应极快的单一视觉多模态模型",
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
            description="速度快，适合快速抽首帧",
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
            label="火山方舟 · Seedance 2.5 Flash（推荐 · 最新高速）",
            provider_type="ark_video",
            provider_label="Volcengine Ark",
            model="doubao-seedance-2-5-flash-261115",
            base_url=ark_base,
            env_key_name="ark_api_key",
            extra={"resolution": "720p", "supports_last_frame": True, "int_duration": True},
            is_preset=True,
            description="2.5 高速版，支持首尾帧，视频画幅跟随首帧",
        ),
        ModelProfile(
            id="preset_ark_seedance_25_pro",
            slot="video",
            label="火山方舟 · Seedance 2.5 旗舰（720p 代表作）",
            provider_type="ark_video",
            provider_label="Volcengine Ark",
            model="doubao-seedance-2-5-260628",
            base_url=ark_base,
            env_key_name="ark_api_key",
            extra={"resolution": "720p", "supports_last_frame": True, "int_duration": True},
            is_preset=True,
            description="Seedance 2.5 旗舰满血版（最高 720p，导出时自动叠加等画幅高清贴片），适合拍最终参赛成片",
        ),
        ModelProfile(
            id="preset_ark_seedance_20_fast",
            slot="video",
            label="火山方舟 · Seedance 2.0 Fast",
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
            label="火山方舟 · Seedance 2.0 标准版",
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
            label="火山方舟 · Seedance 2.0 Mini",
            provider_type="ark_video",
            provider_label="Volcengine Ark",
            model="doubao-seedance-2-0-mini-260615",
            base_url=ark_base,
            env_key_name="ark_api_key",
            extra={"resolution": "720p", "supports_last_frame": True, "int_duration": True},
            is_preset=True,
            description="轻量版本，适合反复调试镜头提示词",
        ),
        ModelProfile(
            id="preset_plan_seedance_25_flash",
            slot="video",
            label="Agent Plan · Seedance 2.5 Flash",
            provider_type="ark_video",
            provider_label="Volcengine Agent Plan",
            model="doubao-seedance-2.5-flash",
            base_url=plan_base,
            env_key_name="ark_agent_plan_api_key",
            extra={"resolution": "720p", "supports_last_frame": True, "int_duration": True},
            is_preset=True,
            description="动作自然，适合光影与产品展示",
        ),
        ModelProfile(
            id="preset_minimax_h3_lite",
            slot="video",
            label="MiniMax H3-Lite",
            provider_type="minimax_video",
            provider_label="MiniMax",
            model="MiniMax-H3-Lite",
            base_url=settings.minimax_base_url,
            env_key_name="minimax_api_key",
            extra={"resolution": "480p", "supports_last_frame": True, "int_duration": True},
            is_preset=True,
            description="适合反复试拍，成片可切换 768P",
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

        # ---- Slot 4: TTS (Agent Plan · Doubao seed-tts-2.0 preferred; Edge as free fallback)
        ModelProfile(
            id="preset_plan_tts",
            slot="tts",
            label="Agent Plan · 豆包语音合成 2.0（推荐）",
            provider_type="plan_tts",
            provider_label="Volcengine Agent Plan",
            model="doubao-seed-tts-2.0",
            voice="zh_female_vv_uranus_bigtts",
            env_key_name="ark_agent_plan_api_key",
            extra={"style": "", "speech_rate": 0},
            is_preset=True,
            description="整段合成 + 字级时间戳切镜，支持自然语言语气指令",
        ),
        ModelProfile(
            id="preset_edge_xiaoxiao",
            slot="tts",
            label="Edge TTS · 晓晓",
            provider_type="edge_tts",
            provider_label="Edge TTS",
            model="edge-tts",
            voice=settings.edge_tts_voice,
            extra={"speech_rate": 0},
            is_preset=True,
            description="清晰平稳的普通话女声，同样整段合成 + 时间戳切镜",
        ),
        ModelProfile(
            id="preset_volc_tts",
            slot="tts",
            label="豆包语音 V1 · AppID/Token（旧接口）",
            provider_type="volc_tts",
            provider_label="Volcengine TTS",
            model="volcano_tts",
            voice=settings.volc_tts_voice,
            env_key_name="volc_tts_token",
            extra={"appid": settings.volc_tts_appid, "cluster": settings.volc_tts_cluster},
            is_preset=True,
            description="火山引擎豆包语音旧版接口（需单独开通）",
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
    minimax_ok = bool(settings.minimax_api_key)
    return {
        "llm": "preset_plan_deepseek_v41_flash" if plan_ok else ("preset_sf_deepseek_v41_flash" if sf_ok else "preset_mock_llm"),
        "image": "preset_plan_seedream_55" if plan_ok else "preset_mock_image",
        "video": "preset_minimax_h3_lite" if minimax_ok else ("preset_plan_seedance_25_flash" if plan_ok else "preset_mock_video"),
        "tts": "preset_plan_tts" if plan_ok else "preset_edge_xiaoxiao",
    }


def _load_raw() -> dict:
    defaults = {"active": _default_active(), "custom": [], "preset_overrides": {}}
    with _settings_lock:
        try:
            data = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or any(
                data.get(key) is not None and not isinstance(data[key], type(default))
                for key, default in defaults.items()
            ):
                raise ValueError("模型配置文件格式错误")
            return data
        except FileNotFoundError:
            return defaults
        except (ValueError, OSError) as exc:
            defaults["active"]["video"] = "preset_mock_video"
            if isinstance(exc, OSError):
                log.warning("Cannot read model settings at %s. Using Mock video.", SETTINGS_PATH, exc_info=True)
            else:
                backup = SETTINGS_PATH.with_suffix(f".corrupt-{uuid.uuid4().hex}.json")
                try:
                    shutil.copy2(SETTINGS_PATH, backup)
                    log.warning("Invalid model settings. Backed up to %s and falling back to Mock video.", backup)
                    _save_raw(defaults)
                except OSError:
                    log.exception("Could not back up or replace invalid model settings at %s. Using Mock video.", SETTINGS_PATH)
            return defaults


def _save_raw(data: dict) -> None:
    with _settings_lock:
        SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = SETTINGS_PATH.with_suffix(".tmp.json")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(SETTINGS_PATH)


def _mask_key(key: str) -> str:
    return "已配置" if key else ""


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
    if slot == "video":
        return next(p for p in profiles if p.id == "preset_mock_video")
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


def update_profile_options(slot: Slot, extra: dict, profile_id: str | None = None) -> ModelProfile:
    """Persist per-model runtime options (e.g. resolution, size, supports_last_frame) for preset or custom profiles."""
    if slot not in SLOTS:
        raise ValueError(f"不支持的模型槽位：{slot}")
    target = get_profile(profile_id) if profile_id else get_active_profile(slot)
    if not target or target.slot != slot:
        raise ValueError(f"模型配置不存在或不属于 {slot} 槽位")
    clean = {k: v for k, v in (extra or {}).items() if v is not None}
    raw = _load_raw()
    if target.is_preset:
        ov = (raw.setdefault("preset_overrides", {})).setdefault(target.id, {})
        ov["extra"] = {**(ov.get("extra") or {}), **clean}
    else:
        custom: list[dict] = list(raw.get("custom") or [])
        for item in custom:
            if item.get("id") == target.id:
                item["extra"] = {**(item.get("extra") or {}), **clean}
                break
        raw["custom"] = custom
    _save_raw(raw)
    return get_profile(target.id)  # type: ignore[return-value]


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
    d["api_key_masked"] = "" if settings.public_guest else _mask_key(resolved_key)
    d["key_source"] = "custom" if p.api_key else ("env" if resolved_key else "missing")
    if p.slot == "video":
        options = video_options(p)
        option = next((item for item in options if item["resolution"] == p.extra.get("resolution")), options[0])
        d["label"] = f'{model_display_name(p)} · {option["resolution"].upper()}'
        d["description"] = option["description"]
        d["display_name"] = model_display_name(p)
        d["video_options"] = video_options(p)
    elif p.slot == "image":
        size = p.extra.get("size", "1440x2560")
        resolution = {"1440x2560": "2K", "1080x1920": "1080P", "720x1280": "720P"}.get(size, size)
        name = p.model.replace("doubao-seedream-", "Seedream ").replace("5-0-pro", "5.0 Pro").replace("-flash", " Flash")
        d["label"] = "Pillow · 1080P · MOCK" if p.is_mock else f"{name} · {resolution}"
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


def model_display_name(p: ModelProfile) -> str:
    if p.is_mock:
        return "FFmpeg · MOCK"
    if p.provider_type == "minimax_video":
        return "MiniMax H3-Lite"
    name = re.sub(r"-\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])$", "", p.model)
    return re.sub(r"^(doubao-seedance-\d+)-(\d+)(?=-|$)", r"\1.\2", name)


def video_options(p: ModelProfile) -> list[dict]:
    if p.is_mock:
        delay = int(settings.mock_video_delay_sec)
        return [dict(resolution="540p", seconds=[delay + 1, delay + 4], description="本地演示用，产物带 MOCK 水印")]
    if p.provider_type == "minimax_video":
        return [
            dict(resolution="480p", seconds=[180, 300], description="适合反复试拍"),
            dict(resolution="768p", seconds=[300, 420], description="画面更清楚，适合正式发布"),
        ]
    seconds, description = (
        ([60, 120], "动作更自然，速度快") if "2.5-flash" in p.model else
        ([150, 210], "画面细节更丰富") if "2.5" in p.model else
        ([90, 150], "画面稳定，适合常用镜头")
    )
    return [dict(resolution=str(p.extra.get("resolution", "720p")).lower(), seconds=seconds, description=description)]


def video_profile(profile_id: str | None = None, resolution: str | None = None) -> ModelProfile:
    from dataclasses import replace

    profile = get_profile(profile_id) if profile_id else get_active_profile("video")
    if not profile or profile.slot != "video":
        raise ValueError("视频模型不存在")
    if resolution:
        resolution = resolution.lower()
        if resolution not in {opt["resolution"] for opt in video_options(profile)}:
            raise ValueError("视频模型不支持该分辨率")
        profile = replace(profile, extra={**profile.extra, "resolution": resolution})
    return profile


def estimate_production(shot_count: int, profile_id: str | None = None, resolution: str | None = None, *, end_card_seconds: int = 0) -> dict:
    import math

    profile = video_profile(profile_id, resolution)
    options = video_options(profile)
    opt = next((opt for opt in options if opt["resolution"] == profile.extra.get("resolution", "").lower()), options[0])
    waves = math.ceil(shot_count / max(1, settings.video_concurrency))
    fixed = 24 if profile.is_mock else 105
    return {
        "min_seconds": fixed + opt["seconds"][0] * waves,
        "max_seconds": fixed + opt["seconds"][1] * waves,
        "shot_min_seconds": opt["seconds"][0],
        "shot_max_seconds": opt["seconds"][1],
        "model": f'{model_display_name(profile)} · {opt["resolution"].upper()}',
        "duration": duration_for(shot_count, 30 - end_card_seconds) + end_card_seconds,
        "duration_options": {count: duration_for(count, 30 - end_card_seconds) + end_card_seconds for count in range(3, 9)},
    }


# ================================================================ voice catalog (TTS board)
VOICE_CATALOG: list[dict] = [
    {
        "key": "plan:vivi",
        "profile_id": "preset_plan_tts",
        "voice": "zh_female_vv_uranus_bigtts",
        "name": "亲切自然 · 薇薇",
        "gender": "female",
        "desc": "温暖亲切、自然带笑意的日常普通话女声，情绪表现力强，像咖啡店熟客随口安利。",
        "tags": ["种草推荐", "女性", "中文"],
    },
    {
        "key": "plan:xiaohe",
        "profile_id": "preset_plan_tts",
        "voice": "zh_female_xiaohe_uranus_bigtts",
        "name": "清爽干净 · 小何",
        "gender": "female",
        "desc": "清亮干净、吐字轻快的年轻女声，自然不腻，适合小红书日常探店与饮品种草。",
        "tags": ["日常种草", "女性", "中文"],
    },
    {
        "key": "plan:sisi",
        "profile_id": "preset_plan_tts",
        "voice": "zh_female_shuangkuaisisi_uranus_bigtts",
        "name": "爽朗明快 · 思思",
        "gender": "female",
        "desc": "爽朗利落、节奏感强的活力女声，语调上扬有感染力，适合限时促销与新品发布。",
        "tags": ["活力促销", "女性", "中文"],
    },
    {
        "key": "plan:taozi",
        "profile_id": "preset_plan_tts",
        "voice": "zh_female_tianmeitaozi_uranus_bigtts",
        "name": "甜美柔软 · 桃子",
        "gender": "female",
        "desc": "清亮柔软、略带甜感的温柔少女音，适合甜品烘焙、果茶特调与治愈下午茶。",
        "tags": ["甜美治愈", "女性", "中文"],
    },
    {
        "key": "edge:xiaoxiao",
        "profile_id": "preset_edge_xiaoxiao",
        "voice": "zh-CN-XiaoxiaoNeural",
        "name": "标准自然 · 晓晓",
        "gender": "female",
        "desc": "清晰平稳、耐听大方的标准普通话女声，适合通用口播讲解。",
        "tags": ["通用口播", "女性", "中文"],
    },
    {
        "key": "plan:yunzhou",
        "profile_id": "preset_plan_tts",
        "voice": "zh_male_m191_uranus_bigtts",
        "name": "沉稳温暖 · 云舟",
        "gender": "male",
        "desc": "低沉温和、富有磁性的质感男声，舒缓松弛，适合精品手冲咖啡与高级感氛围片。",
        "tags": ["质感低音", "男性", "中文"],
    },
    {
        "key": "plan:xuezhang",
        "profile_id": "preset_plan_tts",
        "voice": "zh_male_kailangxuezhang_uranus_bigtts",
        "name": "阳光青春 · 开朗学长",
        "gender": "male",
        "desc": "阳光清亮、自带笑意的青春男声，亲和有朝气，适合校园打卡与朋友分享场景。",
        "tags": ["校园阳光", "男性", "中文"],
    },
    {
        "key": "plan:liufei",
        "profile_id": "preset_plan_tts",
        "voice": "zh_male_liufei_uranus_bigtts",
        "name": "随性口语 · 刘飞",
        "gender": "male",
        "desc": "自然接地气、像街角老板和朋友随口聊天的生活化男声，毫无播音腔。",
        "tags": ["生活口语", "男性", "中文"],
    },
]
STYLE_PRESETS = [
    {"label": "熟客聊天", "text": "像街角小店的老板跟熟客随口聊天，语气轻松自然、带点笑意，不要播音腔"},
    {"label": "种草博主", "text": "像小红书种草博主分享好物，语气真诚有感染力，语速稍快，带一点小兴奋"},
    {"label": "温柔治愈", "text": "语气温柔放松，像在安静的午后轻声推荐，语速稍慢，不要夸张"},
    {"label": "元气活泼", "text": "语气元气满满、活泼俏皮，像和好朋友分享惊喜，充满笑意"},
]


def project_voice(key: str | None = None, style: str | None = None, speech_rate: int | None = None) -> ModelProfile:
    from dataclasses import replace

    profile = get_active_profile("tts")
    if key:
        voice = next((item for item in VOICE_CATALOG if item["key"] == key), None)
        if not voice:
            raise ValueError("音色不存在")
        selected = get_profile(voice["profile_id"])
        if not selected:
            raise ValueError("该音色未配置")
        profile = replace(selected, voice=voice["voice"])
    extra = dict(profile.extra)
    if style is not None:
        extra["style"] = style
    if speech_rate is not None:
        extra["speech_rate"] = speech_rate
    return replace(profile, extra=extra)


def voice_state() -> dict:
    tts = get_active_profile("tts")
    cur = next((v for v in VOICE_CATALOG if v["profile_id"] == tts.id and v["voice"] == tts.voice), None)
    extra = tts.extra or {}
    voices = []
    for v in VOICE_CATALOG:
        prof = get_profile(v["profile_id"])
        ok = bool(prof) and (prof.provider_type == "edge_tts" or bool(resolve_api_key(prof)))
        voices.append({**v, "available": ok, "supports_style": v["profile_id"] == "preset_plan_tts"})
    return {
        "voices": voices,
        "current": {
            "key": cur["key"] if cur else None,
            "profile_id": tts.id,
            "label": (cur["name"] if cur else tts.label),
            "style": extra.get("style") or "",
            "speech_rate": int(extra.get("speech_rate") or 0),
        },
        "style_presets": STYLE_PRESETS,
    }


def set_tts_voice(key: str | None, style: str | None = None, speech_rate: int | None = None) -> dict:
    """Activate a catalog voice (or just update style/rate of the active TTS preset)."""
    raw = _load_raw()
    if key:
        v = next((x for x in VOICE_CATALOG if x["key"] == key), None)
        if not v:
            raise ValueError("音色不存在")
        pid = v["profile_id"]
        active = {**_default_active(), **(raw.get("active") or {})}
        active["tts"] = pid
        raw["active"] = active
        ov = (raw.setdefault("preset_overrides", {})).setdefault(pid, {})
        ov["voice"] = v["voice"]
    pid = (raw.get("active") or {}).get("tts") or _default_active()["tts"]
    ov = (raw.setdefault("preset_overrides", {})).setdefault(pid, {})
    extra = dict(ov.get("extra") or {})
    if style is not None:
        extra["style"] = style.strip()[:200]
    if speech_rate is not None:
        extra["speech_rate"] = max(-50, min(100, int(speech_rate)))
    ov["extra"] = extra
    _save_raw(raw)
    return voice_state()
