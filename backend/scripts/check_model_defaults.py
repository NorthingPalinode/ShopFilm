"""Check registry defaults and corrupt-file recovery with fake keys and isolated storage."""
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main(directory):
    from app.services import model_registry as registry

    path = Path(directory, "model_settings.json")
    saved = path.read_text(encoding="utf-8")
    path.unlink()
    with patch.multiple(registry.settings, minimax_api_key="fake", ark_api_key="fake", ark_agent_plan_api_key="fake"):
        assert registry.get_active_profile("video").id == "preset_minimax_h3_lite"
        registry.settings.minimax_api_key = ""
        assert registry.get_active_profile("video").id == "preset_plan_seedance_25_flash"
        registry.settings.ark_agent_plan_api_key = ""
        assert registry.get_active_profile("video").id == "preset_mock_video"
        print("默认视频：有 MiniMax 选 H3-Lite，仅 Agent Plan 可用时选 Agent Plan，仅有 Ark 按量 Key 时选 Mock")

        data = json.loads(saved)
        data["active"]["video"] = "missing-profile"
        path.write_text(json.dumps(data), encoding="utf-8")
        assert registry.get_active_profile("video").id == "preset_mock_video"
        registry.set_active("video", "preset_ark_seedance_25_flash")
        assert registry.get_active_profile("video").id == "preset_ark_seedance_25_flash"

        registry.settings.minimax_api_key = "fake"
        registry.settings.ark_agent_plan_api_key = "fake"
        corrupt = b'{"active":{"video":'
        path.write_bytes(corrupt)
        assert registry.get_active_profile("video").id == "preset_mock_video"
        assert registry.get_active_profile("video").id == "preset_mock_video"
        assert json.loads(path.read_text(encoding="utf-8"))["active"]["video"] == "preset_mock_video"
        backups = list(path.parent.glob("model_settings.corrupt-*.json"))
        assert len(backups) == 1 and backups[0].read_bytes() == corrupt
        print("配置恢复：失效的视频配置回退 Mock，损坏原件仅备份一次，新配置持续使用 Mock")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="shopfilm-model-check-") as directory:
        os.environ["SHOPFILM_STORAGE"] = directory
        active = {slot: f"preset_mock_{slot}" for slot in ("llm", "image", "video", "tts")}
        Path(directory, "model_settings.json").write_text(
            json.dumps({"active": active, "custom": [], "preset_overrides": {}}), encoding="utf-8",
        )
        main(directory)
