"""Builtin recipes and reusable creative settings saved by the shop."""
from __future__ import annotations

import json
from threading import RLock

from ..config import STORAGE_DIR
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


def preset(id, title, category, goal, description, actions, pace, light, palette, bgm, subtitle, voice, cover):
    return {
        "id": id, "title": title, "category": category, "goal": goal, "description": description,
        "shot_count": len(actions), "duration": duration_for(len(actions)),
        "shots": [{"id": action, "name": shot_recipes.BY_ID[action].name} for action in actions],
        "style_bible": {"palette": palette, "lighting": light, "camera": "stable commercial product photography",
                        "mood": title.split(" · ")[-1], "pace": pace,
                        "positive": f"{light}, tactile textures, consistent framing and props, faithful product details",
                        "negative": "text, logo, extra fingers, product deformation, visual clutter"},
        "bgm_id": bgm, "subtitle_style": subtitle, "subtitle_name": SUBTITLE_NAMES[subtitle],
        "voice_key": f"plan:{voice}", "cover_url": f"/templates/{cover}", "mine": False,
    }


BUILTINS = [
    preset("new-light", "新品首发 · 光影质感", "饮品 · 甜品", "new_launch",
           "先拍现制工艺与分层质感，再切吧台主角与干净价格尾卡。适合想让新品有广告质感的饮品和甜品。",
           ("macro_push", "light_sweep", "bar_hero", "pull_back_outro"), "舒缓", "soft warm window light",
           ["#F3E6D8", "#5A3726", "#C4966A"], "cozy_acoustic", "classic", "vivi", "t1.jpg"),
    preset("half-price", "第二杯半价 · 快节奏", "饮品", "promotion",
           "开场直给工艺与食欲，搭配节奏鲜明的大字字幕。优惠只引用你填写的活动。",
           ("macro_push", "light_sweep", "window_hold", "still_outro"), "快节奏", "bright lateral light",
           ["#FFF4D5", "#9A3F22", "#E2AA48"], "happy_alley", "pop", "sisi", "t2.jpg"),
    preset("autumn", "秋日限定 · 桂花香", "饮品 · 烘焙", "seasonal",
           "用温柔的木吉他串起秋日新品，拍出光线和香气的层次。",
           ("condensation", "light_sweep", "macro_push", "still_outro"), "舒缓", "golden afternoon window light",
           ["#F1DBBA", "#70492F", "#BD8155"], "cozy_acoustic", "soft", "taozi", "t4.jpg"),
    preset("bakery", "出炉时刻 · 热气腾腾", "烘焙", "new_launch",
           "拍出酥软的细节。照片有热气或商品本身是热食时，才使用热气镜头。",
           ("steam_rise", "macro_push", "light_sweep", "still_outro"), "轻快", "warm bakery window light",
           ["#F6EAD2", "#9F6B3C", "#543525"], "carefree", "soft", "vivi", "t5.jpg"),
    preset("campus", "校园打卡 · 青春感", "通用", "visit",
           "从窗边和商品细节开场，配轻快音乐，邀请附近的学生来打卡。",
           ("macro_push", "light_sweep", "hand_pickup", "pull_back_outro"), "轻快", "bright soft daylight",
           ["#EFF1D9", "#587358", "#D4B78D"], "light_campus", "classic", "xuezhang", "t3.jpg"),
    preset("late-meal", "深夜食堂 · 暖光", "餐食", "new_launch",
           "暖灯照着餐桌，镜头从食物细节慢慢拉远，适合想拍出小店夜晚的氛围。",
           ("macro_push", "light_sweep", "pull_back_outro"), "舒缓", "warm practical light, intimate evening",
           ["#F0D9BB", "#634330", "#AD7847"], "lobby_jazz", "soft", "yunzhou", "s2.jpg"),
    preset("opening", "开业大吉 · 热闹", "通用", "opening",
           "用明亮配乐和短促镜头介绍新店，结尾留时间给到店信息。",
           ("macro_push", "hand_pickup", "pull_back_outro"), "快节奏", "bright festive daylight",
           ["#FBE5C3", "#AA472E", "#D9994C"], "bright_lemon", "pop", "xiaohe", "t6.jpg"),
    preset("retail", "好物上新 · 干净白底", "零售", "new_launch",
           "在简洁背景中拍清商品轮廓与质地，最后留下商品名与价格的位置。",
           ("macro_push", "light_sweep", "orbit", "still_outro"), "平稳", "clean soft studio light, neutral backdrop",
           ["#FFFDF7", "#CDBCA8", "#6A5847"], "lounge_elevator", "classic", "liufei", "s3.jpg"),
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
    allowed = shot_recipes.recipes_for(brief, has_photo, count)
    if not has_photo:
        allowed += [r for r in shot_recipes.recipes_for(brief, shot_count=count) if r.ref_mode == "product" and not r.needs and r.risk == "low"]
    by_id = {r.id: r for r in allowed}
    ids = [item["id"] for item in template["shots"]]
    preferred = (ids[:-2] + [""] * count)[:count - 2] + ids[-2:]
    roles = ["process"] * (count - 2) + ["hero", "outro"]
    if shot_recipes.pack_for(brief) == "drink":
        return list(zip(roles, shot_recipes.drink_plan(allowed, count, preferred)))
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
