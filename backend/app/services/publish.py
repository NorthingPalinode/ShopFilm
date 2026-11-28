"""Publish pack: the "last mile" after export — titles, post copy, hashtags and a 3:4 cover,
all checked against the Product Lock facts and the ad-law extreme-word list."""
from __future__ import annotations

import json
import re

from PIL import Image, ImageDraw
from pydantic import BaseModel, Field

from ..config import STORAGE_DIR
from . import director
from .fonts import font, wrap_text
from .media import abs_path, fit_cover, short_hash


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


def make_cover(db, project, shots, title: str, platform: str = "xiaohongshu") -> str | None:
    """Compose a platform cover from the hero keyframe."""
    from ..models import MediaAsset

    brief = project.brief
    pick = next((s for s in shots if s.shot_type == "hero" and s.keyframe_asset_id), None) or next(
        (s for s in shots if s.keyframe_asset_id), None)
    if not pick:
        return None
    src_path = abs_path(db.get(MediaAsset, pick.keyframe_asset_id))
    if not src_path or not src_path.exists():
        return None
    W, H = 1080, 1920 if platform == "douyin" else 1440
    with Image.open(src_path) as im:
        img = fit_cover(im.convert("RGB"), (W, H))
    d = ImageDraw.Draw(img, "RGBA")
    for y in range(int(H * 0.5), H):
        a = int(225 * ((y - H * 0.5) / (H * 0.5)) ** 1.5)
        d.line([(0, y), (W, y)], fill=(38, 26, 18, a))
    tf = font(92, "black")
    lines = wrap_text(title, tf, W - 140)[:2]
    y = H - 120 - 120 - len(lines) * 112
    for ln in lines:
        d.text((70, y), ln, font=tf, fill=(255, 255, 255, 255), stroke_width=2, stroke_fill=(38, 26, 18, 160))
        y += 112
    chips = [x for x in [f"¥{director.price_number(brief.price_text)}" if director.price_number(brief.price_text) else "",
                         brief.promo_text] if x]
    x = 70
    for c in chips:
        f = font(48, "bold")
        w = int(f.getlength(c)) + 56
        d.rounded_rectangle([x, y + 24, x + w, y + 24 + 84], radius=42, fill=(201, 139, 58, 245))
        d.text((x + 28, y + 36), c, font=f, fill=(255, 255, 255, 255))
        x += w + 18
    if brief.shop_name:
        from PIL import ImageFilter

        sf = font(48, "bold")
        tw = int(sf.getlength(brief.shop_name))
        dot_r = 10
        pad_l, pad_r, box_h = 34, 38, 86
        x0, y0 = 60, 56
        x1, y1 = x0 + pad_l + dot_r * 2 + 18 + tw + pad_r, y0 + box_h
        # Soft drop shadow behind shop pill so it pops cleanly over bright sunlit backgrounds
        sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ImageDraw.Draw(sh).rounded_rectangle([x0, y0 + 8, x1, y1 + 8], radius=43, fill=(28, 18, 12, 115))
        img = Image.alpha_composite(img.convert("RGBA"), sh.filter(ImageFilter.GaussianBlur(14)))
        d = ImageDraw.Draw(img, "RGBA")
        d.rounded_rectangle(
            [x0, y0, x1, y1],
            radius=43,
            fill=(46, 30, 20, 232),
            outline=(255, 246, 232, 210),
            width=3,
        )
        cx, cy = x0 + pad_l + dot_r, (y0 + y1) // 2
        d.ellipse([cx - dot_r, cy - dot_r, cx + dot_r, cy + dot_r], fill=(217, 152, 66, 255))
        d.text((cx + dot_r + 18, y0 + 16), brief.shop_name, font=sf, fill=(255, 252, 246, 255))
        img = img.convert("RGB")
    out = STORAGE_DIR / "covers" / f"pub_{project.id}_{short_hash('v3', platform, title, brief.shop_name, pick.keyframe_asset_id, chips)}.jpg"
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, quality=92)
    return "/media/" + out.relative_to(STORAGE_DIR).as_posix()
