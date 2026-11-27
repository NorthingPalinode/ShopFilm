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


class StoryboardOut(BaseModel):
    shots: list[ShotOut] = Field(min_length=3, max_length=5)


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
            "\"visual_features\":从图片中看到的外观特征(杯型/颜色分层/装饰)}。不要输出价格和优惠。",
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
async def generate_concepts(brief, platform: str, refine: str = "", previous: list | None = None) -> list[dict]:
    facts = json.dumps(brief_dict(brief), ensure_ascii=False)
    if _use_real_llm():
        prev = ""
        if refine and previous:
            prev = "上一轮方案：" + "；".join(c.title for c in previous) + f"\n商家微调要求：{refine}\n"
        out = await llm_json(
            ConceptsOut,
            "你是服务小店的商业短视频导演。为商家生成 3 个差异化的竖屏短视频创意方向，第 1 个为推荐方案。" + FACT_RULES,
            f"锁定商品事实：{facts}\n发布平台：{platform}\n{prev}"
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
async def generate_storyboard(brief, concept) -> list[dict]:
    facts = json.dumps(brief_dict(brief), ensure_ascii=False)
    style = json.dumps(concept.style_bible, ensure_ascii=False)
    if _use_real_llm():
        out = await llm_json(
            StoryboardOut,
            "你是商业短视频分镜导演，把创意拆成 4 个镜头（每镜 5 秒，共 20 秒），第 3 镜为成品高光(hero)，第 4 镜为收尾(outro)，前两镜为过程镜头(process)。"
            + FACT_RULES
            + KAIKOU_SPOKEN_RULES,
            f"锁定商品事实：{facts}\n创意：{concept.title}｜{concept.theme}｜钩子：{concept.hook}｜脚本：{concept.script_summary}\n"
            f"Style Bible：{style}\n"
            "每个镜头 narration_text（口播）与 subtitle_text（字幕）都不超过 18 个汉字；价格与优惠只在第 3、4 镜出现，且与锁定事实一致。"
            "overlay_badge_text 为可选贴片短语（≤10字），价格贴片写成“¥数字”。"
            "photo_elements_zh 写画面中来自商家照片的元素，ai_elements_zh 写 AI 补充的场景元素。"
            "keyframe_prompt 与 video_prompt 用英文，描述画面与运动，不要出现任何文字/Logo。输出 JSON："
            '{"shots":[{"shot_type":"process|hero|outro","title":"短标题","duration_sec":5,"camera_scale":"景别",'
            '"camera_movement":"运镜","visual_description_zh":"画面说明","director_intent_zh":"为什么这样拍",'
            '"photo_elements_zh":"","ai_elements_zh":"","narration_text":"","subtitle_text":"","overlay_badge_text":"",'
            '"keyframe_prompt":"","video_prompt":""}]}',
            purpose="generate_storyboard",
        )
        shots = [s.model_dump() for s in out.shots]
    else:
        shots = _mock_storyboard(brief, concept)
    for s in shots:
        s["duration_sec"] = max(3, min(5, int(s.get("duration_sec") or 5)))
        lim = char_limit(s["duration_sec"])
        s["narration_text"] = s["narration_text"][:lim]
        s["subtitle_text"] = (s.get("subtitle_text") or s["narration_text"])[:lim]
        if s["shot_type"] not in ("process", "hero", "outro"):
            s["shot_type"] = "process"
    return shots


def _mock_storyboard(brief, concept) -> list[dict]:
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
def keyframe_prompt(shot, style: dict) -> str:
    keep = (
        " Keep the product's cup shape, colors, layers and garnish exactly as in the reference photo."
        if shot.ref_asset_id else ""
    )
    # The Chinese description is what the merchant edits; it is authoritative for the scene.
    return (
        f"画面：{shot.visual_description_zh}（景别：{shot.camera_scale}）。\n"
        f"{shot.keyframe_prompt}. Style: {style.get('lighting', '')}; {style.get('camera', '')}; {style.get('positive', '')}."
        f"{keep} Vertical 9:16 composition. No text, no letters, no logo, no watermark."
    )


def video_prompt(shot, style: dict) -> str:
    return (
        f"{shot.video_prompt}. 画面：{shot.visual_description_zh}。Camera: {shot.camera_movement}. Lighting: {style.get('lighting', '')}. "
        f"Mood: {style.get('positive', '')}. Keep the product shape stable and realistic. "
        f"Avoid: {style.get('negative', 'text, logo, watermark')}, any text or subtitles."
    )


CHIP_MAP = {
    "画面更明亮自然": ("brighter, airy natural daylight, lifted shadows", "提亮了整体光线，改为更通透的自然日光"),
    "动作更缓慢丝滑": ("slower, smoother and more graceful motion", "放慢了运动速度，让动作更丝滑"),
    "特写拉近商品": ("tighter close-up framing on the product", "把镜头推得更近，商品占画面更大"),
    "突出桂花细节": ("emphasize golden osmanthus petals in sharp detail", "加强了桂花花瓣的细节与出镜"),
    "背景更干净简约": ("cleaner, minimal background with fewer props", "简化了背景，减少杂物"),
}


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
        if c in CHIP_MAP:
            add_en.append(CHIP_MAP[c][0])
            add_zh.append(CHIP_MAP[c][1])
    if feedback:
        add_en.append(f"user request: {feedback}")
        add_zh.append(f"按你的意见「{feedback}」调整了画面")
    new_prompt = shot.video_prompt + (". " + ", ".join(add_en) if add_en else "")
    summary = "；".join(add_zh) or "保持原设计重新生成一版"
    return new_prompt, summary
