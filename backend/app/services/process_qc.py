"""Verify recipe-specific liquid physics before a candidate becomes an active shot."""
from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path

from pydantic import BaseModel, StrictBool

from . import video_qc
from .providers import get_llm_profile
from .providers.llm import llm_json
from .shot_recipes import LiquidPath


class ProcessCheckError(RuntimeError):
    """An asset could not be verified before use."""


class ProcessMismatch(ProcessCheckError):
    """The generated asset contradicts the recipe."""


class FrameCheck(BaseModel):
    index: int
    source_matches: StrictBool
    flow_matches: StrictBool
    destination_matches: StrictBool
    issue: str

    @property
    def passed(self) -> bool:
        return self.source_matches and self.flow_matches and self.destination_matches


class ProcessReview(BaseModel):
    frames: list[FrameCheck]


async def review(frames: list[Path], rule: LiquidPath, *, consecutive: bool = False) -> list[FrameCheck]:
    if not frames or get_llm_profile().is_mock:
        raise ProcessCheckError("液流质检暂不可用，请检查视觉模型配置后重试。")
    try:
        phase = ("这些是同一镜头从早到晚的采样帧，逐帧核对，出液装置和容器全程保持一致。"
                 if consecutive else "这些是独立的首帧候选，分别检查每张图。")
        result = await llm_json(
            ProcessReview,
            "你是商品视频连续性验收员。根据可见证据核对液体运动，不要把提示中的构图当成观察结果。",
            f"{phase}总计 {len(frames)} 张图，按输入顺序从 1 编号。\n配方：{rule.instruction}\n"
            "逐图核对来源设备和出口个数，沿液流追踪到接收位置。看不清或不确定时对应字段填 false。"
            "反光、已存在的纹路和落点后产生的飞溅不当成独立出液。"
            "配方允许时，收势沿同一路径滴落属于正常；处于同一条竖线上先后下落的液滴只算一个来源和一条路径。"
            "只输出 JSON，frames 每图一条。"
            '{"frames":[{"index":1,"source_matches":true,"flow_matches":true,"destination_matches":true,"issue":""}]}。'
            "若有不符合项，issue 写明具体观察到的异常。",
            images=frames,
            purpose="process_liquid_check",
        )
        checked = sorted(result.frames, key=lambda item: item.index)
        if [frame.index for frame in checked] != list(range(1, len(frames) + 1)):
            raise ValueError("Vision review did not cover every input frame")
        return checked
    except Exception as error:
        raise ProcessCheckError("液流质检未返回完整结果，请重试原任务。") from error


async def filter_keyframes(candidates: list[Path], rule: LiquidPath) -> list[Path]:
    return [path for path, result in zip(candidates, await review(candidates, rule)) if result.passed]


async def verify_video(path: Path, rule: LiquidPath, retained_seconds: float) -> None:
    with tempfile.TemporaryDirectory(prefix="shopfilm-process-") as temp:
        frames = await asyncio.to_thread(video_qc._frames, path, Path(temp), opening_seconds=retained_seconds)
        results = await review(frames, rule, consecutive=True)
        if failed := next((item for item in results if not item.passed), None):
            detail = failed.issue.strip().rstrip("。！!.")[:160] or "出液口、液流或落点与配方不一致"
            raise ProcessMismatch(f"视频工艺质检未通过，第 {failed.index} 个采样画面：{detail}。请重拍该镜头。")
