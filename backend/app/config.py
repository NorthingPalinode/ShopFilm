import os
from pathlib import Path

from pydantic import AnyHttpUrl
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent
STORAGE_DIR = Path(os.environ.get("SHOPFILM_STORAGE") or (BASE_DIR / "storage"))  # override for isolated test runs
ASSETS_DIR = BASE_DIR / "assets"
FONT_PATH = ASSETS_DIR / "fonts" / "NotoSansSC-VF.ttf"
SEED_DIR = Path(__file__).resolve().parent / "seed"

MIN_TOTAL, MAX_TOTAL = 15, 30
MIN_SHOT_SECONDS, MAX_SHOT_SECONDS = 3, 5

STORAGE_SUBDIRS = [
    "uploads", "keyframes", "videos", "audio", "overlays", "previews", "exports", "cache", "covers", "shop",
    "archive/llm", "archive/images", "archive/videos", "archive/video_tasks", "archive/audio", "archive/exports",
]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BASE_DIR / ".env", env_file_encoding="utf-8", extra="ignore")

    # Provider switches (fallback defaults when model_settings.json is absent)
    llm_provider: str = "siliconflow"
    image_provider: str = "ark_plan"
    video_provider: str = "ark_plan"
    tts_provider: str = "siliconflow"

    # SiliconFlow (OpenAI-compatible LLM / VLM / CosyVoice2 TTS)
    siliconflow_api_key: str = ""
    siliconflow_base_url: str = "https://api.siliconflow.cn/v1"

    # Volcengine Ark Agent Plan (Personal Edition exclusive API Key)
    ark_agent_plan_api_key: str = ""
    ark_agent_plan_base_url: str = "https://ark.cn-beijing.volces.com/api/plan/v3"

    # Volcengine Ark Pay-as-you-go (standard /api/v3)
    ark_api_key: str = ""
    ark_base_url: str = "https://ark.cn-beijing.volces.com/api/v3"
    ark_llm_model: str = ""      # e.g. doubao-seed-2.1-pro or an endpoint id (ep-xxx)
    ark_vlm_model: str = ""      # vision-capable model; falls back to ark_llm_model
    ark_image_model: str = "doubao-seedream-5.5"
    ark_video_model: str = "doubao-seedance-2.5-flash"
    ark_video_resolution: str = "720p"
    ark_video_supports_last_frame: bool = True
    ark_video_int_duration: bool = True  # True if model accepts 3/4/5s directly

    # MiniMax (H3 video). Mainland keys: https://api.minimax.cn ; international keys: https://api.minimax.io
    minimax_api_key: str = ""
    minimax_base_url: str = "https://api.minimax.cn"

    # Volcengine (Doubao) TTS & Edge TTS
    volc_tts_appid: str = ""
    volc_tts_token: str = ""
    volc_tts_cluster: str = "volcano_tts"
    volc_tts_voice: str = "zh_female_wanwanxiaohe_moon_bigtts"
    edge_tts_voice: str = "zh-CN-XiaoxiaoNeural"
    kaikou_audio_polish: bool = True

    video_concurrency: int = 2
    image_concurrency: int = 3
    keyframe_candidates: int = 2  # best-of-N keyframes judged by the vision critic
    video_poll_interval_sec: float = 5.0
    video_timeout_sec: int = 900
    mock_video_delay_sec: float = 4.0

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    public_base_url: AnyHttpUrl | None = None
    public_guest: bool = False


settings = Settings()


def ensure_dirs() -> None:
    for sub in STORAGE_SUBDIRS:
        (STORAGE_DIR / sub).mkdir(parents=True, exist_ok=True)
