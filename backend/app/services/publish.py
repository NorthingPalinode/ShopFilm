"""Publish pack: the "last mile" after export — titles, post copy, hashtags and platform covers,
all checked against the Product Lock facts and the ad-law extreme-word list."""
from __future__ import annotations

import json
import re
from pathlib import Path

from pydantic import BaseModel, Field

from ..models import MediaAsset
from . import director
from .media import abs_path


class PackOut(BaseModel):
    titles: list[str] = Field(min_length=3, max_length=3)
    body: str
    hashtags: list[str] = Field(min_length=3, max_length=10)


class DualPackOut(BaseModel):
    douyin: PackOut
    xiaohongshu: PackOut


PLATFORMS = {"douyin": ("抖音", "9:16"), "xiaohongshu": ("小红书", "3:4")}


def _issues(text: str, brief) -> list[str]:
    return director.fact_issues(text, brief.price_text, brief.promo_text) + [
        f"极限词「{word}」" for word in director.find_extreme_words(text)
    ]


def _safe_copy(pack: dict, brief, shop: dict) -> dict:
    issues = []

    def keep(text: str) -> bool:
        findings = _issues(text, brief)
        issues.extend(findings)
        return bool(text.strip()) and not findings

    name = brief.name or "小店新品"
    if _issues(name, brief):
        name = "小店新品"
    titles = list(dict.fromkeys(text.strip() for text in pack["titles"] if keep(text)))
    for alternative in (f"来试试{name}", f"小店上新｜{name}", f"{name} · 到店小记"):
        if len(titles) >= 3:
            break
        if alternative not in titles:
            titles.append(alternative)
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", pack["body"]) if keep(part)]
    if not paragraphs:
        paragraphs = [f"店里上新了{name}。路过时，欢迎进来坐坐。"]
    location = " · ".join(value for value in (shop.get("address"), shop.get("hours")) if value)
    if location and not _issues(location, brief):
        paragraphs.append(f"到店信息　{location}")
    hashtags = [tag.strip().lstrip("#") for tag in pack["hashtags"]]
    hashtags = [tag for tag in dict.fromkeys(hashtags) if keep(tag) and not re.search(r"\s", tag)]
    for tag in ("小店日常", "附近好店", "探店打卡", "上新日记", "新品分享"):
        if len(hashtags) >= 5:
            break
        if tag not in hashtags:
            hashtags.append(tag)
    return {"titles": titles[:3], "body": "\n\n".join(paragraphs), "hashtags": hashtags[:8], "issues": list(dict.fromkeys(issues))}


async def make_copy(brief, concept, shots, shop: dict | None = None) -> dict:
    facts = json.dumps(director.brief_dict(brief), ensure_ascii=False)
    script = "；".join(s.narration_text for s in shots if s.narration_text)
    if director._use_real_llm():
        from .providers.llm import llm_json

        out = await llm_json(
            DualPackOut,
            "你是小店宣传短片的发布助手，为同一条视频各写一份抖音和小红书发布文案。"
            "抖音简短、开头直给；小红书自然分享，正文 80–150 字，分 2–3 段。"
            "禁止编造地址、营业时间、商品卖点和促销事实。" + director.FACT_RULES,
            f"锁定商品事实：{facts}\n创意：{concept.title}｜{concept.theme}\n口播：{script}\n"
            "输出 douyin 和 xiaohongshu 两个对象，各含 titles（3 个不同角度的短标题）、body（正文）、"
            "hashtags（5–8 个话题，不加 #）。",
            purpose="publish_pack",
        )
        packs = out.model_dump()
    else:
        name = brief.name or "新品"
        offer = brief.promo_text or "新品上市"
        price = f" {brief.price_text}" if brief.price_text else ""
        selling = "、".join((brief.selling_points or [])[:2])
        tags = [name, "小店新品", "探店打卡", "附近好店", "今日上新"]
        packs = {
            "douyin": {"titles": [f"{name}上新！{offer}", f"{offer}｜{name}", f"路过来试试{name}"],
                       "body": f"{name}到店{price}。{selling}。{brief.promo_text}，约朋友一起来看看！", "hashtags": tags},
            "xiaohongshu": {"titles": [f"来店里试试｜{name}{price}", f"新品小记｜{offer}", f"今天在小店试了{name}"],
                           "body": f"今天店里上了{name}。{selling}。\n\n"
                                   f"{('现在' + brief.promo_text + '，') if brief.promo_text else ''}有空约上朋友，来小店坐坐吧。", "hashtags": tags},
        }
    return {platform: _safe_copy(pack, brief, shop or {}) for platform, pack in packs.items()}


def cover_source(db, shots) -> Path | None:
    ordered = sorted(shots, key=lambda shot: shot.shot_type != "hero")
    for shot in ordered:
        if shot.keyframe_asset_id:
            path = abs_path(db.get(MediaAsset, shot.keyframe_asset_id))
            if path and path.is_file():
                return path
    return None
