"""AI Orchestrator: analyze -> concepts -> storyboard -> prompt rewrite, plus fact/compliance rules.

Real calls go through Ark (settings.llm_provider == "ark"); otherwise deterministic templates (mock).
Hard rules (price/promo provenance, char limits, fact checks) are enforced in code for both.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from pydantic import BaseModel, Field

from ..config import SEED_DIR
from ..framing import AspectRatio, PORTRAIT, framing_label
from . import shot_recipes, templates
from .providers import get_llm_profile
from .providers.llm import llm_json

DEMO = json.loads((SEED_DIR / "demo_product.json").read_text(encoding="utf-8"))

# ================================================================ rules
NARRATION_LIMIT = 48
ESTIMATED_CHARS_PER_SECOND = 4.5


def narration_target(count: int, max_duration: int) -> int:
    # Plan copy against the overall length. Individual shots are timed after synthesis.
    total = templates.duration_for(count, max_duration)
    return round((total - 0.6 * count - 0.5) * ESTIMATED_CHARS_PER_SECOND / count)


def spoken_chars(text: str) -> str:
    return "".join(ch for ch in text if ch.isalnum())


_PRICE_RE = re.compile(r"(?:[¥￥]\s*(\d+(?:\.\d+)?))|(?:(\d+(?:\.\d+)?)\s*(?:元|块))")
_PROMO_RES = [
    re.compile(r"(?:新品)?第二杯\s*\S{0,3}?半价"),
    re.compile(r"第二杯\s*\d+(?:\.\d+)?\s*(?:元|块|折)"),
    re.compile(r"买\s*[一1]\s*送\s*[一1]"),
    re.compile(r"\d+(?:\.\d+)?\s*折"),
    re.compile(r"满\s*\d+\s*减\s*\d+"),
    re.compile(r"(?:限时|开业|新品|周末)(?:特价|优惠|免单|立减\s*\d+\s*元?)"),
]
PROMO_HINT_RE = re.compile(r"半价|买.{0,2}送.{0,2}|\d+(?:\.\d+)?折|满\d+减\d*|免单|立减|特价")

EXTREME_WORDS = [
    "最好", "最佳", "最低", "最高", "最优", "最强", "最便宜", "最受欢迎", "最正宗", "第一", "NO.1", "No.1",
    "顶级", "极致", "史上", "全网最", "国家级", "世界级", "绝对", "100%", "万能", "唯一", "首个", "首选",
    "独一无二", "销量冠军", "全球", "顶尖", "永久", "根治", "零风险",
]


def clip_text(text: str, limit: int) -> str:
    """Shorten to `limit` chars at a phrase boundary instead of mid-word ("看着就舒" -> "…桂花香")."""
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    cut = max((i for i, ch in enumerate(text[: limit + 1]) if ch in "，,。！!？?、；;"), default=-1)
    if cut >= max(4, limit // 2):
        return text[:cut].rstrip("，,、；;")
    return text[:limit]


def extract_price(raw: str) -> str:
    m = _PRICE_RE.search(raw or "")
    if not m:
        return ""
    num = m.group(1) or m.group(2)
    return f"{num} 元"


def price_number(price_text: str) -> str | None:
    m = re.search(r"\d+(?:\.\d+)?", price_text or "")
    return m.group(0) if m else None


def extract_promo(raw: str) -> str:
    for rx in _PROMO_RES:
        m = rx.search(raw or "")
        if m:
            return re.sub(r"\s+", "", m.group(0))
    return ""


def find_extreme_words(text: str) -> list[str]:
    return [w for w in EXTREME_WORDS if w in (text or "")]


def fact_issues(text: str, price_text: str, promo_text: str) -> list[str]:
    """Return problems where text states a price/promo different from the locked facts."""
    issues = []
    locked = price_number(price_text)
    for m in _PRICE_RE.finditer(text or ""):
        num = m.group(1) or m.group(2)
        if locked is None or float(num) != float(locked):
            issues.append(f"出现了未锁定的价格「{m.group(0)}」")
    compact = re.sub(r"\s+", "", text or "")
    for m in PROMO_HINT_RE.finditer(compact):
        if not promo_text or m.group(0) not in promo_text.replace(" ", ""):
            issues.append(f"出现了未锁定的优惠表述「{m.group(0)}」")
    return issues


# ================================================================ schemas
class AnalyzeOut(BaseModel):
    shop_name: str = ""
    name: str
    category: str = ""
    selling_points: list[str] = Field(default_factory=list)
    ingredients: list[str] = Field(default_factory=list)
    visual_features: str = ""


class StyleBible(BaseModel):
    palette: list[str] = Field(min_length=2, max_length=5)
    lighting: str
    camera: str
    mood: str
    pace: str
    positive: str
    negative: str


class ConceptOut(BaseModel):
    title: str
    tag: str = ""
    is_recommended: bool = False
    theme: str
    hook: str
    script_summary: str
    duration_sec: int = 20
    style_bible: StyleBible
    audio_tone: str = ""
    director_rationale: str = ""


class ConceptsOut(BaseModel):
    concepts: list[ConceptOut] = Field(min_length=3, max_length=3)


class ShotOut(BaseModel):
    shot_type: str
    title: str
    duration_sec: int = 5
    camera_scale: str = ""
    camera_movement: str = ""
    visual_description_zh: str
    director_intent_zh: str = ""
    photo_elements_zh: str = ""
    ai_elements_zh: str = ""
    narration_text: str
    subtitle_text: str
    overlay_badge_text: str = ""
    keyframe_prompt: str
    video_prompt: str
    ref_mode: str = "product"          # product: lock the merchant photo | none: AI scene without the product
    primary_action: str = ""           # one physical action, described by its visible consequence
    end_state: str = ""                # static snapshot of the last frame
    transition_in: str = ""            # fade | zoomin | smoothleft | fadewhite
    keywords: list[str] = Field(default_factory=list)
    recipe: str = ""                   # shot recipe id from services/shot_recipes.py


class StoryboardOut(BaseModel):
    set_zh: str = ""                   # one shared set/props line every shot reuses (continuity)
    shots: list[ShotOut] = Field(min_length=2, max_length=8)


class TemplateScriptOut(BaseModel):
    lines: list[str] = Field(min_length=3, max_length=8)


class ExpandedNarration(BaseModel):
    lines: dict[str, str]


class RewriteOut(BaseModel):
    video_prompt: str
    change_summary_zh: str


def brief_dict(b) -> dict:
    return {
        "shop_name": b.shop_name, "name": b.name, "category": b.category, "price_text": b.price_text,
        "promo_text": b.promo_text, "selling_points": b.selling_points, "ingredients": b.ingredients,
        "visual_features": b.visual_features,
    }


def _use_real_llm() -> bool:
    p = get_llm_profile()
    return not p.is_mock and p.provider_type != "mock"


FACT_RULES = (
    "【硬性规则】只允许引用“锁定商品事实”中的价格与优惠；不得编造其他价格、折扣、功效、销量；"
    "店名只能使用商品事实里提供的 shop_name，未提供时用“店里”等泛称，不得编造店名或沿用示例里的名称；"
    "不得使用广告法极限词（最好/最佳/第一/顶级/极致/唯一/全网最低等）；画面提示词中禁止出现文字、字幕、Logo。"
)

KAIKOU_SPOKEN_RULES = (
    "【口播去AI味规则（参考开口Kaikou）】口播旁白必须像小店老板自然聊天一样说人话："
    "句子说完整、多用常见双字词、长短句穿插、口语轻松自然；"
    "严禁出现“甄选/臻享/匠心巨献/为您呈现/开启味蕾之旅/沉浸式体验”等书面硬广 AI 腔，成语俗语点到为止。"
)


async def expand_narration(brief, rows: list[dict]) -> dict[str, str]:
    if not rows or not _use_real_llm():
        return {}
    result = await llm_json(
        ExpandedNarration,
        "为 15–30 秒的小店广告补全过短的口播。只写列出的镜头，贴近建议字数（不计标点）。保留原口播的措辞和数字，可调整标点，"
        "结合已确认的商品事实和这一镜可以看到的画面补充具体细节，或在最后一镜补全到店邀请。"
        "不要重复报价格或优惠，不添加未经确认的配料、口感、功效或营业承诺。"
        "说完整句，不用感叹词或拉长标点凑时间。" + KAIKOU_SPOKEN_RULES + FACT_RULES,
        json.dumps({"商品事实": brief_dict(brief), "待扩写镜头": rows}, ensure_ascii=False)
        + '\n以镜头 id 为键输出 JSON：{"lines":{"镜头id":"扩充后的口播"}}。',
        retries=1, purpose="expand_narration",
    )
    return result.lines


def _remove_unconfirmed_demo_shop(text: str, brief) -> str:
    demo_shop = DEMO["brief"]["shop_name"]
    if (brief.shop_name or "").strip() == demo_shop:
        return text
    return text.replace(f"路过{demo_shop}", "路过这里").replace(demo_shop, "这家小店")


def valid_narration_expansion(original: str, candidate: str, brief, limit: int) -> bool:
    base, revised = spoken_chars(original), spoken_chars(candidate)
    if not (base in revised and len(revised) > len(base) and len(revised) <= limit and len(candidate) <= NARRATION_LIMIT):
        return False
    if (_remove_unconfirmed_demo_shop(candidate, brief) != candidate
            or find_extreme_words(candidate) or fact_issues(candidate, brief.price_text, brief.promo_text)):
        return False
    # Preserve all numbers and offers already stated in the line, including their occurrence count.
    numbers = r"\d+(?:\.\d+)?|[零〇一二两三四五六七八九十百千万]+(?=\s*[元块折])"
    return (re.findall(numbers, original) == re.findall(numbers, candidate)
            and PROMO_HINT_RE.findall(original) == PROMO_HINT_RE.findall(candidate))

# Each shot is generated independently, so the storyboard itself must not ask the product to change state
# and then change back (e.g. "stirred until uniform" followed by a layered hero shot).
STORY_CONTINUITY_RULES = (
    "【叙事与连贯性规则】一支有广告质感的产品介绍短片，要把“制作/场景叙事”和“真品展示”自然结合：\n"
    "1. 前半段过程/工艺镜头（ref_mode=none）不锁原图，大胆拍原料质感、茶筅现刷、咖啡萃取、鲜果现切、液体注入形成分层等动态制作画面，让观众看到产品从哪来、怎么做，而不是全程盯着静态成品图。\n"
    "2. 后半段成品主角和收尾镜头（ref_mode=product）锁定商家实拍照片中的商品本体（容器、颜色层次、冰块与装饰完全一致），但必须主动变换拍摄机位、景别与咖啡馆/小店环境角度（例如低角吧台英雄特写、窗边逆光手持、午后柔光留白收尾），不要每镜照搬原图的窗框和桌面。\n"
    "3. 收尾镜头的成品放在画面下半部，上方约 45% 留出干净明亮的虚化背景（用来叠加精致价格信息卡）。"
)
STORY_TRANSITIONS = ("fade", "zoomin", "smoothleft", "fadewhite", "none")
# Actions that alter the finished product's look; hero/outro must never contain them.
_ALTERS_PRODUCT_RE = re.compile(r"搅|混合|交融|融合|调匀|均匀|喝|倒出|吸一口|化开")
# Actions where the liquid itself moves/forms, so "keep the layers fixed" would contradict the action.
_LIQUID_CHANGE_RE = re.compile(r"搅|混合|交融|融合|调匀|均匀|注入|倒入|倒进|淋|浇|冲入|溶|化开|形成")


# ================================================================ analyze
async def analyze(raw_prompt: str, images: list[Path]) -> tuple[dict, dict]:
    """Return fields and sources. Shop name, price and promotion must come from the supplied text."""
    if _use_real_llm():
        out = await llm_json(
            AnalyzeOut,
            "你是小店商品资料整理助手。结合商家上传的商品图片和一句话需求，提取结构化商品资料。只输出 JSON。",
            f"商家一句话需求：{raw_prompt}\n"
            "请输出 JSON：{\"shop_name\":原话里明确写出的店名(没有则空),\"name\":商品名,\"category\":品类,"
            "\"selling_points\":[3个以内的卖点，口语化、不夸大],\"ingredients\":[配料],"
            "\"visual_features\":从图片中看到的外观特征}。不要输出价格和优惠。\n"
            "visual_features 是后续所有画面生成与质检的外观标准，必须严格依据图片、不能按商品名想当然：\n"
            "按“容器 → 从上到下逐层 → 杯中/表面细节 → 道具”的顺序写，格式示例（与本商品无关）："
            "“磨砂塑料杯；顶部约 1/5 白色奶盖，表面撒抹茶粉；中段浅棕色奶茶；底部约 1/5 黑色珍珠；"
            "无冰块；杯壁无水珠；没有插吸管。”"
            "每层写清实际颜色；看不清的部分写“不确定”，不要编造图中没有的桂花、吸管等元素。",
            images=images or None,
            purpose="analyze_product",
        )
        fields = out.model_dump()
    else:
        fields = _mock_analyze(raw_prompt)
    shop_name = fields["shop_name"].strip()
    fields["shop_name"] = shop_name if shop_name and shop_name in raw_prompt else ""
    fields["price_text"] = extract_price(raw_prompt)
    fields["promo_text"] = extract_promo(raw_prompt)
    sources = {
        "name": "user_text" if fields["name"] and fields["name"] in raw_prompt else ("image" if images else "inferred"),
        "category": "inferred",
        "shop_name": "user_text" if fields["shop_name"] else "missing",
        "price_text": "user_text" if fields["price_text"] else "missing",
        "promo_text": "user_text" if fields["promo_text"] else "missing",
        "selling_points": "inferred",
        "ingredients": "image" if images else "inferred",
        "visual_features": "image" if images else "inferred",
    }
    return fields, sources


def _mock_analyze(raw: str) -> dict:
    d = DEMO["brief"]
    if d["name"] in raw:
        return {k: d[k] for k in ("shop_name", "name", "category", "selling_points", "ingredients", "visual_features")}
    m = re.search(r"(?:上新了?|新品|推出了?|上架了?)(?:一款|一个)?([一-龥A-Za-z]{2,12}?)(?=[，,。！!\s\d]|$)", raw)
    name = m.group(1) if m else "招牌新品"
    cat = "咖啡饮品" if re.search("咖啡|拿铁|美式|摩卡", raw) else "茶饮" if "茶" in raw else "甜点烘焙" if re.search("蛋糕|面包|甜点", raw) else "饮品"
    return {
        "shop_name": "",
        "name": name,
        "category": cat,
        "selling_points": ["新品上市", "口感顺滑", "适合与朋友分享"],
        "ingredients": [],
        "visual_features": "（Mock 识别）商品主体位于画面中央，暖色调",
    }


# ================================================================ concepts
async def generate_concepts(brief, platform: str, refine: str = "", previous: list | None = None, campaign_goal: str = "",
                            *, aspect_ratio: AspectRatio = PORTRAIT) -> list[dict]:
    facts = json.dumps(brief_dict(brief), ensure_ascii=False)
    style_defaults = drink_style_defaults(brief)
    if _use_real_llm():
        prev = ""
        if refine and previous:
            prev = "上一轮方案：" + "；".join(c.title for c in previous) + f"\n商家微调要求：{refine}\n"
        out = await llm_json(
            ConceptsOut,
            f"你是服务小店的商业短视频导演。为商家生成 3 个差异化的{framing_label(aspect_ratio)}短视频创意方向，第 1 个为推荐方案。" + FACT_RULES,
            f"锁定商品事实：{facts}\n发布平台：{platform}\n宣传目标：{campaign_goal}\n{prev}"
            f"参考饮品光线与配色：{json.dumps(style_defaults, ensure_ascii=False)}。"
            "要求：总时长约 20 秒、4–5 个镜头、自然光商业摄影美学，拍出真正让人想买单的产品介绍短片感。"
            "推荐“前段工艺/原料/场景叙事（如现刷抹茶、浓缩萃取、鲜果现切、淋入形成分层）+ 后段真品主角换视角亮相（如吧台低角英雄镜、窗边逆光手持、柔光留白收尾）”的结构。输出 JSON："
            '{"concepts":[{"title":"4-6字标题","tag":"标签","is_recommended":true,"theme":"核心主题",'
            '"hook":"开场3秒钩子","script_summary":"中文脚本摘要(60字内)","duration_sec":20,'
            '"style_bible":{"palette":["#hex主色","#hex辅助色","#hex点缀色"],"lighting":"英文光影关键词",'
            '"camera":"英文镜头质感关键词","mood":"中文情绪","pace":"中文节奏","positive":"英文正向风格词",'
            '"negative":"英文负向词"},"audio_tone":"配音/音乐基调","director_rationale":"为什么推荐(面向老板的大白话)"}]}',
            purpose="generate_concepts",
        )
        concepts = [c.model_dump() for c in out.concepts]
    else:
        concepts = _mock_concepts(brief, platform, refine)
    for concept in concepts:
        concept["style_bible"].update(style_defaults)
    if not any(c["is_recommended"] for c in concepts):
        concepts[0]["is_recommended"] = True
    return concepts


def drink_style_defaults(brief) -> dict:
    if shot_recipes.pack_for(brief) != "drink":
        return {}
    traits = shot_recipes._traits(brief)
    if traits & {"iced", "fruit"}:
        return {"lighting": "bright cool daylight, crisp highlights and fresh saturated colors",
                "palette": ["#E6FBFF", "#16A7B4", "#B8E85A"]}
    if "hot" in traits or any(word in f"{brief.name}{brief.category}" for word in ("咖啡", "奶茶", "拿铁", "美式", "摩卡")):
        return {"lighting": "soft warm window light with cream highlights and warm brown tones",
                "palette": ["#F6E9D3", "#79513D", "#C9986F"]}
    return {}


def _mock_concepts(brief, platform: str, refine: str) -> list[dict]:
    name = brief.name or "新品"
    sp = brief.selling_points or ["口感顺滑"]
    promo = brief.promo_text
    plat = "小红书" if platform == "xiaohongshu" else "抖音"
    concepts = [
        {
            "title": "秋日暖意", "tag": "新品推广", "is_recommended": True,
            "theme": f"用明亮的自然光和原料特写，讲出{name}的温度与香气",
            "hook": f"开场 3 秒：{sp[0]}的原料微距，一眼就有季节感",
            "script_summary": f"原料特写 → 光影流动 → 成品亮相 → 价格与{promo or '新品'}收尾",
            "duration_sec": 20,
            "style_bible": {"palette": ["#F3E6D3", "#C98B3A", "#4A3222"], "lighting": "bright natural window light, soft warm sunlight, gentle shadows",
                            "camera": "commercial food photography, shallow depth of field, slow dolly", "mood": "温暖、治愈",
                            "pace": "舒缓", "positive": "clean, airy, premium, appetizing", "negative": "text, logo, watermark, distorted cup, dark, cluttered"},
            "audio_tone": "温柔女声 + 暖秋咖啡馆轻音乐",
            "director_rationale": f"{plat}用户喜欢有季节感、干净明亮的画面；先讲香气再给价格，既种草又不像硬广。",
        },
        {
            "title": "食欲特写", "tag": "产品种草", "is_recommended": False,
            "theme": f"用近景和光影放大{name}的质感",
            "hook": "开场：微距推近商品表面，看清纹理与高光",
            "script_summary": "微距推近 → 光影流动 → 成品环绕 → 价格收尾",
            "duration_sec": 20,
            "style_bible": {"palette": ["#F6EFE6", "#8A5A2B", "#E8A33D"], "lighting": "bright key light, crisp highlights",
                            "camera": "macro lens, slow motion, high detail", "mood": "诱人、有冲击力", "pace": "先慢后快",
                            "positive": "glossy, rich texture, appetizing", "negative": "text, logo, watermark, blur, dark"},
            "audio_tone": "有节奏感的旁白 + 轻快音乐",
            "director_rationale": "前 3 秒的动态特写最能提升完播率，适合想快速吸引注意的新品。",
        },
        {
            "title": "校园午后打卡", "tag": "氛围故事", "is_recommended": False,
            "theme": f"把{name}放进大学生的午后日常，强调分享与打卡",
            "hook": "开场 3 秒：阳光洒进店里的校园咖啡角",
            "script_summary": f"原料特写 → 窗光流动 → 成品高光 → {promo or '新品'}邀请到店",
            "duration_sec": 20,
            "style_bible": {"palette": ["#FAF4EA", "#9DBF9E", "#E8A33D"], "lighting": "afternoon sunlight, airy and fresh",
                            "camera": "lifestyle photography, handheld feel, medium shots", "mood": "轻松、青春", "pace": "轻快",
                            "positive": "fresh, youthful, cozy", "negative": "text, logo, watermark, crowded, dark"},
            "audio_tone": "元气女声 + 轻快校园午后",
            "director_rationale": "强调“约室友一起来”，和第二杯优惠天然契合，适合带动到店。",
        },
    ]
    if refine:
        for c in concepts:
            c["director_rationale"] = f"（已按“{refine}”调整）" + c["director_rationale"]
            if "优惠" in refine and promo:
                c["hook"] = f"开场 3 秒直接亮出「{promo}」，再展示产品"
            if "清新" in refine or "温暖" in refine:
                c["style_bible"]["lighting"] += ", softer and fresher tones"
                c["style_bible"]["palette"][0] = "#FBF6EE"
            if "小红书" in refine:
                c["tag"] = "小红书种草"
            if "抖音" in refine:
                c["style_bible"]["pace"] = "快节奏"
    return concepts


# ================================================================ storyboard
async def generate_template_storyboard(brief, concept, template: dict, count: int, has_photo: bool, max_duration: int,
                                       *, sound_only: bool = False) -> tuple[list[dict], str]:
    plan = templates.plan(template, brief, count, has_photo)
    drink = shot_recipes.pack_for(brief) == "drink"
    if not drink:
        roles, preferred = map(list, zip(*plan))
        allowed = list(dict.fromkeys([*shot_recipes.recipes_for(brief, has_photo, count), *preferred]))
        require_craft = any(shot_recipes.is_ingredient_or_craft(recipe) for recipe in preferred)
        plan = list(zip(roles, shot_recipes.ensure_variety(preferred, allowed, roles, require_craft=require_craft)))
    opening = plan[0][1]
    short = drink and shot_recipes.allows_short_opening(opening.id, 0, opening.ref_mode)
    lengths = templates.shot_durations(templates.duration_for(count, max_duration), [role for role, _ in plan], short)
    target = narration_target(count, max_duration)
    name = brief.name or "这款新品"
    offer = "，".join(value for value in (brief.price_text, brief.promo_text) if value)
    style = concept.style_bible or {}
    opening_campaign = template.get("goal") == "opening" and bool(template.get("prefer_shots"))
    fast_cuts = opening_campaign and style.get("pace") == "快节奏"
    defaults = ([name + "上新了"] + ["近看更有细节"] * (count - 3)
                + [offer or f"{name}今天开卖", "路过小店，进来坐坐"])
    if opening_campaign:
        defaults[0] = "跟大家分享小店的开业消息"
        defaults[-2] = offer or f"来看看我们的{name}"
        defaults[-1] = "欢迎关注小店的开业消息"
    lines = defaults
    if not sound_only and _use_real_llm():
        opening_details = (getattr(brief, "raw_prompt", "") or "").strip()[:600] if opening_campaign else ""
        detail_line = f"商家原始需求（用于明确填写的开业日期、门店地址和试吃规则）：{opening_details}\n" if opening_details else ""
        outline = "\n".join(
            f"第{i + 1}镜：{recipe.name}，画面：{recipe.frame}，口播约 {6 if i == 0 and short else target} 字"
            for i, (_, recipe) in enumerate(plan)
        )
        result = await llm_json(
            TemplateScriptOut,
            "为抖音和小红书共用的短片写逐镜口播。按给定顺序只写口播，不修改动作。"
            "每镜说完整一句，结合画面和已确认的商品细节，按建议字数写成能自然接续的口播。价格与优惠只在倒数第二镜提一次，结尾邀请到店。"
            + ("按模板用途区分开业预告、试营业和正式开业。只有事实明确时才说具体日期、地址、试吃规则或活动；不编造客流。" if opening_campaign else "")
            + KAIKOU_SPOKEN_RULES + FACT_RULES,
            f"商品事实：{json.dumps(brief_dict(brief), ensure_ascii=False)}\n需求：{concept.script_summary}\n"
            f"模板用途：{template.get('description', '')}\n"
            f"{detail_line}"
            f"{outline}\n输出 JSON 对象 lines，含 {count} 条逐镜口播。",
            purpose="template_narration",
        )
        if len(result.lines) == count:
            lines = result.lines
    set_zh = style.get("set") or "统一场景与道具，保持原有商品外观"
    shots = []
    for i, (role, recipe) in enumerate(plan):
        line = clip_text(_remove_unconfirmed_demo_shop(lines[i], brief),
                         8 if i == 0 and short else min(NARRATION_LIMIT, target + 8))
        if not line or fact_issues(line, brief.price_text, brief.promo_text) or find_extreme_words(line):
            line = clip_text(defaults[i], NARRATION_LIMIT)
            if fact_issues(line, brief.price_text, brief.promo_text) or find_extreme_words(line):
                line = "欢迎到店看看"
        ref_mode = recipe.ref_mode if has_photo else "none"
        transition = templates.drink_transition(i, role, plan[i - 1][1].id if i else "") if drink else ("fade" if i else "")
        if i and fast_cuts:
            transition = "none"
        shot = ShotOut(
            shot_type=role, title=recipe.name, duration_sec=lengths[i],
            camera_scale=recipe.scale, camera_movement=recipe.camera, recipe=recipe.id,
            visual_description_zh=recipe.frame, director_intent_zh=f"沿用模板的「{recipe.name}」镜头。",
            photo_elements_zh="商品外观以参考照片为准" if ref_mode == "product" else "",
            narration_text=line, subtitle_text=line,
            keyframe_prompt=f"{style.get('lighting', '')}. {recipe.frame}",
            video_prompt=recipe.motion, ref_mode=ref_mode, primary_action=recipe.action, end_state=recipe.end_state,
            transition_in=transition,
            keywords=[word for word in (brief.name, brief.price_text) if word and word in line],
        )
        shots.append(shot.model_dump())
    if drink:
        _apply_drink_frames(shots, brief)
    if sound_only:
        _apply_sound_only(shots, brief)
    return shots, set_zh


async def generate_storyboard(brief, concept, shot_count: int = 4, has_photo: bool = True, max_duration: int = 30,
                              *, sound_only: bool = False, aspect_ratio: AspectRatio = PORTRAIT) -> tuple[list[dict], str]:
    count = max(2, min(8, int(shot_count or 4)))
    recipes = shot_recipes.recipes_for(brief, has_photo, count)
    total_hint = templates.duration_for(count, max_duration)
    drink = shot_recipes.pack_for(brief) == "drink"
    if not has_photo and not drink:
        recipes += [r for r in shot_recipes.recipes_for(brief, shot_count=count)
                    if r.ref_mode == "product" and not r.needs and r.risk == "low"]
    default_set = ("桌面沿用商品照的材质，窗边自然光与少量绿植虚化背景" if drink
                   else "浅色木质桌面，圆形米色石质杯垫，窗边自然光与少量绿植虚化背景")
    roles = ["process"] * (count - 2) + ["hero", "outro"]
    plan = shot_recipes.drink_plan(recipes, count) if drink else []
    if plan:
        recipes = list(dict.fromkeys([*recipes, *plan]))
    plan_instruction = (
        "饮品片按商业产品介绍短片的叙事节奏组织：前半段用不锁原图的工艺/原料/制作过程镜头（如现刷、现萃、鲜切、注入分层）拉满食欲和故事感，"
        "后半段切回锁商品原图的真实成品，但主动换全新的咖啡馆视角（吧台低角英雄镜、窗边逆光手持、午后柔光留白收尾）。\n"
        "本次已按商品特征排好每镜的 recipe 顺序，请按以下顺序填写 recipe，并结合本商品的具体原料、卖点和创意主题写出有画面感、不生硬的画面说明与口播："
        + " → ".join(f"{r.id}（{r.name}·{r.job}）" for r in plan) + "。\n"
        if plan else "同一个 recipe 尽量不重复使用；标为较难的镜头全片最多用一个。\n"
    )
    target = narration_target(count, max_duration)
    facts = json.dumps(brief_dict(brief), ensure_ascii=False)
    style = json.dumps(concept.style_bible, ensure_ascii=False)
    offer = "，".join(value for value in (brief.price_text, brief.promo_text) if value)
    offer_instruction = (
        "已锁定的价格和优惠只在成品高光镜头说一次。价格用阿拉伯数字，严格沿用锁定事实。"
        if offer else "没有锁定价格或优惠，全片口播与字幕只描述商品，不报价或暗示促销。"
    )
    fallback_lines = {
        "process": "来看看商品的细节",
        "hero": f"{brief.name or '这款新品'}，{offer or '欢迎试试'}",
        "outro": "路过小店，进来坐坐",
    }
    used_llm = False
    if _use_real_llm():
        out = await llm_json(
            StoryboardOut,
            f"你是商业短视频分镜导演，为抖音和小红书共用的{framing_label(aspect_ratio)}产品介绍短片，把创意拆成正好 {count} 个镜头。"
            + (
                f"第 {count - 1} 镜为成品高光(hero)，第 {count} 镜为收尾(outro)，前 {count - 2} 镜为过程/工艺镜头(process)。"
                if count >= 3
                else "第 1 镜为成品高光(hero)，第 2 镜为收尾(outro)。"
            )
            + "第 1 镜是钩子：从具体的生活痛点/馋意瞬间或现制工艺切入（如“下午犯困，来杯现刷的…”）；"
            "不要用“看看这杯/今天给大家推荐”这类僵硬的看图说话开头。每个镜头只做一件事。三镜及以上至少三种景别，"
            "相邻镜头的景别与角度至少改变一项。有可用工艺或原料时至少用一镜，构图与首帧动作以配方表为准。"
            + STORY_CONTINUITY_RULES
            + FACT_RULES
            + KAIKOU_SPOKEN_RULES,
            f"锁定商品事实：{facts}\n创意：{concept.title}｜{concept.theme}｜钩子：{concept.hook}｜脚本：{concept.script_summary}\n"
            f"Style Bible：{style}\n"
            f"严格输出 {count} 个镜头。"
            + ("这是纯音效版。narration_text 与 subtitle_text 留空；除收尾外，每镜 overlay_badge_text 只放 3–5 字的真实卖点或价格。"
               if sound_only else
            "每镜 narration_text（口播）与 subtitle_text（字幕）必须一致，且有口播版不要加多余的左上角贴片（overlay_badge_text 全部留空）。"
            f"每幕口播约 {target} 字（不计标点），像真实小店老板自然安利，按「生活痛点/现制钩子 → 制作工艺与分层/口感卖点 → 成品展示 → 轻松到店邀请」递进，相邻镜头自然接续。"
            + offer_instruction + "收尾口播用一句自然亲切的到店邀请（如“路过的话，进来喝一杯吧”）。"
            "冰块或果片落入饮品的开场钩子只安排 2 秒，口播控制在 6 字左右。")
            + "set_zh 写全片统一的整体氛围、主光来向和材质基调（一句中文），遵循 Style Bible，允许不同镜头切换吧台/窗边/桌面等机位角度。"
            "photo_elements_zh 写画面中来自商家照片的元素，ai_elements_zh 写 AI 补充的场景或工艺元素。"
            "【镜头动作库】每个镜头必须从下面的动作库里选一个 recipe（填 id），"
            "visual_description_zh、keyframe_prompt 和口播必须紧密结合本商品的真实原料和卖点，写出具体生动的商业画面（不要空洞照抄模板词）。"
            + plan_instruction + f"{shot_recipes.menu_text(recipes)}\n"
            f"transition_in 从 {'/'.join(STORY_TRANSITIONS)} 中选（第 1 镜留空），keywords 为字幕中需要高亮的 1-2 个词（卖点或价格，必须原样出现在 subtitle_text 中）。"
            "keyframe_prompt 用中文或英文详细描述首帧静态商业摄影画面（景别、主体动作瞬间、光影、虚化背景；不堆空词），video_prompt 描述清晰流畅的运动过程；都不要出现任何文字/Logo。"
            "ref_mode=product 的镜头里，严格保留参考照片中的容器形状、液体颜色层次与冰块/装饰，同时主动变换咖啡馆拍摄机位与背景构图。输出 JSON："
            '{"set_zh":"统一整体风格与光线基调","shots":[{"shot_type":"process|hero|outro","title":"短标题","camera_scale":"景别",'
            '"camera_movement":"运镜","visual_description_zh":"具体画面说明","director_intent_zh":"为什么这样拍",'
            '"photo_elements_zh":"","ai_elements_zh":"","narration_text":"","subtitle_text":"","overlay_badge_text":"",'
            '"keyframe_prompt":"","video_prompt":"","recipe":"动作库 id",'
            '"transition_in":"","keywords":[]}]}}',
            purpose="generate_storyboard",
        )
        shots = [s.model_dump() for s in out.shots][:count]
        if len(shots) == count:
            used_llm = True
        else:
            shots = _mock_storyboard(brief, concept, count, recipes, plan)
        set_zh = (out.set_zh or "").strip() or default_set
    else:
        shots = _mock_storyboard(brief, concept, count, recipes, plan)
        set_zh = (concept.style_bible or {}).get("set") or default_set
    for s, role in zip(shots, roles):
        s["shot_type"] = role
    if plan:
        for shot, recipe in zip(shots, plan):
            shot_recipes.bind(shot, recipe)
            if not has_photo:
                shot["ref_mode"] = "none"
        _apply_drink_frames(shots, brief, preserve_custom=used_llm)
    else:
        requested = [s.get("recipe") for s in shots]
        shot_recipes.apply(shots, recipes)
        for s, old_recipe in zip(shots, requested):
            recipe = shot_recipes.get(s.get("recipe"))
            if recipe and recipe.id != old_recipe:
                s.update(title=recipe.name, visual_description_zh=recipe.frame, keyframe_prompt=recipe.frame,
                         video_prompt=recipe.motion, director_intent_zh=recipe.job)
    short = drink and shot_recipes.allows_short_opening(shots[0].get("recipe"), 0, shots[0].get("ref_mode", "product"))
    lengths = templates.shot_durations(total_hint, roles, short)
    for i, s in enumerate(shots):
        s["duration_sec"] = lengths[i]
        raw_line = s.get("narration_text") or s.get("subtitle_text") or ""
        limit = 8 if i == 0 and short else min(NARRATION_LIMIT, target + 8)
        unified_line = "" if sound_only else _checked_storyboard_line(raw_line, fallback_lines[s["shot_type"]], brief, limit)
        s["narration_text"] = s["subtitle_text"] = unified_line
        if not sound_only:
            s["overlay_badge_text"] = ""
        if s["shot_type"] not in ("process", "hero", "outro"):
            s["shot_type"] = "process"
        if not has_photo:
            s["ref_mode"] = "none"
        elif not drink and s["shot_type"] in ("hero", "outro"):
            s["ref_mode"] = "product"
        if s.get("transition_in") not in STORY_TRANSITIONS:
            s["transition_in"] = "fade" if s.get("transition_in") else ""
        if drink:
            prev_rec = shots[i - 1].get("recipe", "") if i else ""
            s["transition_in"] = templates.drink_transition(i, s["shot_type"], prev_rec)
        if s["shot_type"] in ("hero", "outro"):
            # the finished product must look like the photo: no stirring/mixing in the money shots
            if _ALTERS_PRODUCT_RE.search(s.get("primary_action") or ""):
                s["primary_action"] = "光线在杯身上缓缓流动，成品轻轻反光" if s["shot_type"] == "hero" else "镜头缓慢拉远，桌面与窗边环境逐渐露出"
            if _ALTERS_PRODUCT_RE.search(s.get("end_state") or ""):
                s["end_state"] = "成品完整居中，外观与商家照片一致" if s["shot_type"] == "hero" else "成品位于画面下半部，上方留出干净背景"
    _dedupe_price_line(shots, brief)
    for s in shots:
        sub = s.get("subtitle_text") or ""
        s["keywords"] = [k for k in (s.get("keywords") or []) if isinstance(k, str) and k and k in sub][:2]
    if sound_only:
        _apply_sound_only(shots, brief)
    return shots, set_zh


def _apply_drink_frames(shots: list[dict], brief, *, preserve_custom: bool = False) -> None:
    for shot in shots:
        recipe = shot_recipes.get(shot.get("recipe"))
        if not recipe:
            continue
        ingredient = ""
        if recipe.id in ("fruit_splash", "fresh_prep"):
            ingredient = shot_recipes.fruit_detail(brief)
        elif recipe.id == "powder_fall":
            ingredient = shot_recipes.powder_detail(brief)
        elif recipe.id == "ingredient_macro":
            ingredient = "、".join(brief.ingredients or [])
        elif recipe.id == "pour_layer":
            parts = [p for p in (brief.name, "、".join((brief.ingredients or [])[:2])) if p]
            ingredient = "（" + "，".join(parts) + "）" if parts else ""
        default_frame = recipe.frame + (f"。可见原料或饮品特征：{ingredient}" if ingredient else "")
        if preserve_custom and recipe is not shot_recipes.BREW_EXTRACT:
            vis = (shot.get("visual_description_zh") or "").strip()
            kp = (shot.get("keyframe_prompt") or "").strip()
            vp = (shot.get("video_prompt") or "").strip()
            shot.update(
                title=(shot.get("title") or "").strip() or recipe.name,
                visual_description_zh=vis if len(vis) >= 12 else default_frame,
                keyframe_prompt=kp if len(kp) >= 12 else default_frame,
                video_prompt=vp if len(vp) >= 12 else recipe.motion,
                director_intent_zh=(shot.get("director_intent_zh") or "").strip() or recipe.job,
                photo_elements_zh="杯形、饮品颜色和可见细节来自商品照片" if shot["ref_mode"] == "product" else "",
                ai_elements_zh=(shot.get("ai_elements_zh") or "").strip() or ("全新商业视角与咖啡馆布景" if shot["ref_mode"] == "product" else recipe.name),
            )
        else:
            shot.update(title=recipe.name, visual_description_zh=default_frame, keyframe_prompt=default_frame, video_prompt=recipe.motion,
                        director_intent_zh=recipe.job,
                        photo_elements_zh="杯形、饮品颜色和可见细节来自商品照片" if shot["ref_mode"] == "product" else "",
                        ai_elements_zh="全新商业视角与咖啡馆布景" if shot["ref_mode"] == "product" else recipe.name)


def sound_only_badge(brief, index: int, current: str = "") -> str:
    price = price_number(brief.price_text)
    if current and ((price and current == f"¥{price}") or 3 <= len(current) <= 5) and not (
        fact_issues(current, brief.price_text, brief.promo_text) or find_extreme_words(current)
    ):
        return current
    points = [point.strip() for point in (brief.selling_points or []) if 3 <= len(point.strip()) <= 5
              and not fact_issues(point, brief.price_text, brief.promo_text) and not find_extreme_words(point)]
    if price:
        points.append(f"¥{price}")
    return points[index % len(points)] if points else ""


def _apply_sound_only(shots: list[dict], brief) -> None:
    for i, shot in enumerate(shots):
        shot.update(narration_text="", subtitle_text="", keywords=[], overlay_badge_text=(
            "" if shot["shot_type"] == "outro" else sound_only_badge(brief, i, shot.get("overlay_badge_text", ""))
        ))


_CN_DIGITS = "零一二三四五六七八九"


def _cn_int(n: int) -> list[str]:
    """Spoken Chinese forms of 0-999 (e.g. 22 -> 二十二, 12 -> 十二/一十二, 2 -> 二/两)."""
    if n < 10:
        return [_CN_DIGITS[n]] + (["两"] if n == 2 else [])
    if n < 100:
        t, o = divmod(n, 10)
        tail = _CN_DIGITS[o] if o else ""
        return [f"{_CN_DIGITS[t]}十{tail}"] + ([f"十{tail}"] if t == 1 else [])
    if n < 1000:
        h, r = divmod(n, 100)
        if r == 0:
            rest = [""]
        elif r < 10:
            rest = [f"零{_CN_DIGITS[r]}"]
        else:
            rest = [f"{_CN_DIGITS[r // 10]}十{_CN_DIGITS[r % 10] if r % 10 else ''}"]
        return [f"{c}百{x}" for c in ([_CN_DIGITS[h]] + (["两"] if h == 2 else [])) for x in rest]
    return []


def _digit_price(text: str, brief) -> str:
    num = price_number(getattr(brief, "price_text", "") or "")
    if not text or not num or not num.isdigit():
        return text
    for cn in sorted(_cn_int(int(num)), key=len, reverse=True):
        text = re.sub(f"{cn}(?=[块元])", num, text)
    return text


def _checked_storyboard_line(text: str, fallback: str, brief, limit: int) -> str:
    for candidate in (text, fallback):
        line = _digit_price(_remove_unconfirmed_demo_shop(candidate, brief), brief).strip()
        if line and not fact_issues(line, brief.price_text, brief.promo_text) and not find_extreme_words(line):
            return clip_text(line, limit)
    return "欢迎到店看看"


def _mentions_offer(text: str, brief) -> bool:
    num = price_number(getattr(brief, "price_text", "") or "")
    promo = (getattr(brief, "promo_text", "") or "").strip()
    return bool((num and num in text) or (promo and promo[-4:] in text))


def _dedupe_price_line(shots: list[dict], brief) -> None:
    """The outro card always shows price + promo. If the price was already spoken earlier, the outro line
    becomes a call-to-action instead of a third repetition of the same offer."""
    if len(shots) < 2:
        return
    last = shots[-1]
    if not _mentions_offer(last.get("narration_text") or "", brief):
        return
    if not any(_mentions_offer(s.get("narration_text") or "", brief) for s in shots[:-1]):
        return
    lim = NARRATION_LIMIT
    shop = (getattr(brief, "shop_name", "") or "").strip()
    invite = f"路过{shop}，进来坐坐" if shop else "下午路过，进来坐坐"
    line = invite if len(invite) <= lim else "下午路过，进来坐坐"
    last["narration_text"] = last["subtitle_text"] = line
    last["overlay_badge_text"] = ""


def _mock_storyboard(brief, concept, shot_count: int, recipes: list[shot_recipes.Recipe],
                     plan: list[shot_recipes.Recipe]) -> list[dict]:
    base = _mock_storyboard_base(brief, concept)
    if shot_count <= 4:
        shots = [*base[:shot_count - 2], *base[-2:]]
    else:
        extras = ["hand_pickup", "ingredient_macro", "macro_push", "light_sweep"][:shot_count - 4]
        shots = [base[0], *[dict(base[1], recipe=id) for id in extras], base[1], *base[-2:]]
    if plan:
        opening_line = {"ice_drop": "冰块一落，叮", "fruit_splash": "鲜果入杯啦"}.get(plan[0].id)
        if opening_line:
            shots[0]["narration_text"] = opening_line
        return shots
    shot_recipes.apply(shots, recipes)
    for shot in shots:
        recipe = shot_recipes.get(shot.get("recipe"))
        if recipe:
            shot.update(title=recipe.name, visual_description_zh=recipe.frame, keyframe_prompt=recipe.frame,
                        video_prompt=recipe.motion)
    return shots


def _mock_storyboard_base(brief, concept) -> list[dict]:
    name = brief.name or "新品"
    sp = brief.selling_points + ["口感顺滑", "值得一试"]
    ing = brief.ingredients or ["原料"]
    price_n = price_number(brief.price_text)
    promo = brief.promo_text
    vf = brief.visual_features or "the drink"
    pos = concept.style_bible.get("positive", "")
    light = concept.style_bible.get("lighting", "")
    return [
        {
            "shot_type": "process", "recipe": "ingredient_macro", "title": "原料与香气钩子", "duration_sec": 5, "camera_scale": "微距特写", "camera_movement": "缓慢平移",
            "visual_description_zh": f"明亮日光下，{'、'.join(ing[-2:])}散落在浅木桌面上的微距特写",
            "director_intent_zh": "开场先给原料特写，用季节感和质感留住前 3 秒",
            "photo_elements_zh": "", "ai_elements_zh": "原料、木桌、自然光均为 AI 补充",
            "narration_text": "一口桂花香，秋天就来了" if "桂花" in name else f"{sp[0]}，一闻就心动",
            "subtitle_text": "一口桂花香，秋天就来了" if "桂花" in name else f"{sp[0]}，一闻就心动",
            "overlay_badge_text": "秋季限定" if "桂花" in name else "新品上市",
            "keyframe_prompt": f"Macro close-up of {', '.join(ing)} scattered on a light wooden table, {light}, {pos}, vertical 9:16 food photography",
            "video_prompt": f"Slow push-in macro shot over {', '.join(ing)}, gentle floating dust in sunlight, {light}",
        },
        {
            "shot_type": "process", "recipe": "light_sweep", "title": "光影流动", "duration_sec": 5, "camera_scale": "中近景", "camera_movement": "固定机位",
            "visual_description_zh": "窗光缓缓扫过桌面与成品，商品保持静止",
            "director_intent_zh": "用光影表现成品质感",
            "photo_elements_zh": "商品外观参考你的照片", "ai_elements_zh": "窗光与树影为 AI 补充",
            "narration_text": f"{sp[1] if len(sp) > 1 else sp[0]}，层次分明",
            "subtitle_text": f"{sp[1] if len(sp) > 1 else sp[0]}，层次分明",
            "overlay_badge_text": "",
            "keyframe_prompt": f"The product on a clean table with window light and leaf shadows, {light}, {pos}, vertical 9:16",
            "video_prompt": shot_recipes.LIGHT_SWEEP.motion,
        },
        {
            "shot_type": "hero", "recipe": "orbit", "title": "成品高光", "duration_sec": 5, "camera_scale": "中近景", "camera_movement": "缓慢环绕",
            "visual_description_zh": f"{name}成品置于窗边浅木桌面，杯壁通透，自然光柔和勾边",
            "director_intent_zh": "成品必须和你的实物一模一样，所以用你的照片做参考",
            "photo_elements_zh": "杯子、饮品颜色、顶部装饰来自你的照片", "ai_elements_zh": "窗边、桌面与光线为 AI 补充",
            "narration_text": f"{name}，{price_n}元一杯" if price_n else f"这就是{name}",
            "subtitle_text": f"{name}，{price_n}元一杯" if price_n else f"这就是{name}",
            "overlay_badge_text": f"¥{price_n}" if price_n else "",
            "keyframe_prompt": f"The exact drink from the reference photo ({vf}) on a light wooden table by the window, {light}, {pos}, hero product shot, vertical 9:16",
            "video_prompt": f"Slow orbit around the drink, subtle light shimmer on the glass, condensation glistening, {light}",
        },
        {
            "shot_type": "outro", "recipe": "pull_back_outro", "title": "定格收尾", "duration_sec": 5, "camera_scale": "中景", "camera_movement": "缓慢拉远",
            "visual_description_zh": "温馨明亮的校园咖啡角，成品杯定格在画面下三分之一，上半部分留白放价格卡",
            "director_intent_zh": "留出干净的位置放价格和活动，让人记住怎么买",
            "photo_elements_zh": "成品杯来自你的照片", "ai_elements_zh": "咖啡角环境为 AI 补充",
            "narration_text": f"{promo}，约上室友来打卡" if promo else "约上室友来打卡吧",
            "subtitle_text": f"{promo}，约上室友来打卡" if promo else "约上室友来打卡吧",
            "overlay_badge_text": promo,
            "keyframe_prompt": f"Cozy bright campus cafe corner, the drink from the reference photo placed in the lower third, clean empty space in the upper half, {light}, {pos}, vertical 9:16",
            "video_prompt": f"Slow pull-back revealing a cozy cafe corner, gentle sunlight, calm ending, {light}",
        },
    ]


# ================================================================ prompts
_MULTIPLE_LIQUID_STREAMS = re.compile(r"(?:两|二|双|2)\s*(?:股|道|条|束|嘴|孔)|double[- ]spout|two\s+streams", re.IGNORECASE)


def keyframe_prompt(shot, style: dict, anchors: str = "") -> str:
    recipe = shot_recipes.get(getattr(shot, "recipe", ""))
    composition = _keyframe_composition(shot, recipe)
    if shot.ref_asset_id:
        return _edit_keyframe_prompt(shot, style, anchors, composition)
    keep = ""
    is_pour = bool(recipe and recipe.id == "pour_layer")
    if getattr(shot, "shot_type", "") not in ("hero", "outro") and (not recipe or recipe.ref_mode == "none"):
        if is_pour:
            keep = (
                f" Keep the glass style and liquid colors harmonious with the finished drink ({anchors.rstrip('。')})."
                if anchors.strip() else ""
            ) + " Focus on the dynamic mid-pour moment as the colored top liquid cascades over ice cubes into cold milk, forming fresh marbled clouds."
        elif recipe and recipe.id in shot_recipes.PARTIAL_DRINKS:
            keep = " 只拍正在制作的局部和配方指定的原料，使用普通透明制作用杯，避免完整成品、杯盖、吸管或商标。"
        else:
            keep = " Do not show the finished drink cup/package; focus purely on the authentic craft, fresh ingredients, and sunlit café bar atmosphere."
    set_line = f" Overall café mood and lighting continuity: {style['set']}." if style.get("set") else ""
    outro = (
        " Composition: product in the lower half of the frame, upper 45% is clean bright uncluttered background."
        if getattr(shot, "shot_type", "") == "outro" else ""
    )
    details = f"画面素材：{shot.visual_description_zh}。\n{shot.keyframe_prompt}."
    if recipe and recipe.liquid_path and _MULTIPLE_LIQUID_STREAMS.search(details):
        details = ""
    return (
        f"{composition}\n{details}"
        f" Lighting: {style.get('lighting', '')}. Look: {style.get('camera', '')}.{set_line}{outro}"
        f"{keep} Vertical 9:16 commercial food photography, crisp natural daylight, shallow depth of field. Clean image without any text, letters, logo or watermark."
    )


def _keyframe_composition(shot, recipe: shot_recipes.Recipe | None) -> str:
    frame = recipe.frame if recipe else "主体清晰，构图符合画面说明"
    if recipe and recipe.crop and shot.ref_asset_id:
        frame = _product_crop_instruction(recipe)
    directions = f"景别：{shot.camera_scale or '近景'}。"
    if recipe:
        directions += f"机位：{recipe.angle}。"
    directions += f"首帧构图：{frame.rstrip('。')}。"
    if recipe and recipe.id in shot_recipes.HAND_SHOTS:
        directions += "首帧必须可见一只自然的手与商品接触，手和商品的相对姿态按首帧构图。"
    if recipe and recipe.liquid_path:
        directions += recipe.liquid_path.instruction + "以上液流规则优先于后续场景说明。"
    return directions + "使用上述机位、景别与动作瞬间，后文仅补充原料、布景与光线。"


def _product_keyframe_lock(style: dict, anchors: str) -> str:
    lines = [
        "以图1这杯/件商家实拍商品作为唯一商品外观标准：严格沿用同一容器的形状、材质与细节，保持完全一致的液体或主体颜色、层次顺序、冰块和可见装饰，商品本体不变形不改变比例。",
        "画面只展示一份主商品。若原图有多份同款，只选前景最清晰的那一份作为参照。",
        "重要：只锁定商品本体，请主动更换全新的商业广告拍摄机位、景深与咖啡馆/小店环境构图（不要照搬图1原有的窗框、椅子或桌面杂物布局），让不同镜头有明显的空间层次变化。",
        f"光线基调：{style.get('lighting') or '通透自然的午后窗光'}。",
    ]
    if style.get("set"):
        lines.append(f"场景风格参考：{style['set'].rstrip('。')}。")
    if anchors.strip():
        lines.append(f"已确认的外观要点：{anchors.strip().rstrip('。')}。与文字备注有冲突时以图1为准。")
    return "\n".join(lines)


def _product_crop_instruction(recipe: shot_recipes.Recipe) -> str:
    line = f"按指定构图裁切原商品，只让对应部位入画，画面外的部分保持原样。{recipe.frame}。"
    if recipe.id in shot_recipes.DRINK_HOOKS:
        subject = "一块同款冰" if recipe.id == "ice_drop" else "一片对应鲜果"
        line += f"只把即将落下的{subject}放在液面上方，保留杯内其余原有细节和饮品本色。"
    return line


def _edit_keyframe_prompt(shot, style: dict, anchors: str, composition: str) -> str:
    """Keep the photographed product identity while actively refreshing framing, camera angle, and set."""
    lines = [
        f"以图1中的商品本体为核心重新拍摄商业短片首帧。{composition}",
        _product_keyframe_lock(style, anchors),
        f"本镜具体画面：{shot.visual_description_zh.rstrip('。')}。",
    ]
    if getattr(shot, "shot_type", "") == "outro":
        lines.append("完整商品位于画面下半部，上方约 45% 保持干净留白，供叠加价格信息卡。")
    if shot.keyframe_prompt and shot.keyframe_prompt.strip() != shot.visual_description_zh.strip():
        lines.append(f"- 补充画面细节：{shot.keyframe_prompt.strip().rstrip('.')}")
    lines.append("竖构图 9:16，高端商业饮品/美食摄影质感，景深自然。画面里绝对没有任何文字、字母、Logo 和水印。")
    return "\n".join(lines)


def compact_product_keyframe_prompt(shot, style: dict, anchors: str = "") -> str:
    recipe = shot_recipes.get(getattr(shot, "recipe", ""))
    frame = _keyframe_composition(shot, recipe)
    return f"{frame}\n{_product_keyframe_lock(style, anchors)}\n竖构图 9:16。画面里没有文字、Logo 或水印。"


def video_prompt(shot, style: dict, anchors: str = "", feedback: str = "", *, generated_seconds: int,
                 generate_audio: bool = False) -> str:
    """Seedance prompt following the official structure: subject -> timed beats -> light -> locks.

    One dominant action and one camera move; describe the visible consequence of the action;
    no empty adjectives; constraints phrased positively (Seedance 1.x ignores negative prompts).
    """
    d = round(shot.timeline_duration, 2)
    t1 = round(d * 0.6, 2)
    product = getattr(shot, "ref_mode", "product") == "product" and bool(shot.ref_asset_id)
    r = shot_recipes.get(getattr(shot, "recipe", ""))
    splash = bool(r and r.id in shot_recipes.DRINK_HOOKS)
    liquid_path = r.liquid_path if r else None
    action = (r.action if liquid_path else getattr(shot, "primary_action", "") or shot.visual_description_zh).rstrip("。")
    end_state = (r.end_state if liquid_path else getattr(shot, "end_state", "") or "").rstrip("。")
    lines = [
        ("为图片1中的商品生成视频，商品外观以图片1为准。" + (f"外观要点：{anchors.rstrip('。')}。" if anchors else "")) if product
        else "根据首帧画面生成视频。",
        f"{generated_seconds}秒竖屏，{shot.camera_scale or '近景'}。",
        f"0-{t1}秒：{action}；镜头{shot.camera_movement or '缓慢推近'}。",
        f"{t1}-{d}秒：动作自然收势，镜头保持平稳" + (f"，结束画面：{end_state}。" if end_state else "。"),
        f"光线：{style.get('lighting', '自然光')}。",
    ]
    if generated_seconds > d:
        lines.append(f"{d}-{generated_seconds}秒：延续结束画面，保持同一主体与运镜，不引入新动作。")
    if style.get("set"):
        lines.append(f"布景与道具：{style['set'].rstrip('。')}，全程不变。")
    if getattr(shot, "shot_type", "") == "outro":
        lines.append("商品始终位于画面下半部，上方留出干净背景。")
    if product:
        # Only lock the liquid when the action doesn't move it; otherwise the prompt contradicts itself.
        if splash:
            lines.append("商品锁定：微距始终只拍同一杯饮品的杯沿内侧液面。只有落下的冰块或果片和液面的局部飞溅、涟漪在动。玻璃杯、液体颜色和原有分层始终一致。")
        elif _LIQUID_CHANGE_RE.search(f"{action}{end_state}"):
            lines.append("商品锁定：容器的轮廓、形状和装饰全程保持一致，不变形、不漂移、不出现重影；液体只按上面的动作变化。")
        else:
            lines.append("商品锁定：商品全程保持相同的轮廓、形状、颜色层次和装饰，不变形、不漂移、不出现重影。")
    if r:
        # Combine recipe-tested physics with any custom LLM motion details so videos stay both dynamic and reliable.
        custom_vp = (shot.video_prompt or "").strip()
        if liquid_path and _MULTIPLE_LIQUID_STREAMS.search(custom_vp):
            custom_vp = ""
        if custom_vp and custom_vp != r.motion.strip() and (not product or r.id in shot_recipes.CRAFT_HOOKS):
            motion = f"{r.motion.rstrip('。')}。细节补充：{custom_vp.rstrip('。')}"
        else:
            motion = r.motion
        lines.append(f"运动要求：{motion.rstrip('。')}。")
        if r.camera != "固定机位":
            lines.append(f"镜头的{r.camera}要清楚可见，画面保持流畅自然动态，不要做成静止画面。")
    if feedback.strip():
        # re-take requested by the merchant or by video QC; must win over the recipe defaults
        lines.append(f"本次重拍的修改意见（优先满足）：{feedback.strip().rstrip('。')}。")
    if liquid_path:
        lines.append(f"全程保持物理连贯，以下规则优先：{liquid_path.instruction}")
    lines.append("画面干净，没有任何文字、字幕、Logo 和水印。")
    if shot.video_prompt and not r:
        lines.append(f"Motion reference: {shot.video_prompt.strip().rstrip('.')}.")
    if generate_audio and r and r.sfx_hint:
        lines.append(f"声音：只保留画面中同步发生的真实物理声响（{r.sfx_hint}）。不要背景音乐、人声或旁白。")
    return "\n".join(lines)


CHIP_MAP = {
    "画面更明亮自然": ("brighter, airy natural daylight, lifted shadows", "提亮了整体光线，改为更通透的自然日光"),
    "动作更缓慢丝滑": ("slower, smoother and more graceful motion", "放慢了运动速度，让动作更丝滑"),
    "特写拉近商品": ("tighter close-up framing on the product", "把镜头推得更近，商品占画面更大"),
    "背景更干净简约": ("cleaner, minimal background with fewer props", "简化了背景，减少杂物"),
    "色调更温暖": ("warmer color temperature, golden-hour tones", "整体色调调得更暖"),
}
_DETAIL_RE = re.compile(r"^突出(.{1,8})细节$")


def edit_chips(brief) -> list[str]:
    """Quick-edit chips tailored to the current product (no hard-coded product words)."""
    focus = [x for x in ((brief.ingredients or []) + (brief.selling_points or [])) if x and len(x) <= 6] if brief else []
    chips = ["画面更明亮自然", "特写拉近商品"]
    if focus:
        chips.append(f"突出{focus[0]}细节")
    chips += ["动作更缓慢丝滑", "背景更干净简约", "色调更温暖"]
    return chips


def _chip(c: str) -> tuple[str, str] | None:
    if c in CHIP_MAP:
        return CHIP_MAP[c]
    m = _DETAIL_RE.match(c)
    if m:
        return f"emphasize the {m.group(1)} in sharp, appetizing detail", f"加强了「{m.group(1)}」的细节与出镜"
    return None


class KeyframeRewriteOut(BaseModel):
    keyframe_prompt: str
    visual_description_zh: str
    change_summary_zh: str


async def rewrite_keyframe(shot, style: dict, feedback: str, chips: list[str]) -> tuple[str, str, str]:
    """Merchant feedback on a keyframe -> minimal edit of the still-image prompt (no blind re-rolls)."""
    if _use_real_llm():
        out = await llm_json(
            KeyframeRewriteOut,
            "你是商业摄影提示词优化助手。根据商家的中文修改意见，对首帧画面做最小必要修改：只改意见涉及的部分，其余保持。" + FACT_RULES,
            f"镜头：{shot.title}\n原画面说明：{shot.visual_description_zh}\n原英文首帧提示词：{shot.keyframe_prompt}\n"
            f"Style Bible：{json.dumps(style, ensure_ascii=False)}\n快捷指令：{'、'.join(chips) or '无'}\n商家意见：{feedback or '无'}\n"
            '输出 JSON：{"keyframe_prompt":"修改后的英文首帧提示词","visual_description_zh":"修改后的中文画面说明",'
            '"change_summary_zh":"一两句大白话告诉老板这次改了什么"}',
            purpose="rewrite_keyframe",
        )
        return out.keyframe_prompt, out.visual_description_zh, out.change_summary_zh
    add_en, add_zh = [], []
    for c in chips:
        hit = _chip(c)
        if hit:
            add_en.append(hit[0])
            add_zh.append(hit[1])
    desc = shot.visual_description_zh
    if feedback:
        add_en.append(f"merchant request: {feedback}")
        add_zh.append(f"按你的意见「{feedback}」调整了画面")
        desc = f"{desc}（调整：{feedback}）"
    return shot.keyframe_prompt + (". " + ", ".join(add_en) if add_en else ""), desc, "；".join(add_zh) or "保持原设计重画一张"


async def rewrite_video_prompt(shot, style: dict, feedback: str, chips: list[str]) -> tuple[str, str]:
    if _use_real_llm():
        out = await llm_json(
            RewriteOut,
            "你是视频提示词优化助手。根据商家的中文修改意见，对原英文视频提示词做最小必要修改。" + FACT_RULES,
            f"镜头：{shot.title}｜{shot.visual_description_zh}\n原提示词：{shot.video_prompt}\n"
            f"Style Bible：{json.dumps(style, ensure_ascii=False)}\n快捷指令：{'、'.join(chips) or '无'}\n商家意见：{feedback or '无'}\n"
            '输出 JSON：{"video_prompt":"修改后的英文提示词","change_summary_zh":"用一两句大白话告诉老板这次改了什么"}',
            purpose="rewrite_video_prompt",
        )
        return out.video_prompt, out.change_summary_zh
    add_en, add_zh = [], []
    for c in chips:
        hit = _chip(c)
        if hit:
            add_en.append(hit[0])
            add_zh.append(hit[1])
    if feedback:
        add_en.append(f"user request: {feedback}")
        add_zh.append(f"按你的意见「{feedback}」调整了画面")
    new_prompt = shot.video_prompt + (". " + ", ".join(add_en) if add_en else "")
    summary = "；".join(add_zh) or "保持原设计重新生成一版"
    return new_prompt, summary
