from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent
STORAGE_DIR = BASE_DIR / "storage"
ASSETS_DIR = BASE_DIR / "assets"
FONT_PATH = ASSETS_DIR / "fonts" / "NotoSansSC-VF.ttf"
SEED_DIR = Path(__file__).resolve().parent / "seed"

STORAGE_SUBDIRS = ["uploads", "keyframes", "videos", "audio", "overlays", "previews", "exports", "cache", "covers"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BASE_DIR / ".env", env_file_encoding="utf-8", extra="ignore")

    # Provider switches: mock | ark (tts: mock | edge | volc)
    llm_provider: str = "mock"
    image_provider: str = "mock"
    video_provider: str = "mock"
    tts_provider: str = "edge"

    # Volcengine Ark (OpenAI-compatible base)
    ark_api_key: str = ""
    ark_base_url: str = "https://ark.cn-beijing.volces.com/api/v3"
    ark_llm_model: str = ""      # e.g. doubao-seed-1-6-250615 or an endpoint id (ep-xxx)
    ark_vlm_model: str = ""      # vision-capable model; falls back to ark_llm_model
    ark_image_model: str = ""    # e.g. doubao-seedream-4-0-250828
    ark_video_model: str = ""    # e.g. doubao-seedance-1-0-pro-250528
    ark_video_resolution: str = "1080p"
    ark_video_supports_last_frame: bool = False
    ark_video_int_duration: bool = False  # True if model accepts 3/4/5s directly

    # Volcengine (Doubao) TTS
    volc_tts_appid: str = ""
    volc_tts_token: str = ""
    volc_tts_cluster: str = "volcano_tts"
    volc_tts_voice: str = "zh_female_wanwanxiaohe_moon_bigtts"
    edge_tts_voice: str = "zh-CN-XiaoxiaoNeural"

    video_concurrency: int = 2
    image_concurrency: int = 3
    video_poll_interval_sec: float = 5.0
    video_timeout_sec: int = 900
    mock_video_delay_sec: float = 4.0

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"


settings = Settings()


def ensure_dirs() -> None:
    for sub in STORAGE_SUBDIRS:
        (STORAGE_DIR / sub).mkdir(parents=True, exist_ok=True)
