"""AI quality check for generated video clips (runs after the clip is downloaded).

Keyframe QC can't see what the video model does afterwards: the product can deform or drift, text can
appear on packaging, hands can grow extra fingers, or the clip can come out practically static.
The vision LLM compares sampled frames against the approved keyframe and a cheap pixel-difference
check measures whether anything moved at all. The result is advisory: a re-take
costs money, so the merchant decides.
"""
from __future__ import annotations

import logging
import tempfile
from pathlib import Path

from PIL import Image, ImageChops, ImageStat
from pydantic import BaseModel, Field

from . import shot_recipes
from .media import probe, run_ffmpeg
from .providers import get_llm_profile
from .providers.llm import llm_json

log = logging.getLogger("shopfilm.video_qc")
PASS_PRODUCT, PASS_ARTIFACT, PASS_ACTION = 7, 6, 5
STATIC_DIFF = 1.6  # mean abs pixel difference (0-255) below which a clip is effectively a still


class VideoQCOut(BaseModel):
    product_consistency: int = Field(ge=0, le=10)
    artifacts: int = Field(ge=0, le=10)
    action_match: int = Field(ge=0, le=10)
    issues: list[str] = Field(default_factory=list)
    summary_zh: str
    fix_for_prompt: str = ""


def _frames(video: Path, out_dir: Path, *, opening_seconds: float | None = None) -> list[Path]:
    dur = probe(video).get("duration") or 4.0
    if opening_seconds:
        dur = min(dur, opening_seconds)
    positions = (0.04, 0.22, 0.42, 0.63, 0.92) if opening_seconds else (0.08, 0.5, 0.92)
    paths = []
    for i, pos in enumerate(positions):
        p = out_dir / f"f{i}.jpg"
        run_ffmpeg(["-ss", f"{dur * pos:.2f}", "-i", str(video), "-frames:v", "1", "-vf", "scale=-2:960", "-q:v", "3", str(p)],
                   timeout=60)
        if p.exists():
            paths.append(p)
    return paths


def _diff(a: Path, b: Path) -> float:
    with Image.open(a) as x, Image.open(b) as y:
        x = x.convert("L").resize((90, 160))
        y = y.convert("L").resize((90, 160))
        return ImageStat.Stat(ImageChops.difference(x, y)).mean[0]


def motion_score(frames: list[Path]) -> float:
    if len(frames) < 2:
        return 0.0
    return round(max(_diff(frames[i], frames[i + 1]) for i in range(len(frames) - 1)), 2)


async def check_video(video: Path, ref: Path | None, shot, anchors: str = "") -> dict | None:
    """Returns {"passed", "scores", "motion", "summary", "issues", "fix"} or None when QC isn't possible."""
    p = get_llm_profile()
    if p.is_mock or p.provider_type == "mock" or not video.exists():
        return None
    recipe = shot_recipes.get(getattr(shot, "recipe", ""))
    camera = (recipe.camera if recipe else shot.camera_movement) or ""
    action = (recipe.action if recipe else shot.primary_action) or shot.visual_description_zh
    non_product = getattr(shot, "ref_mode", "product") == "none"
    crop = not non_product and bool(recipe and recipe.crop)
    splash = crop and recipe.id in shot_recipes.DRINK_HOOKS
    crop_rule = ""
    if non_product:
        crop_rule = (
            "本镜头是工艺/原料/场景过程镜头（不要求展示最终成品杯）。只核对采样画面与图0首帧的主体是否前后连贯、动作是否自然发生；"
            "不要因为画面里没有完整成品容器而扣分。"
        )
    elif crop:
        crop_rule = "局部镜头只核对入画的部位；因裁切或沿杯身移动而出画的部分不扣分。"
    if splash:
        crop_rule += (
            "只检查杯沿内侧液面。开始时悬空的冰块或果片应在第一秒落进原饮品，掀起同色皇冠形液花，再回落平稳。"
            "掉落、局部飞溅和涟漪属于预期动作，不属于商品变化；换杯、换色或整杯入画属于缺陷。"
        )
    with tempfile.TemporaryDirectory() as d:
        frames = _frames(video, Path(d), opening_seconds=2 if splash else None)
        if not frames:
            return None
        motion = motion_score(frames)
        imgs = ([ref] if ref else []) + frames
        off = 1 if ref else 0
        sampled = "、".join(f"图{i}" for i in range(off, off + len(frames)))
        if non_product:
            ref_line = (
                "图0 是这段过程镜头的首帧，只用来核对视频里的器皿、原料、手部和布景是否前后连贯。"
                "视频分辨率较低，细节比图0略模糊属于正常。"
                if ref else "本镜头是过程/原料镜头，只检查采样画面之间是否前后连贯自然。"
            )
        else:
            ref_line = (
                "图0 是这段视频的首帧（外观已和商家实拍照片核对过），是商品外观的标准。"
                + (f"商品外观备注：{anchors}。" if anchors else "")
                + "视频分辨率较低，细节（水珠、纹理、碎屑）比图0略模糊属于正常，不算商品变化。"
                if ref else "本镜头没有首帧参考，只检查采样画面之间是否前后一致。"
            )
        try:
            out = await llm_json(
                VideoQCOut,
                "你是短视频成片质检员，只做客观检查，先找缺陷再打分，必须指出出现在第几帧、什么位置。只输出 JSON。",
                f"{ref_line}\n{sampled} 依次是同一段视频从早到晚的采样画面。\n"
                + ("采样范围为成片使用的开场两秒。\n" if splash else "") +
                f"本镜头要求的动作：{action}；运镜：{camera or '不限'}。\n"
                "注意：运镜本身带来的变化不是缺陷——推近/拉远导致商品在画面中变大变小、环绕导致角度变化、"
                "背景随镜头产生视差或位移，都属正常；构图与图0不同也正常（图0只用来核对商品外观）。"
                "只有商品本身的外观（形状比例、颜色层次、冰块、装饰）发生变化才算商品问题。\n"
                f"{crop_rule}\n"
                "逐项打 0-10 分：\n"
                "1 product_consistency：采样画面里的商品是否始终和图0是同一个、且前后一致——可见容器形状比例、颜色层次顺序、冰块有无、装饰；"
                "出现变形、融化、层次改变、多出或少了部件、变成另一款商品，≤5 分。\n"
                "2 artifacts：有无文字/乱码/Logo、畸形的手或手指、重影、闪烁、画面撕裂；出现文字或畸形手 ≤4 分。\n"
                "3 action_match：要求的动作和运镜是否真的发生（对比采样画面的变化）。\n"
                "issues 用中文短语列出具体问题；summary_zh 用一句大白话告诉老板这段能不能用；"
                "fix_for_prompt：如需重拍，给一句可直接用于重拍的中文修改意见，否则留空。\n"
                '输出 JSON：{"product_consistency":8,"artifacts":9,"action_match":7,"issues":[],"summary_zh":"","fix_for_prompt":""}',
                images=imgs,
                purpose="critic_video",
            )
        except Exception:  # noqa: BLE001 — QC must never block the pipeline
            log.warning("video QC failed", exc_info=True)
            return None
    issues = list(out.issues)
    expects_motion = bool(camera) and camera != "固定机位"
    static = motion < STATIC_DIFF
    if static and expects_motion:
        issues.append(f"画面几乎没动（要求「{camera}」）")
    passed = (out.product_consistency >= PASS_PRODUCT and out.artifacts >= PASS_ARTIFACT
              and out.action_match >= PASS_ACTION and not (static and expects_motion)
              and not (out.fix_for_prompt or "").strip())  # the model itself asked for a re-take
    total = round(0.5 * out.product_consistency + 0.3 * out.artifacts + 0.2 * out.action_match, 1)
    fix = ""
    if not passed:
        fix = (out.fix_for_prompt or "").strip() or ("修正：" + "；".join(issues[:3]))
    return {
        "passed": passed,
        "total": total,
        "scores": {"product": out.product_consistency, "artifacts": out.artifacts, "action": out.action_match},
        "motion": motion,
        "static": static,
        "summary": out.summary_zh,
        "issues": issues,
        "fix": fix,
        "has_ref": ref is not None,
    }
