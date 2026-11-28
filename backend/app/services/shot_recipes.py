"""Shot recipe library: proven, product-safe shots for small-shop product films.

Every shot is generated independently by an image-to-video model, so free-form actions invented by the
storyboard LLM (stirring, pouring, drinking) are the main source of broken films: the product changes
shape between shots or the model renders the physics badly. Instead the storyboard picks recipes from
this library and only writes the words around them.

Rule behind every recipe: the light, hands, camera and surroundings move; the product itself does not
change. Recipes are grouped by category pack (drink / dessert / generic) and filtered by what the
product photo actually shows (ice -> condensation & floating ice; hot -> steam).
"""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Recipe:
    id: str
    name: str                 # short Chinese name shown to the merchant
    roles: tuple[str, ...]    # shot types it may be used for: process | hero | outro
    ref_mode: str             # product: the merchant photo is the subject | none: no finished product in frame
    scale: str                # 景别
    camera: str               # exactly one camera move
    action: str               # one visible physical action (becomes primary_action)
    end_state: str            # static snapshot of the last frame
    frame: str                # composition instruction for the keyframe (first frame)
    motion: str               # extra, concrete motion wording for the video model
    risk: str = "low"         # low | mid: mid = hands / orbit, which video models render less reliably
    hook: bool = False        # strong enough to open the film
    needs: str = ""           # "" | iced | hot | garnish


R = Recipe

# ---------------------------------------------------------------- shared recipes (all categories)
MACRO_PUSH = R(
    "macro_push", "微距质感推近", ("process", "hero"), "product", "特写", "缓慢推近",
    "镜头贴近商品缓缓推进，表面的细腻纹理和高光逐渐清晰",
    "商品顶部的质感细节占满画面，焦点清晰",
    "大特写：只拍商品顶部最有质感的局部，这个局部放大到占满画面宽度的 85% 以上，商品下半部分出画，背景大面积虚化",
    "镜头匀速向前推进，画面明显放大约 20%，焦点始终锁在商品表面",
    hook=True,
)
LIGHT_SWEEP = R(
    "light_sweep", "光影流动", ("process", "hero"), "product", "中近景", "固定机位",
    "窗外的光斑缓缓扫过桌面和商品，商品表面的高光随之流动",
    "光斑停在商品一侧，商品轮廓被柔光勾亮",
    "商品居中略偏下，旁边有窗光投下的光斑和树影",
    "画面里的光斑和树影明显移动，商品本身保持静止",
)
ORBIT = R(
    "orbit", "环绕展示", ("hero",), "product", "中近景", "小幅环绕",
    "镜头围绕商品缓慢环绕约 30 度，商品表面的高光随角度变化",
    "商品以稍侧的角度居中，轮廓完整清晰",
    "商品居中，四周留出环绕空间，背景虚化",
    "镜头沿弧线横向移动约 30 度，透视明显变化，商品始终在画面中心",
    risk="mid",
)
HAND_PICKUP = R(
    "hand_pickup", "手入画拿起", ("hero", "process"), "product", "中近景", "固定机位",
    "一只手从画面侧边入画，自然握住商品轻轻拿起一点",
    "手握着商品停在画面中央，商品正面朝向镜头",
    "商品居中放在桌面上，一侧留出手入画的空间",
    "手部动作自然缓慢，手指数量和比例正常，商品被拿起时外观不变",
    risk="mid",
)
INGREDIENT_MACRO = R(
    "ingredient_macro", "原料特写", ("process",), "none", "微距特写", "缓慢平移",
    "原料散落在桌面上，镜头缓缓横移，光线扫过原料表面的颗粒和纹理",
    "原料在柔光里静止，纹理清晰",
    "只拍原料和桌面，不出现成品，原料铺在画面下半部",
    "镜头匀速横向平移，前景原料产生明显的视差",
    hook=True,
)
PULL_BACK_OUTRO = R(
    "pull_back_outro", "拉远留白收尾", ("outro",), "product", "中景", "缓慢拉远",
    "镜头缓慢后拉，桌面和窗边环境逐渐露出，商品停在画面下半部",
    "商品位于画面下半部，上方是干净的虚化背景",
    "商品放在画面下半部，上方约 45% 是干净、少杂物的虚化背景",
    "镜头匀速后退，画面明显变宽，商品变小并停在下半部",
)
STILL_OUTRO = R(
    "still_outro", "定格收尾", ("outro",), "product", "中景", "固定机位",
    "画面基本静止，只有背景里的光斑和窗外树影轻轻晃动",
    "商品位于画面下半部，上方是干净的虚化背景",
    "商品放在画面下半部，上方约 45% 是干净、少杂物的虚化背景",
    "只有背景光影轻微变化，商品和镜头都保持静止",
)

# ---------------------------------------------------------------- drink pack
CONDENSATION = R(
    "condensation", "杯壁水珠滑落", ("process", "hero"), "product", "特写", "固定机位",
    "杯壁上的一颗水珠缓缓滑落，在光里拖出一道细亮的水痕",
    "水痕停在杯壁中段，周围水珠晶莹",
    "大特写：只拍杯身中段的侧面，杯身占满画面宽度，杯口和杯底都在画面之外，杯壁布满细密水珠，逆光",
    "一颗水珠沿杯壁明显向下滑动，其余部分保持静止",
    hook=True, needs="iced",
)
ICE_FLOAT = R(
    "ice_float", "冰块轻浮", ("process",), "product", "近景", "固定机位",
    "杯中的冰块轻轻浮动、相互碰了一下，细小气泡缓缓上升",
    "冰块停稳，气泡零星上浮",
    "近景：只拍杯身中段，冰块和液体层次占满画面，杯口和杯底在画面之外",
    "冰块有轻微但清晰的晃动，液体层次保持不变",
    risk="mid", needs="iced",
)
STEAM_RISE = R(
    "steam_rise", "热气升腾", ("process", "hero"), "product", "特写", "固定机位",
    "杯口的热气缓缓升起，在逆光里打着旋飘散",
    "一缕热气停在杯口上方，逆光透亮",
    "特写：只拍杯口和上半部分，杯口在画面中下部，上方留出逆光的深色背景衬托热气",
    "热气持续升腾、形态变化明显，杯子保持静止",
    hook=True, needs="hot",
)
GARNISH_DROP = R(
    "garnish_drop", "点缀轻落", ("process",), "product", "特写", "固定机位",
    "几粒点缀从画面上方轻轻落到顶部，轻弹一下后静止",
    "点缀安静地停在顶部，和照片里的位置一致",
    "大特写：只拍商品顶部，顶部占满画面宽度并位于画面下半部，上方留出点缀落下的空间",
    "点缀从上往下明显落下，落点在商品顶部，商品本体不变",
    risk="mid", needs="garnish",
)

# ---------------------------------------------------------------- dessert / bakery pack
SUGAR_DUST = R(
    "sugar_dust", "糖粉轻撒", ("process",), "product", "特写", "固定机位",
    "细细的糖粉从上方轻轻飘落到表面，在光里闪着细碎的亮点",
    "糖粉薄薄地落在表面，纹理清晰",
    "大特写：只拍甜品表面，表面占满画面宽度，上方留出糖粉落下的空间",
    "糖粉明显缓慢飘落，甜品本体形状保持不变",
    risk="mid",
)

PACKS: dict[str, tuple[Recipe, ...]] = {
    "drink": (CONDENSATION, MACRO_PUSH, STEAM_RISE, ICE_FLOAT, GARNISH_DROP, INGREDIENT_MACRO, LIGHT_SWEEP,
              HAND_PICKUP, ORBIT, PULL_BACK_OUTRO, STILL_OUTRO),
    "dessert": (MACRO_PUSH, SUGAR_DUST, STEAM_RISE, INGREDIENT_MACRO, LIGHT_SWEEP, HAND_PICKUP, ORBIT,
                PULL_BACK_OUTRO, STILL_OUTRO),
    "generic": (MACRO_PUSH, INGREDIENT_MACRO, LIGHT_SWEEP, HAND_PICKUP, ORBIT, PULL_BACK_OUTRO, STILL_OUTRO),
}
BY_ID: dict[str, Recipe] = {r.id: r for pack in PACKS.values() for r in pack}
# Safe fallback per role when the storyboard picked nothing usable.
DEFAULT_FOR_ROLE = {"process": ("macro_push", "light_sweep"), "hero": ("light_sweep", "orbit"),
                    "outro": ("pull_back_outro", "still_outro")}

_DRINK_WORDS = ("咖啡", "拿铁", "茶", "饮", "奶", "果汁", "汽水", "酒", "美式", "可可", "摩卡", "冰沙", "气泡")
_DESSERT_WORDS = ("蛋糕", "甜品", "面包", "烘焙", "冰淇淋", "雪糕", "布丁", "慕斯", "挞", "泡芙", "饼干", "可颂", "甜点", "点心")


def pack_for(brief) -> str:
    text = f"{getattr(brief, 'category', '')}{getattr(brief, 'name', '')}"
    if any(w in text for w in _DESSERT_WORDS):
        return "dessert"
    if any(w in text for w in _DRINK_WORDS):
        return "drink"
    return "generic"


def _traits(brief) -> set[str]:
    vf = getattr(brief, "visual_features", "") or ""
    name = f"{getattr(brief, 'name', '')}{getattr(brief, 'category', '')}"
    t = set()
    # "无冰块" / "没有冰" must not count as iced
    if ("冰块" in vf or "冰" in name) and not any(n in vf for n in ("无冰", "没有冰", "不含冰")):
        t.add("iced")
    if "水珠" in vf and not any(n in vf for n in ("无水珠", "杯壁无", "没有水珠")):
        t.add("iced")
    negative_steam = re.search(r"(?:无|没(?:有)?|看不到|未见|不冒)[^，。；;]{0,4}热气", vf)
    if not negative_steam and ("热" in name or "热气" in vf):
        t.add("hot")
    if any(w in vf for w in ("点缀", "撒有", "装饰", "颗粒", "碎屑", "香草", "薄荷", "糖粉", "可可粉")):
        t.add("garnish")
    return t


def recipes_for(brief, has_photo: bool = True) -> list[Recipe]:
    traits = _traits(brief)
    out = []
    for r in PACKS[pack_for(brief)]:
        if r.needs and r.needs not in traits:
            continue
        if r.needs == "hot" and "iced" in traits:
            continue
        if r.ref_mode == "product" and not has_photo:
            continue
        out.append(r)
    return out


def menu_text(recipes: list[Recipe]) -> str:
    lines = []
    for r in recipes:
        roles = "/".join(r.roles)
        tag = ("（适合开场）" if r.hook else "") + ("（较难：视频模型容易画坏，慎用）" if r.risk != "low" else "")
        lines.append(f"- {r.id}｜{r.name}{tag}｜可用于 {roles}｜{r.scale}·{r.camera}｜{r.action}")
    return "\n".join(lines)


def apply(shots: list[dict], recipes: list[Recipe]) -> None:
    """Bind each storyboard shot to a recipe and take camera/action/end-state from it.

    The LLM's narration, subtitle and scene description are kept; the motion is the recipe's, so every
    shot uses an action that keeps the product intact and that video models render reliably.
    """
    allowed = {r.id: r for r in recipes}
    used: set[str] = set()
    for s in shots:
        role = s.get("shot_type") or "process"
        r = allowed.get((s.get("recipe") or "").strip())
        if not r or role not in r.roles:
            r = next(
                (allowed[i] for i in DEFAULT_FOR_ROLE.get(role, ()) if i in allowed and i not in used),
                next((x for x in recipes if role in x.roles and x.id not in used),
                     next((x for x in recipes if role in x.roles), None)),
            )
        if not r:
            s["recipe"] = ""
            continue
        used.add(r.id)
        s["recipe"] = r.id
        s["ref_mode"] = r.ref_mode
        s["camera_scale"] = r.scale
        s["camera_movement"] = r.camera
        s["primary_action"] = r.action
        s["end_state"] = r.end_state


def get(recipe_id: str | None) -> Recipe | None:
    return BY_ID.get(recipe_id or "")
