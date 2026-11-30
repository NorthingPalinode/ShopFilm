"""AI quality check (Critic) for generated keyframes.

Pattern borrowed from HKUDS/ViMax `best_image_selector`: generate N candidates, let a vision LLM compare
them objectively against the merchant's product photo, keep the best one and explain why.
Scores are shown to the merchant; a failing best candidate yields a one-click "fix" instruction.
"""
from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from weakref import WeakValueDictionary

from PIL import Image, ImageOps
from pydantic import BaseModel, Field

from . import shot_recipes
from .providers import get_llm_profile
from .providers.llm import llm_json

log = logging.getLogger("shopfilm.critic")
PASS_PRODUCT, PASS_TEXT, PASS_INTENT = 7, 6, 5
_selection_locks: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()


def selection_lock(concept_id: str) -> asyncio.Lock:
    # Image generation can run in parallel. Compare and publish one chosen frame at a time.
    return _selection_locks.setdefault(concept_id, asyncio.Lock())


def _fingerprint(path: Path) -> tuple[int, bytes] | None:
    try:
        with Image.open(path) as image:
            sample = image.convert("RGB").resize((9, 9), Image.Resampling.LANCZOS)
    except OSError:
        return None
    gray = sample.convert("L").tobytes()
    bits = 0
    for y in range(8):
        for x in range(8):
            index = 9 * y + x
            bits = (bits << 2) | (int(gray[index] > gray[index + 1]) << 1) | int(gray[index] > gray[index + 9])
    return bits, sample.tobytes()


def duplicate_keyframes(candidates: list[Path], selected: list[Path], same_reference: set[Path] | None = None) -> set[int]:
    """Flag close framing using horizontal/vertical dHash and coarse RGB similarity."""
    previous = [(value, path in same_reference if same_reference else False)
                for path in selected if (value := _fingerprint(path)) is not None]
    duplicates = set()
    for index, candidate in enumerate(candidates):
        value = _fingerprint(candidate) if previous else None
        if value is None:
            continue
        bits, rgb = value
        for (other_bits, other_rgb), shared_photo in previous:
            hamming = (bits ^ other_bits).bit_count()
            distance = sum(abs(a - b) for a, b in zip(rgb, other_rgb)) / len(rgb)
            # Product edits can move the same cup and props slightly while keeping the same framing.
            if ((hamming <= 22 and distance <= 24) or (hamming <= 35 and distance <= 12)
                    or (shared_photo and hamming <= 52 and distance <= 44)):
                duplicates.add(index)
                break
    return duplicates


def readable_keyframe(path: Path) -> bool:
    try:
        with Image.open(path) as image:
            image.verify()
    except (OSError, SyntaxError):
        return False
    return True


def passes(score: dict) -> bool:
    return (score["product_fidelity"] >= PASS_PRODUCT and score["text_artifacts"] >= PASS_TEXT
            and score["intent_match"] >= PASS_INTENT)


def distinct_choice(count: int, report: dict | None, duplicates: set[int]) -> int | None:
    clean = [i for i in range(count) if i not in duplicates]
    if not report:
        return next(iter(clean), None)
    eligible = [score for score in report["scores"] if score["index"] in clean and passes(score)]
    if any(score["index"] == report["best"] for score in eligible):
        return report["best"]
    return max(eligible, key=lambda score: score["total"])["index"] if eligible else None


def selection_report(report: dict | None, best: int, duplicates: set[int], *, retry_selected: bool = False) -> dict | None:
    if report is None:
        if best not in duplicates:
            return None
        report = {"best": best, "scores": [], "has_ref": False}
    elif best == report["best"] and best not in duplicates and not retry_selected:
        return report
    score = next((s for s in report["scores"] if s["index"] == best), None)
    passed = bool(score and passes(score) and best not in duplicates)
    if best in duplicates:
        summary = "这张仍与其他镜头构图相近，建议换个机位。"
        fix = "换拍摄角度与前后景布置，同时保留本镜动作和商品外观。"
    elif passed:
        summary = "换机位重绘后选中这张。" if retry_selected else "选了构图和全片其他镜头更不同的一张。"
        fix = ""
    elif retry_selected and score is None:
        summary = "换机位后已避开相似画面，请核对商品与动作。"
        fix = ""
    else:
        summary = "这张仍有画面问题，建议修改。"
        fix = "修正以下问题：" + "；".join((score or {}).get("issues", [])[:3]) if score and score["issues"] else ""
    return {**report, "best": best, "passed": passed, "summary": summary, "fix": fix}


class CandScore(BaseModel):
    index: int
    product_fidelity: int = Field(ge=0, le=10)
    text_artifacts: int = Field(ge=0, le=10)
    intent_match: int = Field(ge=0, le=10)
    issues: list[str] = Field(default_factory=list)


class CriticOut(BaseModel):
    scores: list[CandScore]
    best_index: int
    summary_zh: str
    fix_for_prompt: str = ""


class StudioPhotoReview(BaseModel):
    product_matches: bool
    clean_artwork: bool
    composition_ok: bool
    summary: str


async def review_studio_photo(source: Path, candidate: Path, intent: str, anchors: str) -> StudioPhotoReview | None:
    profile = get_llm_profile()
    if profile.is_mock or profile.provider_type == "mock":
        return None
    comparison = candidate.with_suffix(".review.jpg")

    def compare() -> None:
        panel = Image.new("RGB", (1440, 800), "#ded9d0")
        for index, path in enumerate((source, candidate)):
            with Image.open(path) as original:
                photo = ImageOps.contain(original.convert("RGB"), (700, 780), Image.Resampling.LANCZOS)
                panel.paste(photo, (index * 720 + (720 - photo.width) // 2, (800 - photo.height) // 2))
        panel.save(comparison, "JPEG", quality=93)

    try:
        await asyncio.to_thread(compare)
        return await llm_json(
            StudioPhotoReview,
            "你是商业商品摄影验收员。输入是一张双栏对照图，左半边是商品原始参考，右半边是生成的摄影图。只给右半边打分。",
            "product_matches：右图是左图的同款商品，容器、颜色层次、冰块和配料没有明显变化。布景和光影改变允许。"
            "clean_artwork：只检查右图有没有附加的标题、价签、乱码或水印。左图的文字不计入；商品本身保留的原包装文字不计入。"
            f"composition_ok：右图大致符合「{intent}」。只在商品被裁掉、位置明显偏离、或者留白被商品或醒目杂物占用时判 false。"
            "如果只是商品略低、略小或空景稍多，且商品完整、文字预留区可用，判 true。"
            f"商品备注：{anchors or '以左图为准'}。summary 用一句中文描述右图。只输出对应字段的 JSON。",
            images=[comparison], purpose="critic_studio_photo",
        )
    except Exception:  # noqa: BLE001 — the original reference still anchors subsequent shots
        log.warning("Studio photo check unavailable", exc_info=True)
        return None
    finally:
        comparison.unlink(missing_ok=True)


def _total(s: dict, has_ref: bool) -> float:
    if has_ref:
        v = 0.45 * s["product_fidelity"] + 0.3 * s["text_artifacts"] + 0.25 * s["intent_match"]
    else:
        v = 0.55 * s["text_artifacts"] + 0.45 * s["intent_match"]
    return round(v, 1)


async def critique_keyframes(ref: Path | None, candidates: list[Path], shot, anchors: str, *, angle: str = "") -> dict | None:
    """Returns {"best": i, "scores": [...], "summary": str, "fix": str, "passed": bool} or None (no VLM)."""
    p = get_llm_profile()
    if p.is_mock or p.provider_type == "mock" or not candidates:
        return None
    imgs = ([ref] if ref else []) + candidates
    offset = 1 if ref else 0
    recipe = shot_recipes.get(getattr(shot, "recipe", ""))
    crop = bool(ref and recipe and recipe.crop)
    appearance = (
        "1 product_fidelity：按构图裁切，只对比候选实际可见区域与图0对应区域。检查可见容器材质与形状、液体颜色和可见层次、冰块与装饰，"
        "忽略画面外的杯身、杯底和其他细节；画成不同容器或不同饮品的，product_fidelity 不超过 5 分。"
        "画面内的容器必须物理完整：被画面边缘裁掉属于正常构图，但杯子在画面内缺口、被截平、没有杯沿或液面悬空的，"
        "product_fidelity 不超过 3 分。"
        if crop else
        "1 product_fidelity：先看清图0里商品从上到下的颜色层次、冰块、顶部装饰和吸管，再逐项对比候选："
        "容器轮廓与比例、液体颜色及其从上到下的顺序、有无冰块、顶部装饰、吸管是否与图0一致；有无变形、重影、多出一个商品。"
        "颜色顺序不同、少了或多了冰块/装饰，说明画成了另一款商品，product_fidelity 不超过 5 分。"
    )
    if crop and recipe.id in shot_recipes.DRINK_HOOKS:
        appearance += (
            "首帧只拍杯沿内侧的饮品液面，杯身和杯底均出画。同款冰块或对应果片悬在液面上方且尚未触液。"
            "配方指定悬空的主体属于正常布置，只核对它的原料类型及杯中其余可见细节。"
            "如果出现整杯中景、缺少悬空主体或已发生飞溅，intent_match 不超过 4 分。"
        )
    action = ""
    if recipe:
        action = f"目标景别：{recipe.scale}；机位：{angle or recipe.angle}；首帧动作：{recipe.frame}。"
        if angle:
            action += "重绘机位以单列的「机位」为准，首帧动作描述只用于核对主体与瞬间。"
        if recipe.id in shot_recipes.HAND_SHOTS:
            action += "必须看到一只自然的手接触商品；缺手、未接触或手畸形明显时，intent_match 不超过 4 分。"
        if shot_recipes.is_ingredient_or_craft(recipe):
            action += "必须看到配方中的原料或正在制作的瞬间。如果只画完整成品或静置成品，intent_match 不超过 4 分。"
    ref_line = (
        "图0 是商家实拍的商品原图，是唯一的标准答案。"
        + (f"文字备注（可能不准，与图0冲突时一律以图0为准）：{anchors}。" if anchors else "")
        + "\n" if ref
        else "本镜头不展示成品（原料/环境特写），product_fidelity 一律给 10 分，只看文字瑕疵与画面意图。\n"
    )
    # Candidates are numbered from 1 everywhere (prompt, summary, UI). With a reference photo as 图0 this
    # makes 图N == 候选N, so the model's free-text summary can't mix up image and candidate numbers.
    cand_line = "、".join(f"图{i + offset}=候选{i + 1}" for i in range(len(candidates)))
    try:
        out = await llm_json(
            CriticOut,
            "你是电商广告画面质检员，只做客观对比，不评价审美偏好。先找缺陷再打分，必须指出具体位置。只输出 JSON。",
            f"{ref_line}{cand_line}。\n"
            f"本镜头意图：{shot.title}｜{shot.visual_description_zh}\n{action}\n"
            "对每个候选逐项打 0-10 分：\n"
            f"{appearance}图0 可能是随手拍或示意图，只比较商品本身的外观要素，不比较画风、拍摄角度、光线和背景。\n"
            "2 text_artifacts：是否出现任何文字/伪文字/乱码/水印/Logo（出现即≤3分）。\n"
            "3 intent_match：画面是否符合本镜头意图（景别、主体、场景）。\n"
            "issues 用中文短语列出具体问题（如“杯身右侧出现乱码字样”），没有就留空。\n"
            "index 与 best_index 填候选编号（从 1 开始）；summary_zh 里只用“候选1/候选2”称呼，不要用“图几”。\n"
            '输出 JSON：{"scores":[{"index":1,"product_fidelity":8,"text_artifacts":10,"intent_match":7,"issues":[]}],'
            '"best_index":1,"summary_zh":"一句大白话告诉老板为什么选这张、还有什么要注意",'
            '"fix_for_prompt":"如果最佳候选仍有问题，给一句可直接用于重绘的中文修改意见；没有问题留空"}',
            images=imgs,
            purpose="critic_keyframe",
        )
    except Exception:  # noqa: BLE001 — QA must never block generation
        log.warning("keyframe critic failed", exc_info=True)
        return None
    has_ref = ref is not None
    # 1-based as asked; tolerate a model that answers 0-based anyway
    base = 0 if any(sc.index == 0 for sc in out.scores) else 1
    out.best_index -= base
    scores = []
    for sc in out.scores:
        sc.index -= base
        if 0 <= sc.index < len(candidates):
            d = sc.model_dump()
            if not has_ref:
                d["product_fidelity"] = 10
            d["total"] = _total(d, has_ref)
            scores.append(d)
    if not scores:
        return None
    eligible = [score for score in scores if passes(score)] or scores
    best = max(eligible, key=lambda d: d["total"])
    if 0 <= out.best_index < len(candidates):
        chosen = next((d for d in eligible if d["index"] == out.best_index), best)
        if chosen["total"] >= best["total"] - 0.5:  # trust the model unless its pick clearly scores worse
            best = chosen
    passed = passes(best)
    fix = ""
    if not passed:
        fix = (out.fix_for_prompt or "").strip() or "修正以下问题：" + "；".join(best.get("issues", [])[:3])
    return {
        "best": best["index"],
        "scores": scores,
        "summary": out.summary_zh,
        "fix": fix,
        "passed": passed,
        "has_ref": has_ref,
    }
