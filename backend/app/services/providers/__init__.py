"""AI provider adapters. Select implementations with env vars (see config.Settings)."""
from ...config import settings
from .image import ArkSeedreamImage, MockImage, ImageProvider
from .tts import EdgeTTS, MockTTS, TTSProvider, VolcTTS
from .video import ArkSeedanceVideo, MockVideo, VideoProvider


def get_image_provider() -> ImageProvider:
    return ArkSeedreamImage() if settings.image_provider == "ark" else MockImage()


def get_video_provider() -> VideoProvider:
    return ArkSeedanceVideo() if settings.video_provider == "ark" else MockVideo()


def get_tts_provider() -> TTSProvider:
    if settings.tts_provider == "volc":
        return VolcTTS()
    if settings.tts_provider == "edge":
        return EdgeTTS()
    return MockTTS()


def providers_info() -> dict:
    return {
        "llm": {"provider": settings.llm_provider, "model": settings.ark_llm_model if settings.llm_provider == "ark" else "mock-templates", "is_mock": settings.llm_provider != "ark"},
        "vlm": {"provider": settings.llm_provider, "model": (settings.ark_vlm_model or settings.ark_llm_model) if settings.llm_provider == "ark" else "mock-templates", "is_mock": settings.llm_provider != "ark"},
        "image": {"provider": settings.image_provider, "model": settings.ark_image_model if settings.image_provider == "ark" else "mock-pillow", "is_mock": settings.image_provider != "ark"},
        "video": {"provider": settings.video_provider, "model": settings.ark_video_model if settings.video_provider == "ark" else "mock-ffmpeg-kenburns", "is_mock": settings.video_provider != "ark"},
        "tts": {"provider": settings.tts_provider, "model": {"volc": settings.volc_tts_voice, "edge": settings.edge_tts_voice}.get(settings.tts_provider, "mock-silence"), "is_mock": settings.tts_provider == "mock"},
    }
