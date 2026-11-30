"""Video composition sizes shared by generators, render jobs, and publishing."""
import re
from typing import Literal

AspectRatio = Literal["9:16", "16:9"]
PORTRAIT: AspectRatio = "9:16"
LANDSCAPE: AspectRatio = "16:9"


def frame_size(ratio: AspectRatio, width: int = 1080, height: int = 1920) -> tuple[int, int]:
    return (height, width) if ratio == LANDSCAPE else (width, height)


def framing_label(ratio: AspectRatio) -> str:
    return f"{'横屏' if ratio == LANDSCAPE else '竖屏'} {ratio}"


def compose_for_ratio(prompt: str, ratio: AspectRatio) -> str:
    if ratio != LANDSCAPE:
        return prompt
    # Existing recipes and previously edited prompts can contain portrait instructions.
    prompt = re.sub(r"\bvertical\b(?=\s+(?:9\s*[:：]\s*16|framing\b|composition\b|video\b))",
                    "horizontal", prompt, flags=re.IGNORECASE)
    prompt = re.sub(r"9\s*[:：]\s*16", LANDSCAPE, prompt)
    return (prompt.replace("竖构图", "横构图").replace("竖屏", "横屏").replace("竖版构图", "横版构图")
            + "\n横屏 16:9 构图，善用左右空间，保证商品主体的完整轮廓，关键信息留在安全范围内。")
