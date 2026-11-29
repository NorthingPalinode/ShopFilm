"""AI quality check (Critic) for generated keyframes.

Pattern borrowed from HKUDS/ViMax `best_image_selector`: generate N candidates, let a vision LLM compare
them objectively against the merchant's product photo, keep the best one and explain why.
Scores are shown to the merchant; a failing best candidate yields a one-click "fix" instruction.
"""
from __future__ import annotations

import logging
from pathlib import Path

from pydantic import BaseModel, Field

from . import shot_recipes
from .providers import get_llm_profile
from .providers.llm import llm_json

log = logging.getLogger("shopfilm.critic")
PASS_PRODUCT, PASS_TEXT, PASS_INTENT = 7, 6, 5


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


def _total(s: dict, has_ref: bool) -> float:
    if has_ref:
        v = 0.45 * s["product_fidelity"] + 0.3 * s["text_artifacts"] + 0.25 * s["intent_match"]
    else:
        v = 0.55 * s["text_artifacts"] + 0.45 * s["intent_match"]
    return round(v, 1)


async def critique_keyframes(ref: Path | None, candidates: list[Path], shot, anchors: str) -> dict | None:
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
            f"本镜头意图：{shot.title}｜{shot.visual_description_zh}\n"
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
    def passes(score: dict) -> bool:
        return (score["product_fidelity"] >= PASS_PRODUCT and score["text_artifacts"] >= PASS_TEXT
                and score["intent_match"] >= PASS_INTENT)

    eligible = ([score for score in scores if passes(score)] or scores) if crop else scores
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
