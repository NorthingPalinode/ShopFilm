"""AI Orchestrator: analyze -> concepts -> storyboard -> prompt rewrite, plus fact/compliance rules.

Real calls go through Ark (settings.llm_provider == "ark"); otherwise deterministic templates (mock).
Hard rules (price/promo provenance, char limits, fact checks) are enforced in code for both.
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path

from pydantic import BaseModel, Field

from ..config import SEED_DIR
from . import shot_recipes, templates
from .providers import get_llm_profile
from .providers.llm import llm_json

DEMO = json.loads((SEED_DIR / "demo_product.json").read_text(encoding="utf-8"))

# ================================================================ rules
CHARS_PER_SEC = 4.0


def char_limit(duration_sec: int | float) -> int:
    return max(4, math.floor(CHARS_PER_SEC * (float(duration_sec) - 0.5)))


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
    "不得使用广告法极限词（最好/最佳/第一/顶级/极致/唯一/全网最低等）；画面提示词中禁止出现文字、字幕、Logo。"
)

KAIKOU_SPOKEN_RULES = (
    "【口播去AI味规则（参考开口Kaikou）】口播旁白必须像小店老板自然聊天一样说人话："
    "句子说完整、多用常见双字词、长短句穿插、口语轻松自然；"
    "严禁出现“甄选/臻享/匠心巨献/为您呈现/开启味蕾之旅/沉浸式体验”等书面硬广 AI 腔，成语俗语点到为止。"
)

# Each shot is generated independently, so the storyboard itself must not ask the product to change state
# and then change back (e.g. "stirred until uniform" followed by a layered hero shot).
STORY_CONTINUITY_RULES = (
    "【连贯性规则】各镜头是分别生成再拼接的，必须像同一个场景里连续拍下来："
    "1. 成品镜头（hero/outro 以及出现成品的过程镜头）展示的都是与商家照片一致的完整成品；"
    "全片不要安排把成品搅匀、混合、喝掉、倒出等会改变成品外观的动作。"
    "过程镜头可以拍：原料特写、注入/倒入形成成品、撒装饰、放冰块、插吸管、手拿起杯子、杯壁水珠、环境氛围。"
    "2. 景别要有变化：至少一个中景交代桌面和环境，至少一个特写拍细节，不要每镜都是同一只杯子的特写。"
    "3. 收尾镜头的成品放在画面下半部，上方留出干净背景（会叠加店名价格字卡）。"
)
STORY_TRANSITIONS = ("fade", "zoomin", "smoothleft", "fadewhite")
# Actions that alter the finished product's look; hero/outro must never contain them.
_ALTERS_PRODUCT_RE = re.compile(r"搅|混合|交融|融合|调匀|均匀|喝|倒出|吸一口|化开")
# Actions where the liquid itself moves/forms, so "keep the layers fixed" would contradict the action.
_LIQUID_CHANGE_RE = re.compile(r"搅|混合|交融|融合|调匀|均匀|注入|倒入|倒进|淋|浇|冲入|溶|化开|形成")


# ================================================================ analyze
async def analyze(raw_prompt: str, images: list[Path]) -> tuple[dict, dict]:
    """Returns (fields, field_sources). Price/promo come ONLY from raw_prompt."""
    if _use_real_llm():
        out = await llm_json(
            AnalyzeOut,
            "你是小店商品资料整理助手。结合商家上传的商品图片和一句话需求，提取结构化商品资料。只输出 JSON。",
            f"商家一句话需求：{raw_prompt}\n"
            "请输出 JSON：{\"shop_name\":店名(没有则空),\"name\":商品名,\"category\":品类,"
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
    fields["price_text"] = extract_price(raw_prompt)
    fields["promo_text"] = extract_promo(raw_prompt)
    sources = {
        "name": "user_text" if fields["name"] and fields["name"] in raw_prompt else ("image" if images else "inferred"),
        "category": "inferred",
        "shop_name": "user_text" if fields.get("shop_name") and fields["shop_name"] in raw_prompt else "inferred",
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
async def generate_concepts(brief, platform: str, refine: str = "", previous: list | None = None, campaign_goal: str = "") -> list[dict]:
    facts = json.dumps(brief_dict(brief), ensure_ascii=False)
    if _use_real_llm():
        prev = ""
        if refine and previous:
            prev = "上一轮方案：" + "；".join(c.title for c in previous) + f"\n商家微调要求：{refine}\n"
        out = await llm_json(
            ConceptsOut,
            "你是服务小店的商业短视频导演。为商家生成 3 个差异化的竖屏短视频创意方向，第 1 个为推荐方案。" + FACT_RULES,
            f"锁定商品事实：{facts}\n发布平台：{platform}\n宣传目标：{campaign_goal}\n{prev}"
            "要求：总时长 20 秒、4 个镜头、明亮自然光商业摄影美学。输出 JSON："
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
    if not any(c["is_recommended"] for c in concepts):
        concepts[0]["is_recommended"] = True
    return concepts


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
            "script_summary": f"原料香气 → 液体融合 → 成品亮相 → 价格与{promo or '新品'}收尾",
            "duration_sec": 20,
            "style_bible": {"palette": ["#F3E6D3", "#C98B3A", "#4A3222"], "lighting": "bright natural window light, soft warm sunlight, gentle shadows",
                            "camera": "commercial food photography, shallow depth of field, slow dolly", "mood": "温暖、治愈",
                            "pace": "舒缓", "positive": "clean, airy, premium, appetizing", "negative": "text, logo, watermark, distorted cup, dark, cluttered"},
            "audio_tone": "温柔女声 + 暖秋咖啡馆轻音乐",
            "director_rationale": f"{plat}用户喜欢有季节感、干净明亮的画面；先讲香气再给价格，既种草又不像硬广。",
        },
        {
            "title": "食欲特写", "tag": "产品种草", "is_recommended": False,
            "theme": f"近景与流体动态，放大{name}的口感层次",
            "hook": "开场 3 秒：液体倒入的慢动作特写，抓住停留",
            "script_summary": "倒入慢动作 → 分层纹理 → 成品旋转 → 价格收尾",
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
            "script_summary": f"校园咖啡角 → 制作过程 → 成品与朋友分享 → {promo or '新品'}邀请到店",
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
async def generate_template_storyboard(brief, concept, template: dict, count: int, has_photo: bool, max_duration: int) -> tuple[list[dict], str]:
    plan = templates.plan(template, brief, count, has_photo)
    total = templates.duration_for(count, max_duration)
    length, extra = divmod(total, count)
    durations = [length + int(i < extra) for i in range(count)]
    name = brief.name or "这款新品"
    offer = "，".join(value for value in (brief.price_text, brief.promo_text) if value)
    defaults = ([name + "上新了"] + ["近看更有细节"] * (count - 3)
                + [offer or f"{name}今天开卖", "路过小店，进来坐坐"])
    lines = defaults
    if _use_real_llm():
        outline = "\n".join(
            f"第{i + 1}镜：{recipe.name}，上限 {char_limit(durations[i])} 字"
            for i, (_, recipe) in enumerate(plan)
        )
        result = await llm_json(
            TemplateScriptOut,
            "为抖音和小红书共用的竖屏片写逐镜口播。按给定顺序只写口播，不修改动作。"
            "价格与优惠只在倒数第二镜提一次，结尾邀请到店。" + FACT_RULES,
            f"商品事实：{json.dumps(brief_dict(brief), ensure_ascii=False)}\n需求：{concept.script_summary}\n"
            f"{outline}\n输出 JSON 对象 lines，含 {count} 条逐镜口播。",
            purpose="template_narration",
        )
        if len(result.lines) == count:
            lines = result.lines
    style = concept.style_bible or {}
    set_zh = "统一场景与道具，保持原有商品外观"
    shots = []
    for i, (role, recipe) in enumerate(plan):
        duration = durations[i]
        line = clip_text(lines[i], char_limit(duration))
        if not line or fact_issues(line, brief.price_text, brief.promo_text) or find_extreme_words(line):
            line = clip_text(defaults[i], char_limit(duration))
            if fact_issues(line, brief.price_text, brief.promo_text) or find_extreme_words(line):
                line = "欢迎到店看看"
        ref_mode = recipe.ref_mode if has_photo else "none"
        shot = ShotOut(
            shot_type=role, title=recipe.name, duration_sec=duration,
            camera_scale=recipe.scale, camera_movement=recipe.camera, recipe=recipe.id,
            visual_description_zh=recipe.frame, director_intent_zh=f"沿用模板的「{recipe.name}」镜头。",
            photo_elements_zh="商品外观以参考照片为准" if ref_mode == "product" else "",
            narration_text=line, subtitle_text=line,
            keyframe_prompt=f"{style.get('lighting', '')}. {recipe.frame}",
            video_prompt=recipe.motion, ref_mode=ref_mode, primary_action=recipe.action, end_state=recipe.end_state,
            transition_in="fade" if i else "", keywords=[word for word in (brief.name, brief.price_text) if word and word in line],
        )
        shots.append(shot.model_dump())
    return shots, set_zh


async def generate_storyboard(brief, concept, shot_count: int = 4, has_photo: bool = True, max_duration: int = 30) -> tuple[list[dict], str]:
    count = max(2, min(8, int(shot_count or 4)))
    recipes = shot_recipes.recipes_for(brief, has_photo)
    total_hint = templates.duration_for(count, max_duration)
    per_shot, extra = divmod(total_hint, count)
    facts = json.dumps(brief_dict(brief), ensure_ascii=False)
    style = json.dumps(concept.style_bible, ensure_ascii=False)
    if _use_real_llm():
        out = await llm_json(
            StoryboardOut,
            f"你是商业短视频分镜导演，为抖音和小红书共用的一条竖屏短片，把创意拆成正好 {count} 个镜头（每镜约 {per_shot} 秒，总时长控制在 15–30 秒，目标约 {total_hint} 秒）。"
            + (
                f"第 {count - 1} 镜为成品高光(hero)，第 {count} 镜为收尾(outro)，前 {count - 2} 镜为过程镜头(process)。"
                if count >= 3
                else "第 1 镜为成品高光(hero)，第 2 镜为收尾(outro)。"
            )
            + "第 1 镜是钩子：画面 2 秒内就要出现最抓眼的原料或商品细节；第 1 镜口播不要用“看看这杯/今天给大家推荐”这类平淡开头，"
            "用一句具体的感官细节或反差开场。每个镜头只做一件事、只用一个运镜。"
            + STORY_CONTINUITY_RULES
            + FACT_RULES
            + KAIKOU_SPOKEN_RULES,
            f"锁定商品事实：{facts}\n创意：{concept.title}｜{concept.theme}｜钩子：{concept.hook}｜脚本：{concept.script_summary}\n"
            f"Style Bible：{style}\n"
            f"严格输出 {count} 个镜头。每个镜头 narration_text（口播）与 subtitle_text（字幕）必须完全一模一样，且不超过 {char_limit(per_shot)} 个汉字；"
            "价格与优惠在全片口播里只说一次（放在成品高光镜头），且与锁定事实一致，价格用阿拉伯数字写（如“22元”）；收尾镜头会自动叠加带价格和优惠的字卡，"
            "所以收尾口播不要再报价格/优惠，改成一句行动号召（如“下午路过，进来坐坐”）。"
            "set_zh 写全片统一的布景与道具（一句中文：桌面材质、杯垫、吸管样式、背景），每个镜头的画面都必须沿用它。"
            "overlay_badge_text 为可选贴片短语（≤10字），价格贴片写成“¥数字”。"
            "photo_elements_zh 写画面中来自商家照片的元素，ai_elements_zh 写 AI 补充的场景元素。"
            "【镜头动作库】每个镜头必须从下面的动作库里选一个 recipe（填 id），镜头的景别、运镜和动作都由它决定，"
            "不要自己发明其他动作；visual_description_zh 和口播围绕所选动作来写。同一个 recipe 尽量不重复使用，"
            "第 1 镜优先选标注“适合开场”的；优先选没有“较难”标注的动作，“较难”的全片最多用 1 个。\n"
            f"{shot_recipes.menu_text(recipes)}\n"
            f"transition_in 从 {'/'.join(STORY_TRANSITIONS)} 中选（第 1 镜留空），keywords 为字幕中需要高亮的 1-2 个词（卖点或价格，必须原样出现在 subtitle_text 中）。"
            "keyframe_prompt 用英文描述首帧静态画面（不要堆砌 cinematic/high quality 这类空词），video_prompt 用英文描述运动；都不要出现任何文字/Logo。"
            "ref_mode=product 的镜头里，keyframe_prompt/video_prompt 提到成品时只写 the drink from the reference photo，"
            "不要自己描述成品的颜色、分层和装饰（外观以商家照片为准，自己描述容易和照片冲突）。输出 JSON："
            f'{{"set_zh":"统一布景与道具","shots":[{{"shot_type":"process|hero|outro","title":"短标题","duration_sec":{per_shot},"camera_scale":"景别",'
            '"camera_movement":"运镜","visual_description_zh":"画面说明","director_intent_zh":"为什么这样拍",'
            '"photo_elements_zh":"","ai_elements_zh":"","narration_text":"","subtitle_text":"","overlay_badge_text":"",'
            '"keyframe_prompt":"","video_prompt":"","recipe":"动作库 id",'
            '"transition_in":"","keywords":[]}]}}',
            purpose="generate_storyboard",
        )
        shots = [s.model_dump() for s in out.shots][:count]
        if len(shots) != count:
            shots = _mock_storyboard(brief, concept, count)
        set_zh = (out.set_zh or "").strip()
    else:
        shots = _mock_storyboard(brief, concept, count)
        set_zh = "浅色木质桌面，圆形米色石质杯垫，窗边自然光与少量绿植虚化背景"
    for s in shots:
        if s.get("shot_type") not in ("process", "hero", "outro"):
            s["shot_type"] = "process"
    shot_recipes.apply(shots, recipes)
    for i, s in enumerate(shots):
        s["duration_sec"] = max(3, min(5, per_shot + int(i < extra)))
        lim = char_limit(s["duration_sec"])
        unified_line = clip_text(s.get("narration_text") or s.get("subtitle_text") or "", lim)
        s["narration_text"] = unified_line
        s["subtitle_text"] = unified_line
        if s["shot_type"] not in ("process", "hero", "outro"):
            s["shot_type"] = "process"
        if s["shot_type"] in ("hero", "outro"):
            s["ref_mode"] = "product"
        s["ref_mode"] = s.get("ref_mode") if s.get("ref_mode") in ("product", "none") else "product"
        if s.get("transition_in") not in STORY_TRANSITIONS:
            s["transition_in"] = "fade" if s.get("transition_in") else ""
        if s["shot_type"] in ("hero", "outro"):
            # the finished product must look like the photo: no stirring/mixing in the money shots
            if _ALTERS_PRODUCT_RE.search(s.get("primary_action") or ""):
                s["primary_action"] = "光线在杯身上缓缓流动，成品轻轻反光" if s["shot_type"] == "hero" else "镜头缓慢拉远，桌面与窗边环境逐渐露出"
            if _ALTERS_PRODUCT_RE.search(s.get("end_state") or ""):
                s["end_state"] = "成品完整居中，外观与商家照片一致" if s["shot_type"] == "hero" else "成品位于画面下半部，上方留出干净背景"
        # "二十二块" -> "22块": the subtitle shows digits, keyword highlight and fact checks match the brief
        line = _digit_price(s["narration_text"], brief)
        s["narration_text"] = s["subtitle_text"] = line
    _dedupe_price_line(shots, brief)
    for s in shots:
        sub = s.get("subtitle_text") or ""
        s["keywords"] = [k for k in (s.get("keywords") or []) if isinstance(k, str) and k and k in sub][:2]
    return shots, set_zh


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
    lim = char_limit(last["duration_sec"])
    shop = (getattr(brief, "shop_name", "") or "").strip()
    line = next((c for c in (f"路过{shop}，进来坐坐", "下午路过，进来坐坐", "路过来一杯") if len(c) <= lim), "路过来一杯")
    last["narration_text"] = last["subtitle_text"] = line
    last["overlay_badge_text"] = ""


def _mock_storyboard(brief, concept, shot_count: int = 4) -> list[dict]:
    base = _mock_storyboard_base(brief, concept)
    extra = [
        {"ref_mode": "none", "primary_action": "桂花与原料轻轻撒落在木桌上，细小颗粒弹跳后静止", "end_state": "原料散落在阳光里的桌面上", "transition_in": ""},
        {"ref_mode": "product", "primary_action": "燕麦奶成股注入，表面泛起涟漪，分层缓缓形成", "end_state": "杯中分层清晰稳定", "transition_in": "fade"},
        {"ref_mode": "product", "primary_action": "杯壁的冷凝水珠在光里闪烁，镜头缓慢小幅环绕", "end_state": "成品居中，光线柔和勾边", "transition_in": "zoomin"},
        {"ref_mode": "product", "primary_action": "镜头缓慢拉远，露出温馨的店内一角", "end_state": "成品位于画面下三分之一，上方留白", "transition_in": "fade"},
    ]
    for s, e in zip(base, extra):
        s.update(e)
    name = brief.name or "新品"
    light = concept.style_bible.get("lighting", "")
    pos = concept.style_bible.get("positive", "")
    vf = brief.visual_features or "the drink"
    bonus_pool = [
        {
            "shot_type": "process", "title": "插入吸管", "duration_sec": 4, "camera_scale": "特写", "camera_movement": "固定机位",
            "visual_description_zh": f"一根吸管缓缓插入{name}，表面奶泡轻轻下陷又回弹",
            "director_intent_zh": "用插吸管的小动作增加互动感与入口前的期待",
            "photo_elements_zh": "杯身与饮品色泽参考你的照片", "ai_elements_zh": "插吸管动态为 AI 生成",
            "narration_text": "吸管一插，奶泡软软弹回来", "subtitle_text": "吸管一插，奶泡软软弹回来", "overlay_badge_text": "",
            "keyframe_prompt": f"Close-up of a straw about to enter the drink from the reference photo, {light}, {pos}, vertical 9:16",
            "video_prompt": f"A straw slowly slides into the foam, the foam dips and springs back, static camera, {light}",
            "ref_mode": "product", "primary_action": "吸管缓缓插入，奶泡轻轻下陷又回弹", "end_state": "吸管立在杯中，成品外观不变", "transition_in": "fade", "keywords": [],
        },
        {
            "shot_type": "process", "title": "阳光桌面氛围", "duration_sec": 4, "camera_scale": "中景", "camera_movement": "缓慢推近",
            "visual_description_zh": "自然光透过玻璃窗洒在浅木桌面上，光影斑驳，营造松弛的下午茶氛围",
            "director_intent_zh": "建立小店空间感，让观众产生想坐下来打卡的冲动",
            "photo_elements_zh": "", "ai_elements_zh": "窗边光影与桌角布置为 AI 补充",
            "narration_text": "午后阳光正好，坐下来歇一会", "subtitle_text": "午后阳光正好，来坐一会", "overlay_badge_text": "",
            "keyframe_prompt": f"Sunlit minimalist cafe wooden table by the window with soft leaf shadows, {light}, {pos}, vertical 9:16",
            "video_prompt": f"Slow push-in across warm window light on wooden cafe table, gentle leaf shadow sway, {light}",
            "ref_mode": "none", "primary_action": "窗边斑驳树影在桌面轻轻晃动", "end_state": "温暖干净的桌角画面", "transition_in": "fade", "keywords": [],
        },
        {
            "shot_type": "process", "title": "举杯打卡", "duration_sec": 4, "camera_scale": "中近景", "camera_movement": "缓慢推近",
            "visual_description_zh": f"手轻轻举起{name}迎向窗边自然光，透明杯身通透发光",
            "director_intent_zh": "模拟真实顾客打卡视角，增强代入感与出片欲",
            "photo_elements_zh": "成品杯外观锁定你的照片", "ai_elements_zh": "手部动作与逆光氛围为 AI 补充",
            "narration_text": "随手一拍，阳光下超有质感", "subtitle_text": "随手一拍，阳光下超通透", "overlay_badge_text": "",
            "keyframe_prompt": f"Hand gently holding up {vf} toward warm window sunlight, glowing layers, {light}, {pos}, vertical 9:16",
            "video_prompt": f"Gentle lift of the glass catching warm backlight, subtle sparkle, {light}",
            "ref_mode": "product", "primary_action": "手将杯子轻轻抬高，光透过杯身", "end_state": "逆光下分层晶莹剔透", "transition_in": "smoothleft", "keywords": [],
        },
        {
            "shot_type": "process", "title": "顶部装饰特写", "duration_sec": 3, "camera_scale": "微距特写", "camera_movement": "移焦",
            "visual_description_zh": f"微距聚焦{name}顶部的奶泡与点缀细节，质感绵密细腻",
            "director_intent_zh": "用顶部细腻质感做视觉过渡，强化新鲜现做印象",
            "photo_elements_zh": "顶部装饰参考你的照片", "ai_elements_zh": "浅景深柔焦背景为 AI 补充",
            "narration_text": "奶泡绵密，每一口都很细腻", "subtitle_text": "奶泡绵密，口感很细腻", "overlay_badge_text": "",
            "keyframe_prompt": f"Macro close-up of creamy foam top and garnish on {vf}, shallow depth of field, {light}, {pos}, vertical 9:16",
            "video_prompt": f"Subtle rack focus across creamy foam top and garnish, {light}",
            "ref_mode": "product", "primary_action": "焦点从杯沿缓缓移至顶部绵密奶泡", "end_state": "顶部细节清晰锐利", "transition_in": "fadewhite", "keywords": [],
        },
    ]
    count = max(2, min(8, int(shot_count or 4)))
    if count == 2:
        shots = [dict(base[2]), dict(base[3])]
        shots[0]["transition_in"] = ""
    elif count == 3:
        shots = [dict(base[0]), dict(base[2]), dict(base[3])]
    elif count == 4:
        shots = [dict(x) for x in base]
    else:
        extras = [dict(bonus_pool[i % len(bonus_pool)]) for i in range(count - 4)]
        shots = [dict(base[0]), dict(base[1]), *extras, dict(base[2]), dict(base[3])]
    per_shot = 5 if count <= 5 else (4 if count <= 7 else 3)
    for idx, s in enumerate(shots):
        s["duration_sec"] = per_shot
        if idx == 0:
            s["transition_in"] = ""
    price_n = price_number(brief.price_text)
    hero = next((s for s in shots if s["shot_type"] == "hero"), None)
    if price_n and hero:
        hero["keywords"] = [k for k in (f"{price_n}元",) if k in hero["subtitle_text"]]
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
            "shot_type": "process", "title": "原料与香气钩子", "duration_sec": 5, "camera_scale": "微距特写", "camera_movement": "缓慢推镜",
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
            "shot_type": "process", "title": "液体融合", "duration_sec": 5, "camera_scale": "近景", "camera_movement": "固定机位慢动作",
            "visual_description_zh": "顺滑的奶缓缓倒入咖啡中，形成柔和的分层纹理",
            "director_intent_zh": "用流体动态表现口感层次，是全片的食欲高潮",
            "photo_elements_zh": "杯型与分层颜色参考你的照片", "ai_elements_zh": "倒入动作为 AI 生成",
            "narration_text": f"{sp[1] if len(sp) > 1 else sp[0]}，层次分明",
            "subtitle_text": f"{sp[1] if len(sp) > 1 else sp[0]}，层次分明",
            "overlay_badge_text": "",
            "keyframe_prompt": f"Close-up of milk being poured into espresso in a clear glass, {vf}, creating soft layers, {light}, {pos}, vertical 9:16",
            "video_prompt": f"Slow-motion pour of oat milk into amber espresso, layers swirling and settling, static camera, {light}",
        },
        {
            "shot_type": "hero", "title": "成品高光", "duration_sec": 5, "camera_scale": "中近景", "camera_movement": "缓慢环绕",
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
            "shot_type": "outro", "title": "定格收尾", "duration_sec": 5, "camera_scale": "中景", "camera_movement": "缓慢拉远",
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
def keyframe_prompt(shot, style: dict, anchors: str = "") -> str:
    product = bool(shot.ref_asset_id)
    if product:
        return _edit_keyframe_prompt(shot, style)
    # The reference image is the single source of truth for the product's look. Text descriptions of the
    # product (ours or the LLM's) can be wrong, so they are labelled as notes that lose to the image.
    keep = (
        " The product must look exactly like the one in the reference image: same container, the same liquid colors"
        " in the same top-to-bottom order, the same ice, garnish and straw."
        + (f" Reference notes: {anchors}." if anchors else "")
        + " If any text here conflicts with the reference image, follow the reference image."
        if product else
        " Do not show the finished drink/package; focus on the ingredients and the scene described."
    )
    set_line = f" Set and props (identical in every shot): {style['set']}." if style.get("set") else ""
    outro = (
        " Composition: product in the lower half of the frame, upper 45% is clean uncluttered background."
        if getattr(shot, "shot_type", "") == "outro" else ""
    )
    # The Chinese description is what the merchant edits; it is authoritative for the scene.
    return (
        f"画面：{shot.visual_description_zh}（景别：{shot.camera_scale}）。\n"
        f"{shot.keyframe_prompt}. Shot size: {shot.camera_scale} (takes priority over the style look)."
        f" Lighting: {style.get('lighting', '')}. Look: {style.get('camera', '')}.{set_line}{outro}"
        f"{keep} Vertical 9:16 composition. Clean image without any text, letters, logo or watermark."
    )


def _edit_keyframe_prompt(shot, style: dict) -> str:
    """Product shots are made by *editing* the merchant photo, not by redrawing the product.

    Redrawing from a text description is what produced a different drink in every shot. An edit
    instruction keeps the real product and only changes framing, set and light. The product's look is
    deliberately not described in text here: any description can contradict the photo.
    """
    r = shot_recipes.get(getattr(shot, "recipe", ""))
    frame = r.frame if r else ""
    if getattr(shot, "shot_type", "") == "outro" and not frame:
        frame = "商品放在画面下半部，上方约 45% 是干净、少杂物的虚化背景"
    lines = [
        "以图1为基础进行编辑。图1中的商品是商家实拍的真实商品，必须原样保留：容器形状和比例、"
        "液体或主体的颜色及从上到下的层次、冰块、顶部装饰、吸管等全部与图1一致，不重新设计、不增减元素。",
        "只改变以下内容：",
        f"- 景别：{shot.camera_scale or '近景'}" + (f"；构图：{frame}" if frame else ""),
        f"- 画面：{shot.visual_description_zh.rstrip('。')}",
    ]
    if style.get("set"):
        lines.append(f"- 布景与道具：{style['set'].rstrip('。')}")
    if style.get("lighting"):
        lines.append(f"- 光线：{style['lighting']}")
    if shot.keyframe_prompt:
        lines.append(f"- 场景补充：{shot.keyframe_prompt.strip().rstrip('.')}")
    lines.append("竖构图 9:16，真实摄影质感，景深自然。画面里没有任何文字、字母、Logo 和水印。")
    return "\n".join(lines)


def video_prompt(shot, style: dict, anchors: str = "", feedback: str = "") -> str:
    """Seedance prompt following the official structure: subject -> timed beats -> light -> locks.

    One dominant action and one camera move; describe the visible consequence of the action;
    no empty adjectives; constraints phrased positively (Seedance 1.x ignores negative prompts).
    """
    d = int(shot.duration_sec or 5)
    t1 = max(1, round(d * 0.6))
    product = getattr(shot, "ref_mode", "product") == "product" and bool(shot.ref_asset_id)
    action = (getattr(shot, "primary_action", "") or shot.visual_description_zh).rstrip("。")
    end_state = (getattr(shot, "end_state", "") or "").rstrip("。")
    lines = [
        ("为图片1中的商品生成视频，商品外观以图片1为准。" + (f"外观要点：{anchors.rstrip('。')}。" if anchors else "")) if product
        else "根据首帧画面生成视频。",
        f"{d}秒竖屏，{shot.camera_scale or '近景'}。",
        f"0-{t1}秒：{action}；镜头{shot.camera_movement or '缓慢推近'}。",
        f"{t1}-{d}秒：动作自然收势，镜头保持平稳" + (f"，结束画面：{end_state}。" if end_state else "。"),
        f"光线：{style.get('lighting', '自然光')}。",
    ]
    if style.get("set"):
        lines.append(f"布景与道具：{style['set'].rstrip('。')}，全程不变。")
    if getattr(shot, "shot_type", "") == "outro":
        lines.append("商品始终位于画面下半部，上方留出干净背景。")
    if product:
        # Only lock the liquid when the action doesn't move it; otherwise the prompt contradicts itself.
        if _LIQUID_CHANGE_RE.search(f"{action}{end_state}"):
            lines.append("商品锁定：容器的轮廓、形状和装饰全程保持一致，不变形、不漂移、不出现重影；液体只按上面的动作变化。")
        else:
            lines.append("商品锁定：商品全程保持相同的轮廓、形状、颜色层次和装饰，不变形、不漂移、不出现重影。")
    r = shot_recipes.get(getattr(shot, "recipe", ""))
    if r:
        # recipe wording is concrete and tested; it replaces the LLM's free-form motion text
        lines.append(f"运动要求：{r.motion}。")
        if r.camera != "固定机位":
            lines.append(f"镜头的{r.camera}要清楚可见，不要做成静止画面。")
    if feedback.strip():
        # re-take requested by the merchant or by video QC; must win over the recipe defaults
        lines.append(f"本次重拍的修改意见（优先满足）：{feedback.strip().rstrip('。')}。")
    lines.append("画面干净，没有任何文字、字幕、Logo 和水印。")
    if shot.video_prompt and not r:
        lines.append(f"Motion reference: {shot.video_prompt.strip().rstrip('.')}.")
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
