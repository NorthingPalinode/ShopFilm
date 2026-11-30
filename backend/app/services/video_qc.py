"""AI quality check for generated video clips (runs after the clip is downloaded).

Keyframe QC can't see what the video model does afterwards: the product can deform or drift, text can
appear on packaging, hands can grow extra fingers, or the clip can come out practically static.
The vision LLM compares sampled frames against the approved keyframe and a cheap pixel-difference
check measures whether anything moved at all. The result is advisory: a re-take
costs money, so the merchant decides.
"""
from __future__ import annotations

import logging
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageStat
from pydantic import BaseModel, Field

from . import shot_recipes
from .media import FFMPEG, probe, run_ffmpeg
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


# ================================================================ per-frame fidelity curve (docs/FIDELITY-WINDOW.md)
FIDELITY_VERSION = 1
FIDELITY_STEP = 0.4          # seconds between sampled frames
MOTION_FPS = 10
GRID = 3                     # 3 x 3 tiles per contact sheet
PRODUCT_SCORES = {"一致": 10, "轻微偏差": 7, "明显变化": 3, "不在画面内": None}
DEFECTS = ("变形", "颜色层次", "部件增减", "文字", "畸形手", "闪烁")


class FrameJudge(BaseModel):
    index: int
    product: str
    defect: str = ""
    where: str = ""


class FidelityOut(BaseModel):
    frames: list[FrameJudge]
    artifacts: int = Field(ge=0, le=10)
    action_match: int = Field(ge=0, le=10)
    summary_zh: str = ""
    fix_for_prompt: str = ""


def _product_label(text: str) -> str:
    t = (text or "").strip()
    if "不在" in t or "出画" in t or "absent" in t:
        return "不在画面内"
    if "明显" in t or "changed" in t or "不一致" in t:
        return "明显变化"
    if "轻微" in t or "slight" in t:
        return "轻微偏差"
    return "一致"


def _sample_frames(video: Path, out_dir: Path, tile: tuple[int, int], duration: float) -> list[tuple[float, Path]]:
    w, h = tile
    run_ffmpeg(["-i", str(video), "-an", "-vf",
                f"fps={1 / FIDELITY_STEP:g},scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h}",
                "-q:v", "3", str(out_dir / "s%03d.jpg")], timeout=120)
    out = []
    for i, f in enumerate(sorted(out_dir.glob("s*.jpg"))):
        t = round(i * FIDELITY_STEP, 2)
        if t < duration - 0.05:
            out.append((t, f))
    return out


def _contact_sheets(frames: list[tuple[float, Path]], tile: tuple[int, int], out_dir: Path, stem: str) -> list[Path]:
    from .fonts import font

    w, h = tile
    label_font = font(max(22, w // 11), "bold")
    sheets = []
    per = GRID * GRID
    for k in range(0, len(frames), per):
        chunk = frames[k:k + per]
        rows = (len(chunk) + GRID - 1) // GRID
        sheet = Image.new("RGB", (w * GRID, h * rows), (24, 20, 17))
        draw = ImageDraw.Draw(sheet)
        for j, (t, path) in enumerate(chunk):
            x, y = (j % GRID) * w, (j // GRID) * h
            with Image.open(path) as im:
                sheet.paste(im.convert("RGB"), (x, y))
            label = f"#{k + j + 1} · {t:.1f}s"
            box = draw.textbbox((0, 0), label, font=label_font)
            pad = 8
            draw.rounded_rectangle((x + 6, y + 6, x + 6 + box[2] - box[0] + pad * 2, y + 6 + box[3] - box[1] + pad * 2),
                                   radius=8, fill=(20, 16, 14))
            draw.text((x + 6 + pad - box[0], y + 6 + pad - box[1]), label, font=label_font, fill=(255, 236, 160))
            draw.rectangle((x, y, x + w - 1, y + h - 1), outline=(24, 20, 17), width=3)
        path = out_dir / f"{stem}_sheet{len(sheets) + 1}.jpg"
        sheet.save(path, quality=88)
        sheets.append(path)
    return sheets


def _motion_curve(video: Path, duration: float) -> tuple[list[list[float]], list[float], float]:
    """Mean grey-level step per 0.1 s, glitch times, and the largest change across 2 s (static check)."""
    width, height = 90, 160
    try:
        result = subprocess.run(
            [FFMPEG, "-v", "error", "-i", str(video), "-an", "-vf",
             f"fps={MOTION_FPS},scale={width}:{height}:flags=area,format=gray", "-f", "rawvideo", "pipe:1"],
            capture_output=True, check=True, timeout=60,
        )
    except (subprocess.SubprocessError, OSError):
        return [], [], 0.0
    stride = width * height
    frames = [Image.frombytes("L", (width, height), result.stdout[i:i + stride])
              for i in range(0, len(result.stdout) - stride + 1, stride)]
    motion: list[list[float]] = []
    for i in range(1, len(frames)):
        t = round(i / MOTION_FPS, 2)
        if t > duration:
            break
        motion.append([t, round(ImageStat.Stat(ImageChops.difference(frames[i], frames[i - 1])).mean[0], 3)])
    steps = sorted(v for _, v in motion)
    median = steps[len(steps) // 2] if steps else 0.0
    glitches = [t for t, v in motion if v > max(12.0, median * 4)]
    gap = 2 * MOTION_FPS
    spread = max((ImageStat.Stat(ImageChops.difference(frames[i], frames[i - gap])).mean[0]
                  for i in range(gap, len(frames))), default=0.0)
    return motion, glitches, round(spread, 3)


def _median3(values: list[int | None]) -> list[int | None]:
    out: list[int | None] = []
    for i, v in enumerate(values):
        if v is None:
            out.append(None)
            continue
        near = [x for x in values[max(0, i - 1):i + 2] if x is not None]
        out.append(sorted(near)[len(near) // 2])
    return out


def _qc_rules(shot, has_ref: bool) -> tuple[str, str, bool]:
    """Reference line + recipe-specific exemptions, matching check_video's wording."""
    recipe = shot_recipes.get(getattr(shot, "recipe", ""))
    non_product = getattr(shot, "ref_mode", "product") == "none"
    crop = not non_product and bool(recipe and recipe.crop)
    splash = crop and recipe.id in shot_recipes.DRINK_HOOKS
    rule = ""
    if non_product:
        rule = ("本镜头是工艺/原料/场景过程镜头，不要求展示最终成品杯。product 一律按「一致」填写，"
                "只在 defect 里记录文字、畸形手、闪烁等瑕疵。")
    elif crop:
        rule = "局部镜头只核对入画的部位；因裁切或沿杯身移动而出画的部分不算变化。"
    if splash:
        rule += ("只检查杯沿内侧液面。开始时悬空的冰块或果片应在第一秒落进原饮品，掀起同色液花再回落平稳。"
                 "掉落、局部飞溅和涟漪属于预期动作，不算商品变化；换杯、换色或整杯入画才算。")
    elif not non_product:
        from .director import _LIQUID_CHANGE_RE

        recipe_action = recipe.action if recipe else ""
        moving = f"{recipe_action}{getattr(shot, 'primary_action', '')}{getattr(shot, 'end_state', '')}"
        if _LIQUID_CHANGE_RE.search(moving):
            rule += ("本镜头要求的动作本身会改变液体（如搅拌、注入、融合），由动作造成的液体颜色和层次变化属于预期，"
                     "不算商品变化；只核对容器形状比例、杯沿、吸管、顶部装饰有没有变，以及有没有多出或少了商品。")
    if has_ref:
        ref = ("图0 是这段视频的首帧（外观已和商家实拍照片核对过），是商品外观的唯一标准。"
               "视频分辨率较低，细节（水珠、纹理、碎屑）比图0略模糊属于正常，不算变化。")
    else:
        ref = "本镜头没有首帧参考，以第一格画面里的商品为标准。"
    return ref, rule, non_product


async def measure_fidelity(video: Path, ref: Path | None, shot, anchors: str = "", *,
                           sheet_dir: Path | None = None, stem: str = "clip") -> dict | None:
    """Score every 0.4 s frame of a clip against its keyframe in one vision call (docs/FIDELITY-WINDOW.md §2).

    Returns the `fidelity` dict, or None when no vision model is configured or the call fails.
    """
    p = get_llm_profile()
    if p.is_mock or p.provider_type == "mock" or not video.exists():
        return None
    info = probe(video)
    duration = info.get("duration") or 0.0
    if duration <= 0:
        return None
    landscape = (info.get("width") or 9) > (info.get("height") or 16)
    tile = (640, 360) if landscape else (360, 640)
    recipe = shot_recipes.get(getattr(shot, "recipe", ""))
    camera = (recipe.camera if recipe else shot.camera_movement) or ""
    action = (recipe.action if recipe else shot.primary_action) or shot.visual_description_zh
    ref_line, rule, non_product = _qc_rules(shot, ref is not None)
    anchor_line = f"商品外观备注（与图0冲突时以图0为准）：{anchors.strip()}。\n" if anchors.strip() and not non_product else ""
    with tempfile.TemporaryDirectory() as d:
        work = Path(d)
        frames = _sample_frames(video, work, tile, duration)
        if not frames:
            return None
        out_dir = sheet_dir or work
        out_dir.mkdir(parents=True, exist_ok=True)
        sheets = _contact_sheets(frames, tile, out_dir, stem)
        motion, glitches, spread = _motion_curve(video, duration)
        imgs = ([ref] if ref else []) + sheets
        first = 1 if ref else 0
        sheet_names = "、".join(f"图{first + i}" for i in range(len(sheets)))
        n = len(frames)
        example = '{"frames":[{"index":1,"product":"一致","defect":"","where":""}],"artifacts":9,"action_match":7,"summary_zh":"","fix_for_prompt":""}'
        try:
            out = await llm_json(
                FidelityOut,
                "你是短视频成片质检员，逐帧客观核对商品外观，不评价审美。先找缺陷再下结论，必须指出位置。只输出 JSON。",
                f"{ref_line}\n{anchor_line}"
                f"{sheet_names} 是同一段 {duration:.1f} 秒视频的逐帧采样拼图（每 {FIDELITY_STEP:g} 秒一帧），"
                f"每格左上角标了「#编号 · 时间」，按从左到右、从上到下排列，共 {n} 格（#1 到 #{n}）。\n"
                f"本镜头要求的动作：{action}；运镜：{camera or '不限'}。\n"
                "运镜带来的变化不是缺陷：推近或拉远让商品变大变小、环绕让角度变化、背景视差、构图与图0不同，都正常。"
                "只有商品本身的外观（容器形状比例、颜色层次顺序、冰块有无、顶部装饰、吸管）发生变化才算。\n"
                f"{rule}\n"
                "对每一格判断 product，只能填以下四个之一：\n"
                "「一致」：和图0是同一件商品，外观没变；「轻微偏差」：同一件商品，有小的形变或颜色偏移，但不影响识别；"
                "「明显变化」：变形、层次改变、多出或少了部件、像另一件商品；「不在画面内」：商品出画或被完全遮挡。\n"
                f"有缺陷时 defect 只能填 {'、'.join(DEFECTS)} 之一，where 写具体位置（如“杯身右侧”）；没有就留空。\n"
                "整体再打两项 0-10 分：artifacts（文字、乱码、Logo、畸形手、重影、闪烁、撕裂；出现文字或畸形手 ≤4）；"
                "action_match（要求的动作和运镜是否真的发生）。\n"
                "summary_zh 用一句大白话告诉老板这段能不能用、哪几秒有问题；fix_for_prompt 只在必须重拍时填一句修改意见。\n"
                f"frames 必须覆盖 #1 到 #{n} 全部 {n} 格。输出 JSON，格式示例：{example}",
                images=imgs,
                purpose="fidelity_curve",
            )
        except Exception:  # noqa: BLE001 — measurement must never block the pipeline
            log.warning("fidelity measurement failed", exc_info=True)
            return None
    judged = {f.index: f for f in out.frames if 1 <= f.index <= n}
    raw: list[int | None] = []
    labels: list[str] = []
    for i in range(1, n + 1):
        f = judged.get(i)
        label = "一致" if non_product else (_product_label(f.product) if f else "")
        labels.append(label)
        raw.append(PRODUCT_SCORES.get(label) if label else None)
    smooth = _median3(raw)
    samples = []
    for i, (t, _) in enumerate(frames):
        f = judged.get(i + 1)
        defect = (f.defect or "").strip() if f else ""
        samples.append({
            "t": t, "raw": raw[i], "score": smooth[i], "product": labels[i] or "未判",
            "defect": defect if defect in DEFECTS else defect[:8],
            "where": (f.where or "").strip()[:16] if f else "",
        })
    expects_motion = bool(camera) and camera != "固定机位"
    return {
        "version": FIDELITY_VERSION,
        "step": FIDELITY_STEP,
        "duration": round(duration, 3),
        "samples": samples,
        "missing": n - len(judged),
        "motion": motion,
        "glitches": glitches,
        "spread": spread,
        "static": bool(expects_motion and spread < STATIC_DIFF),
        "artifacts": out.artifacts,
        "action_match": out.action_match,
        "summary": out.summary_zh,
        "suggestion": (out.fix_for_prompt or "").strip(),
        "sheets": [s.name for s in sheets] if sheet_dir else [],
    }
