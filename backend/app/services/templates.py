"""Builtin recipes and reusable creative settings saved by the shop."""
from __future__ import annotations

import json
from threading import RLock

from ..config import STORAGE_DIR
from ..framing import LANDSCAPE, PORTRAIT
from ..models import new_id
from . import shot_recipes

PATH = STORAGE_DIR / "templates.json"
_lock = RLock()

SUBTITLE_NAMES = {"classic": "逐字高亮", "pop": "大字弹出", "soft": "柔光字幕"}
SOUND_ONLY_DURATION = 15
SOUND_ONLY_SHOT_COUNT = 4


def duration_for(count: int, max_duration: int = 30) -> int:
    return min(max_duration, max(15, count * (5 if count <= 5 else 4)))


def shot_durations(total: int, roles: list[str], short_opening: bool) -> list[int]:
    length, extra = divmod(total, len(roles))
    lengths = [length + int(i < extra) for i in range(len(roles))]
    if short_opening:
        hero = roles.index("hero")
        lengths[hero] += lengths[0] - 2
        lengths[0] = 2
    return lengths


def drink_transition(index: int, role: str, prev_recipe: str = "") -> str:
    if not index:
        return ""
    # Fast cut only right after a 2-second splash hook; craft/process/hero/outro flow with smooth fades.
    if index == 1 and prev_recipe in shot_recipes.DRINK_HOOKS:
        return "none"
    return "fade"


def preset(id, title, category, goal, description, actions, pace, light, palette, bgm, subtitle, voice, cover,
           *, prefer_shots=False):
    covers = {PORTRAIT: f"/templates/vertical/{cover}", LANDSCAPE: f"/templates/horizontal/{cover}"}
    return {
        "id": id, "title": title, "category": category, "goal": goal, "description": description,
        "shot_count": len(actions), "duration": duration_for(len(actions)),
        "shots": [{"id": action, "name": shot_recipes.BY_ID[action].name} for action in actions],
        "style_bible": {"palette": palette, "lighting": light, "camera": "stable commercial product photography",
                        "mood": title.split(" · ")[-1], "pace": pace,
                        "positive": f"{light}, tactile textures, consistent framing and props, faithful product details",
                        "negative": "text, logo, extra fingers, product deformation, visual clutter"},
        "bgm_id": bgm, "subtitle_style": subtitle, "subtitle_name": SUBTITLE_NAMES[subtitle],
        "voice_key": f"plan:{voice}", "cover_url": covers[PORTRAIT], "covers": covers, "mine": False,
        "prefer_shots": prefer_shots,
    }


BUILTINS = [
    preset("new-light", "新品首发 · 光影质感", "饮品 · 甜品", "new_launch",
           "先拍现制工艺与分层质感，再切吧台主角与干净价格尾卡。适合想让新品有广告质感的饮品和甜品。",
           ("macro_push", "light_sweep", "bar_hero", "pull_back_outro"), "舒缓", "soft warm window light",
           ["#F3E6D8", "#5A3726", "#C4966A"], "cozy_acoustic", "classic", "vivi", "01-new-light.jpg"),
    preset("half-price", "第二杯半价 · 快节奏", "饮品", "promotion",
           "开场直给工艺与食欲，搭配节奏鲜明的大字字幕。优惠只引用你填写的活动。",
           ("macro_push", "light_sweep", "window_hold", "still_outro"), "快节奏", "bright lateral light",
           ["#FFF4D5", "#9A3F22", "#E2AA48"], "happy_alley", "pop", "sisi", "02-half-price.jpg"),
    preset("autumn", "秋日限定 · 桂花香", "饮品 · 烘焙", "seasonal",
           "用温柔的木吉他串起秋日新品，拍出光线和香气的层次。",
           ("condensation", "light_sweep", "macro_push", "still_outro"), "舒缓", "golden afternoon window light",
           ["#F1DBBA", "#70492F", "#BD8155"], "cozy_acoustic", "soft", "taozi", "03-autumn.jpg"),
    preset("bakery", "出炉时刻 · 热气腾腾", "烘焙", "new_launch",
           "拍出酥软的细节。照片有热气或商品本身是热食时，才使用热气镜头。",
           ("steam_rise", "macro_push", "light_sweep", "still_outro"), "轻快", "warm bakery window light",
           ["#F6EAD2", "#9F6B3C", "#543525"], "carefree", "soft", "vivi", "04-bakery.jpg"),
    preset("campus", "校园打卡 · 青春感", "通用", "visit",
           "从窗边和商品细节开场，配轻快音乐，邀请附近的学生来打卡。",
           ("macro_push", "light_sweep", "hand_pickup", "pull_back_outro"), "轻快", "bright soft daylight",
           ["#EFF1D9", "#587358", "#D4B78D"], "light_campus", "classic", "xuezhang", "05-campus.jpg"),
    preset("late-meal", "夜间小店 · 暖光", "饮品 · 甜品", "new_launch",
           "从热饮或甜点的细节缓缓拉远，用吧台暖灯拍出小店夜晚的氛围。",
           ("macro_push", "light_sweep", "pull_back_outro"), "舒缓", "warm practical light, intimate evening",
           ["#F0D9BB", "#634330", "#AD7847"], "lobby_jazz", "soft", "yunzhou", "06-late-shop.jpg"),
    preset("opening", "开业大吉 · 热闹", "通用", "opening",
           "用明亮配乐和短促镜头介绍新店，结尾留时间给到店信息。",
           ("macro_push", "hand_pickup", "pull_back_outro"), "快节奏", "bright festive daylight",
           ["#FBE5C3", "#AA472E", "#D9994C"], "bright_lemon", "pop", "xiaohe", "07-opening.jpg"),
    preset("retail", "好物上新 · 干净白底", "零售", "new_launch",
           "在简洁背景中拍清商品轮廓与质地，最后留下商品名与价格的位置。",
           ("product_edge", "product_material", "product_front_slide", "product_clean_outro"), "平稳", "clean soft studio light, neutral backdrop",
           ["#FFFDF7", "#CDBCA8", "#6A5847"], "lounge_elevator", "classic", "liufei", "08-retail.jpg"),
    preset("espresso-craft", "现萃咖啡 · 吧台纪实", "咖啡饮品", "new_launch",
           "从浓缩咖啡落杯拍到吧台上的成品，让人看清现萃工艺和咖啡油脂。",
           ("brew_extract", "macro_push", "bar_hero", "pull_back_outro"), "平稳", "warm side light across a coffee bar, espresso crema highlights",
           ["#E9D9C5", "#724A35", "#2F2522"], "lobby_jazz", "classic", "yunzhou", "09-espresso.jpg", prefer_shots=True),
    preset("fruit-splash", "试营业尝鲜 · 小份试吃", "甜品 · 小吃", "opening",
           "先拍原料和一口大小的细节，再俯拍照片里已有的试吃摆盘。试吃规则以商家填写的信息为准。",
           ("ingredient_macro", "macro_push", "overhead_product", "pull_back_outro"), "轻快", "soft mint-accented counter daylight, quiet bakery tasting display",
           ["#F5EEDF", "#AFBA9F", "#B47E4D"], "light_campus", "classic", "xiaohe", "10-tasting.jpg", prefer_shots=True),
    preset("tea-window", "一杯清茶 · 窗边慢镜", "茶饮", "new_launch",
           "用茶叶、窗边光影和通透茶汤做一支慢节奏短片，适合清茶和冷泡茶。",
           ("ingredient_macro", "scene_window", "macro_push", "light_sweep", "pull_back_outro"), "舒缓", "soft overcast afternoon window light, quiet ash wood tea table",
           ["#EAE8D8", "#A5AA78", "#505F44"], "warm_cafe", "soft", "vivi", "11-tea-window.jpg", prefer_shots=True),
    preset("cake-details", "甜品新品 · 切面特写", "甜品 · 烘焙", "new_launch",
           "先看原料，再贴近照片里已有的切面，最后拉回完整摆盘。完整甜品则拍清表面纹理。",
           ("ingredient_macro", "dessert_slice", "dessert_overhead", "dessert_outro"), "平稳", "diffused bakery window light, blush tones, soft cream highlights",
           ["#FAE7DB", "#CC8383", "#864C4D"], "carefree", "classic", "sisi", "12-cake.jpg", prefer_shots=True),
    preset("dessert-afternoon", "下午茶时间 · 轻柔甜点", "甜品 · 烘焙", "visit",
           "把甜品放在窗边餐桌上，缓慢带过原料、桌面和摆盘，让人想来坐一会儿。",
           ("ingredient_macro", "light_sweep", "macro_push", "pull_back_outro"), "舒缓", "cool soft window light on blue-gray linen, warm pastry highlights",
           ["#F2E9D7", "#B2C0C5", "#667B88"], "warm_cafe", "soft", "taozi", "13-afternoon-dessert.jpg", prefer_shots=True),
    preset("lunch-special", "冰凉甜品 · 晶莹近拍", "甜品", "new_launch",
           "用柔和的窗边侧光拍清布丁、果冻或奶冻的轮廓，再带近表面和酱汁细节。",
           ("ingredient_macro", "macro_push", "still_outro"), "轻快", "diffused side light, pale dessert counter, translucent highlights",
           ["#F6EBD8", "#C1864F", "#795333"], "carefree", "classic", "liufei", "14-chilled-dessert.jpg", prefer_shots=True),
    preset("street-snack", "街边小吃 · 酥脆近看", "咸口小吃", "new_launch",
           "先给原料和酥脆表面特写，再用暖灯拍清一整份，适合炸物和街边小吃。",
           ("ingredient_macro", "macro_push", "light_sweep", "pull_back_outro"), "快节奏", "warm counter lamp, appetizing highlights on crisp textures",
           ["#F3DBB1", "#C66B34", "#6A412B"], "happy_alley", "pop", "xuezhang", "15-street-snack.jpg", prefer_shots=True),
    preset("afternoon-deal", "下午茶优惠 · 轻快直给", "饮品 · 甜品", "promotion",
           "用轻快镜头展示下午茶商品，通过大字字幕说清已填写的优惠，适合日常引流。",
           ("ingredient_macro", "light_sweep", "window_hold", "still_outro"), "轻快", "bright apricot afternoon light, casual takeout counter",
           ["#FBEAD7", "#D99467", "#A35B44"], "happy_alley", "pop", "sisi", "16-afternoon-deal.jpg", prefer_shots=True),
    preset("meal-combo", "小吃双拼 · 开盒分享", "咸口小吃", "promotion",
           "先拍两款小吃的酥脆细节，再展示照片里的整盒搭配。结尾留出商家已确认的活动信息。",
           ("ingredient_macro", "macro_push", "orbit", "still_outro"), "轻快", "warm side light on a takeaway snack box, soft green tile accents",
           ["#F1DFCA", "#CB7D47", "#626744"], "lounge_elevator", "pop", "liufei", "17-snack-duo.jpg", prefer_shots=True),
    preset("weekend-brunch", "周末甜点 · 日光餐桌", "甜品 · 烘焙", "visit",
           "从华夫饼、松饼等甜点的局部拍到完整摆盘，再拉远带出周末坐下来吃甜点的氛围。",
           ("ingredient_macro", "macro_push", "light_sweep", "bar_hero", "pull_back_outro"), "舒缓", "gentle patio daylight, cream-colored plates, leafy shadows",
           ["#F7ECCC", "#CBA35E", "#72794F"], "cozy_acoustic", "soft", "vivi", "18-weekend-dessert.jpg", prefer_shots=True),
    preset("signature-pick", "第一次来店 · 店主推荐", "通用", "visit",
           "用店主推荐的口吻介绍一款招牌，从局部拍到完整商品，结尾留出到店提示。",
           ("ingredient_macro", "hand_pickup", "bar_hero", "pull_back_outro"), "平稳", "warm shop ambient light, brushed blue-gray and soft wood accents",
           ["#EAE1D4", "#809497", "#4C5C60"], "warm_cafe", "classic", "yunzhou", "19-signature.jpg", prefer_shots=True),
    preset("summer-cool", "夏日冰饮 · 冷感特写", "饮品", "seasonal",
           "商品有冰或杯壁水珠时，用冷凝特写开场，再用清透侧光带出杯身和原有层次。",
           ("condensation", "ingredient_macro", "light_sweep", "still_outro"), "轻快", "cool diffused daylight with crisp condensation, neutral gray counter",
           ["#E9ECE8", "#A8C1CB", "#536D7E"], "light_campus", "classic", "xuezhang", "20-summer.jpg", prefer_shots=True),
    preset("winter-warm", "冬日热饮 · 暖灯慢拍", "热饮", "seasonal",
           "热饮用杯口热气开场，接上原料与暖灯下的成品，适合冬日到店宣传。",
           ("steam_rise", "ingredient_macro", "bar_hero", "pull_back_outro"), "舒缓", "low amber winter window light, deep wood, gentle backlight above the cup",
           ["#F0DDC0", "#A77650", "#475445"], "lobby_jazz", "soft", "taozi", "21-winter.jpg", prefer_shots=True),
    preset("holiday-gift", "节日礼盒 · 送礼氛围", "零售 · 烘焙", "seasonal",
           "从礼盒表面的纹理切到完整包装，用暖色光和简洁尾卡呈现节日送礼氛围。",
           ("macro_push", "ingredient_macro", "light_sweep", "still_outro"), "平稳", "soft festive daylight, red accents and warm neutral packaging",
           ["#F4E5CE", "#AD4945", "#663338"], "cozy_acoustic", "classic", "vivi", "22-holiday-gift.jpg", prefer_shots=True),
    preset("opening-perks", "开业礼遇 · 活动快剪", "通用", "opening",
           "用快切和大字字幕讲开业活动，切到完整商品时展示商家确认的价格或优惠。",
           ("macro_push", "ingredient_macro", "overhead_product", "still_outro"), "快节奏", "bright directional daylight, terracotta and paper packaging accents",
           ["#FFF1DB", "#C85C41", "#794630"], "happy_alley", "pop", "sisi", "23-opening-perks.jpg", prefer_shots=True),
    preset("opening-prep", "开业备货 · 台前幕后", "烘焙 · 小吃", "opening",
           "从开店前的备货台拍到原料和当天商品，用小店日常的视角介绍开业。",
           ("shop_prep", "ingredient_macro", "bar_hero", "pull_back_outro"), "平稳", "clear morning preparation counter light, pale linen and warm wood",
           ["#EFE3CC", "#B48661", "#6C5040"], "carefree", "classic", "liufei", "24-opening-prep.jpg", prefer_shots=True),
]


def all_templates() -> list[dict]:
    try:
        custom = json.loads(PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:
        custom = []
    return [*BUILTINS, *custom]


def find(id: str | None) -> dict | None:
    if not id:
        return None
    return next((item for item in all_templates() if item["id"] == id), None)


def save(data: dict) -> dict:
    with _lock:
        custom = [item for item in all_templates() if item["mine"]]
        existing = next((item for item in custom if item.get("source") == data["source"]), None)
        row = data | {"id": existing["id"] if existing else "my-" + new_id(), "mine": True}
        items = [item for item in custom if item["id"] != row["id"]] + [row]
        tmp = PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(PATH)
        return row


def plan(template: dict, brief, count: int, has_photo: bool) -> list[tuple[str, shot_recipes.Recipe]]:
    ids = [item["id"] for item in template["shots"]]
    allowed = shot_recipes.recipes_for(brief, has_photo, count)
    if not has_photo:
        allowed += [r for r in shot_recipes.recipes_for(brief, shot_count=count) if r.ref_mode == "product" and not r.needs and r.risk == "low"]
    template_recipes = [r for r in shot_recipes.TEMPLATE_RECIPES if r.id in ids and (has_photo or r.ref_mode == "none")]
    allowed += template_recipes
    by_id = {r.id: r for r in allowed}
    preferred = (ids[:-2] + [""] * count)[:count - 2] + ids[-2:]
    roles = ["process"] * (count - 2) + ["hero", "outro"]
    if shot_recipes.pack_for(brief) == "drink":
        recipes = shot_recipes.drink_plan(allowed, count, preferred, prefer_shots=bool(template_recipes or template.get("prefer_shots")))
        return list(zip(roles, recipes))
    used: set[str] = set()
    risky = False
    result = []
    for id, role in zip(preferred, roles):
        candidates = [r for r in allowed if role in r.roles and (not risky or r.risk == "low")]
        requested = by_id.get(id)
        if requested in candidates:
            recipe = requested
        else:
            safe = [r for r in candidates if r.risk == "low"]
            recipe = next((r for r in safe if r.id not in used and r.ref_mode == "product"), safe[0])
        risky = risky or recipe.risk != "low"
        used.add(recipe.id)
        result.append((role, recipe))
    return result
