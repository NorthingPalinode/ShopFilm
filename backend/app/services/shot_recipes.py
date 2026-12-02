"""Shot recipe library: proven, product-safe shots for small-shop product films.

Every shot is generated independently by an image-to-video model, so free-form actions invented by the
storyboard LLM (stirring, pouring, drinking) are the main source of broken films: the product changes
shape between shots or the model renders the physics badly. Instead the storyboard picks recipes from
this library and only writes the words around them.

Recipes preserve the product's identity while allowing controlled local motion. They are grouped
by category pack (drink / dessert / generic) and filtered by what the
product photo actually shows (ice -> condensation & floating ice; hot -> steam).
"""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class LiquidPath:
    source: str
    flow: str
    destination: str

    @property
    def instruction(self) -> str:
        return f"液体来源：{self.source}。流动路径：{self.flow}。落点：{self.destination}。"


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
    job: str                  # the single piece of information this shot conveys
    risk: str = "low"         # low | mid: mid = hands / orbit, which video models render less reliably
    hook: bool = False        # strong enough to open the film
    needs: str = ""           # required product trait, if any
    sfx_hint: str = ""
    min_shots: int = 0
    crop: bool = False        # product reference is used but only part of it is visible
    angle: str = "平视"        # viewpoint in the first frame, independent of camera movement
    liquid_path: LiquidPath | None = None


R = Recipe

# ---------------------------------------------------------------- shared recipes (all categories)
MACRO_PUSH = R(
    "macro_push", "微距质感推近", ("process", "hero"), "product", "特写", "缓慢推近",
    "商品静置，表面纹理随镜头缓缓推近逐渐清晰",
    "商品顶部的质感细节占满画面，焦点清晰",
    "大特写：只拍商品顶部最有质感的局部，这个局部放大到占满画面宽度的 85% 以上，商品下半部分出画，背景大面积虚化",
    "商品静置，镜头平稳推近并持续对焦表面，柔光勾勒细腻纹理",
    "细节质感", hook=True, crop=True, angle="斜俯拍 45°",
)
LIGHT_SWEEP = R(
    "light_sweep", "光影流动", ("process", "hero"), "product", "中近景", "固定机位",
    "商品静置，光斑缓缓扫过桌面和商品，镜头固定",
    "光斑停在商品一侧，商品轮廓被柔光勾亮",
    "平视中景，商品置于画面右侧三分之一，左边保留有窗光和树影的桌面",
    "光斑和树影缓缓掠过完整的静置商品，镜头固定，柔和的高光勾亮轮廓",
    "成品主角",
)
ORBIT = R(
    "orbit", "环绕展示", ("hero",), "product", "中近景", "小幅环绕",
    "商品完整静置，镜头沿近处缓慢绕到稍侧的位置，高光随角度流动",
    "商品以稍侧的角度居中，轮廓完整清晰",
    "商品居中，四周留出环绕空间，背景虚化",
    "商品静置并保持完整居中，镜头小幅沿弧线横移，柔光映出不断变化的高光",
    "成品主角", risk="mid",
)
HAND_PICKUP = R(
    "hand_pickup", "手入画拿起", ("hero", "process"), "product", "中近景", "固定机位",
    "入画的手指轻触商品，随后自然合拢握住商品，轻轻提离桌面，镜头固定",
    "手握着商品停在画面中央，商品正面朝向镜头",
    "斜俯拍桌面，商品仍放在桌上，一只手从画面右边缘伸入，手指已轻触杯身或商品侧面，尚未提起",
    "手指自然屈曲并轻轻提起商品，商品外观保持不变，镜头固定，柔光映亮手和商品轮廓",
    "手持展示", risk="mid", sfx_hint="玻璃杯轻轻离开木桌时的一声轻响", angle="斜俯拍 45°",
)
INGREDIENT_MACRO = R(
    "ingredient_macro", "原料特写", ("process",), "none", "微距特写", "缓慢平移",
    "几片原料轻轻翻滚或滑开，错开停稳，镜头缓缓横移，光斑掠过原料纹理",
    "原料在柔光里静止，纹理清晰",
    "垂直俯拍，只拍原料与桌面，原料沿斜对角散落、充满前景；不出现成品与容器",
    "前景原料接连轻滚或滑动，逐渐停稳，微距镜头缓慢横移，扫过的柔光让纹理持续显现",
    "原料来源", hook=True, angle="垂直俯拍",
)
PULL_BACK_OUTRO = R(
    "pull_back_outro", "拉远留白收尾", ("outro",), "product", "环境全景", "缓慢拉远",
    "商品静置在画面下半部，镜头缓缓后拉，柔光下的桌面和窗边逐渐露出",
    "商品位于画面下半部，上方是干净的虚化背景",
    "从桌面上方斜俯拍，桌缘与小店空间入画，商品完整放在画面下方、约占画面高度三分之一，上方约 45% 是干净柔和的留白",
    "完整商品保持静置，镜头匀速拉远并保留下方主体位置，上方显露干净柔和的背景",
    "收尾留白", angle="斜俯拍 45°",
)
STILL_OUTRO = R(
    "still_outro", "定格收尾", ("outro",), "product", "环境全景", "固定机位",
    "商品静置在画面下半部，背景光斑和窗外树影轻轻晃动，镜头固定",
    "商品位于画面下半部，上方是干净的虚化背景",
    "平视远拍，完整商品与桌面、墙面同框，商品位于画面下方、约占画面高度三分之一，上方约 45% 是干净柔和的留白",
    "完整商品静置，背景光影轻晃，镜头固定，上方留出干净柔和的背景",
    "收尾留白",
)

# ---------------------------------------------------------------- drink pack
_RIM_FRAME = (
    "从杯口斜上方拍极近微距，焦点在杯沿内侧的饮品液面，液面占满画面，杯沿只在边缘露出弧线，"
    "杯身和杯底完全出画，拒绝整杯中景"
)
# The last frame of the retained hook is the settled surface of the same drink.
_SPLASH_END = "同色的飞溅回落，杯内液面重新平稳，原有饮品层次和杯子保持不变"
_SPLASH_LIGHT = "镜头固定在杯沿内侧的液面微距，共用主光照出液滴轮廓和饮品原色"

MATCHA_WHISK = R(
    "matcha_whisk", "现刷抹茶", ("process",), "none", "微距特写", "缓慢推近",
    "手握竹制茶筅在米白色陶碗里轻快平稳地前后刷动翠绿抹茶液，碗面搅起细腻绵密的青绿抹茶泡沫和柔和涟漪",
    "翠绿绵密的抹茶微沫在午后阳光里闪烁光泽，手部与茶筅自然收势",
    "从正上方紧拍米白陶碗里的鲜亮翠绿抹茶，圆碗边缘裁到画面边缘，一只手握传统竹制茶筅贴近液面，表面浮起细密微沫",
    "手握竹制茶筅在陶碗里轻快而平稳地前后刷动翠绿抹茶液，持续搅起细腻绵密的翠绿微沫和涟漪，镜头缓慢微推，桌面树影光斑轻晃，手部自然无畸形",
    "现制工艺", hook=True, needs="matcha", sfx_hint="竹制茶筅轻快搅动抹茶液的沙沙细响", angle="垂直俯拍",
)
BREW_EXTRACT = R(
    "brew_extract", "现萃浓香", ("process",), "none", "微距特写", "缓慢推近",
    "一股深琥珀色浓缩咖啡从单嘴手柄中央的短金属出液嘴平稳垂落，注入正下方的透明小量杯，液面浮起细腻金色油脂",
    "咖啡沿同一路径变细并自然滴落，杯里已接到少量金色油脂覆盖的浓缩咖啡",
    "商业咖啡微距特写，从侧前方平视，清楚拍到咖啡机手柄底部凸出的单个短金属出液嘴。"
    "一股深琥珀色浓缩咖啡从出液嘴末端垂直落入正下方的透明小量杯，焦点落在嘴口与液流，侧逆光和柔焦吧台背景",
    "单个出液嘴保持原有结构，只有一股咖啡液从同一嘴口落入小量杯，液流不分叉，收尾沿原路径变细或滴落，液面泛起细泡。镜头平稳微推",
    "现制工艺", hook=True, needs="coffee", sfx_hint="浓缩咖啡萃取缓缓流出的细腻水流声",
    liquid_path=LiquidPath("咖啡机手柄中央只有一个独立的金属出液嘴，嘴口清晰可见",
                           "萃取时只有一股咖啡从该嘴口沿重力方向垂落，收势允许同一路径上的液柱变细或变成自然滴落的液滴",
                           "正下方一个透明小量杯，浓缩咖啡落入杯内，接触液面后允许出现泡沫与涟漪"),
)
FRESH_PREP = R(
    "fresh_prep", "鲜果现切", ("process",), "none", "微距特写", "缓慢平移",
    "新鲜多汁的鲜果切片在午后阳光下泛起晶莹水光，一滴清透果汁顺着果肉纹理轻轻滑落，镜头缓慢横移",
    "鲜果切面色泽饱满透亮，果肉纹理在日光下清晰可见",
    "鲜果微距特写（不出现成品杯）：浅木或浅石面台面上摆放着刚切开的新鲜水果片，果肉晶莹饱满挂着细小汁水，午后侧光和树影洒在桌面，背景清新虚化",
    "鲜果切面在柔光里微微闪耀，清透汁水顺着果肉边缘缓缓凝聚滑落，微距镜头平稳横移，光斑掠过果肉纹理",
    "现制工艺", hook=True, needs="fruit", sfx_hint="鲜果清脆切面与轻微汁水声", angle="斜俯拍 45°",
)
POUR_LAYER = R(
    "pour_layer", "注入分层", ("process",), "none", "特写", "缓慢推近",
    "茶碗或公道杯缓缓倾斜，将鲜亮饮品液淋过透明冰块注入冷牛奶或茶底中，液体向下翻涌晕染出云雾般的自然渐变分层",
    "鲜亮上层与冷白下层在杯中自然晕开漂亮的云雾渐变，细小气泡轻升",
    "商业饮品制作过程特写：阳光洒满的浅色石面吧台上，透明玻璃杯中盛着冰牛奶与大块透明冰块，画面右上方一只温润米白带嘴陶碗正倾斜着将浓郁上层饮品液淋在冰块上，液体顺着冰块渗入牛奶晕开云雾般的自然分层，背景咖啡馆虚化",
    "陶碗持续稳定地将鲜亮饮品液淋在透明冰块上，液体沿冰块流下并渗入冷牛奶中，自然晕染翻涌出浓郁美丽的云雾渐变分层并伴随细小气泡，镜头平稳微推，流动真实自然",
    "分层过程", hook=True, needs="layered", sfx_hint="饮品缓缓淋过冰块倒入玻璃杯的清脆水流声", angle="斜俯拍 45°",
    liquid_path=LiquidPath("同一只倾斜的带嘴小倒杯，嘴口可见",
                           "上层饮品液从杯嘴落下，接触冰块之前只有一股液流，倒完可沿同一路径变细成滴",
                           "同一个玻璃杯内的冰块与基底液，接触后允许沿冰块分散和在杯内晕染"),
)
BAR_HERO = R(
    "bar_hero", "吧台主角亮相", ("hero", "process"), "product", "中近景", "小幅弧线推近",
    "完整成品静置在咖啡馆吧台上，镜头从低角度平稳小幅弧线横移并轻推，前景虚化绿叶产生柔和视差，日光沿杯身流转",
    "商品完整居中立于吧台柔光中，轮廓与分层通透清晰",
    "镜头贴近吧台台面向上仰拍，只让一份完整商品占画面大半高度。带出桌面边缘和柔和虚化的店内背景，侧逆光勾勒商品轮廓",
    "完整商品保持原样静置在吧台上，镜头从低角度平稳小幅弧线横移并轻推，前景虚化绿叶产生自然视差，温暖日光顺着杯身和冰块流动闪耀，背景咖啡馆柔和移动",
    "成品主角", angle="低角度仰拍",
)
WINDOW_HOLD = R(
    "window_hold", "窗边逆光手持", ("hero", "process"), "product", "中近景", "固定机位",
    "一只自然的手握住成品杯身中下段，迎着温暖明亮的午后窗光轻轻抬高并微微转动一点角度，光线穿透饮品折射出通透光泽",
    "手自然端着完整商品停在窗光里，绿意与日光衬出清凉质感",
    "全新生活感手持构图（不要照搬原图桌面构图）：一只自然修长的手从画面左侧握住商品杯身中下段，将完整商品举起在明亮温暖的午后窗边，日光穿透玻璃与液体分层折射出晶莹光泽，背景是大面积柔和虚化的窗外绿叶与明媚阳光",
    "手部自然平稳地将商品微微抬高并小幅转动一点角度展示杯身，商品外观与分层保持完全一致，日光穿过玻璃和冰块闪耀高光，窗外虚化绿叶随微风轻晃，手指比例自然无畸形",
    "手持体验", risk="mid", sfx_hint="玻璃杯轻拿时的清脆轻响", angle="斜俯拍 45°",
)

BROWN_SUGAR_DRIP = R(
    "brown_sugar_drip", "黑糖沿杯壁挂下", ("process",), "none", "微距特写", "固定机位",
    "一滴浓稠黑糖浆沿杯内壁缓慢向下延展，其他糖纹保持原位",
    "黑糖浆尾端稍长，内壁留下一道清晰的琥珀色糖纹",
    "平视空透明杯内壁的局部微距，透过杯壁看见清晰的琥珀色糖纹，一滴较厚的糖浆正要往下走，杯口和杯底出画",
    "固定微距只跟随一滴浓稠黑糖缓慢下滑，已有糖纹和杯壁保持静止，侧光勾勒糖浆的厚度",
    "黑糖挂壁工艺", hook=True, needs="brown_sugar_tea",
    liquid_path=LiquidPath("透明杯内壁上一滴已附着的黑糖浆",
                           "只有这一滴浓稠黑糖沿同一段内壁往下延展，原有糖纹静止",
                           "始终贴在同一杯子的内壁，没有新增悬空液流或容器"),
)
PEARL_DROP = R(
    "pearl_drop", "珍珠落入杯底", ("process",), "none", "特写", "固定机位",
    "少量熟珍珠从边缘落入透明空杯，轻弹一下并在杯底停住",
    "熟珍珠在杯底浅浅的糖液中停稳，杯形保持不变",
    "垂直俯拍透明杯底，杯底只有浅浅的糖液和几颗熟珍珠，少量珍珠从画面边缘刚刚落下",
    "少量完整的熟珍珠连续落下并停稳，不搅拌、不飞溅，杯子与机位保持固定",
    "珍珠入杯工艺", hook=True, needs="pearl_tea", angle="垂直俯拍",
)
MILK_MARBLING = R(
    "milk_marbling", "鲜奶注入形成大理石纹", ("process",), "none", "特写", "固定机位",
    "一股细细的鲜奶注入挂有黑糖浆的透明杯，在接触黑糖的地方形成局部浅棕色大理石纹",
    "奶白色液面稳定，杯壁保留自然的深色糖纹",
    "从上方斜拍透明杯内一侧，杯缘从边缘入画，同时看见上方小奶壶的嘴口。一股细白鲜奶已接触琥珀色黑糖浆，交界处出现浅棕色大理石纹",
    "一股细白鲜奶连续注入，只有液体局部交融形成大理石纹，杯子和镜头固定，鲜奶与黑糖浆保留各自的稠度",
    "鲜奶晕染工艺", hook=True, needs="black_sugar_milk", angle="斜俯拍 45°",
    liquid_path=LiquidPath("上方一只小奶壶的嘴口清晰可见",
                           "一股细白鲜奶从同一壶嘴向下，入杯前不分叉，倒完可沿同一路径变细成滴",
                           "同一只挂有黑糖浆的透明杯，只有鲜奶着落处形成局部大理石纹"),
)
MILK_TEA_ICE_DROP = R(
    "milk_tea_ice_drop", "制作时冰块落杯", ("process",), "none", "特写", "固定机位",
    "一块透明冰从杯口上方落入杯内，轻碰已有的冰块并停稳",
    "一小叠透明冰块在空杯底停稳",
    "垂直俯拍准备制作奶茶的透明杯，杯底已有少量冰块，一块透明冰悬在杯口上方，光穿过冰面",
    "开场一块冰即落进正在备料的透明杯，轻碰杯底的冰块，全程只拍冰和杯口",
    "冰块入杯工艺", risk="mid", hook=True, needs="iced_milk_tea", angle="垂直俯拍",
    sfx_hint="一块冰落入杯内，轻碰冰块与杯壁",
)

ICE_DROP = R(
    "ice_drop", "冰块落入饮品", ("process",), "product", "极近微距", "固定机位",
    "冰块在第一秒内落入照片中的这杯饮品，掀起同色的皇冠形液花，液花回落后液面平稳",
    _SPLASH_END,
    f"{_RIM_FRAME}。同款冰块悬在液面正上方，尚未接触液面，液面仍平静",
    f"冰块开场即落入同一杯饮品，液花呈皇冠形升起后回落，液面归于平稳；茶汤稀薄清爽，奶饮绵密顺滑，按参考饮品保留对应稠度。{_SPLASH_LIGHT}",
    "开场钩子", risk="mid", hook=True, needs="iced", sfx_hint="冰块落入这杯饮品时清脆的碰撞与液花声", crop=True, angle="斜俯拍 45°",
)
FRUIT_SPLASH = R(
    "fruit_splash", "果片落入饮品", ("process",), "product", "极近微距", "固定机位",
    "照片所示饮品对应的果片在第一秒内落入这杯饮品，掀起同色的皇冠形液花，液花回落后液面平稳",
    _SPLASH_END,
    f"{_RIM_FRAME}。对应的鲜果片悬在液面正上方，尚未接触液面，液面仍平静",
    f"果片开场即落入同一杯饮品，液花呈皇冠形升起后回落，液面归于平稳；保持饮品原有稠度，清茶稀薄爽利，绵密的果饮液滴更厚实。{_SPLASH_LIGHT}",
    "开场钩子", risk="mid", hook=True, needs="fruit", sfx_hint="果片落入这杯饮品时轻快的液花声", crop=True, angle="斜俯拍 45°",
)
SCENE_WINDOW = R(
    "scene_window", "窗边午后", ("process",), "none", "中景", "缓慢推近",
    "窗外树影轻轻摇晃，镜头向窗边桌角缓缓推近，午后窗光洒在桌面",
    "桌面上的光斑与树影保持疏朗",
    "窗边桌面一角，沿用全片桌面材质，窗光与树影照在空桌面上，不出现成品",
    "桌面上的树影和光斑轻晃，镜头缓慢推近，午后窗光透过树叶斑驳地洒在桌角",
    "场景氛围", min_shots=5,
)
CONDENSATION = R(
    "condensation", "杯壁水珠滑落", ("process", "hero"), "product", "特写", "固定机位",
    "杯壁上的冷凝水珠缓缓滑落，镜头固定，水痕在光里透亮",
    "水痕停在杯壁中段，周围水珠晶莹",
    "杯壁侧面近景，侧逆光照亮分层和细密水珠；成品镜头保留完整杯形",
    "清透的冷凝水珠沿杯壁向下滑，杯内饮品静置，镜头固定，通透的高光勾出一线水痕",
    "细节质感", hook=True, needs="iced",
)
ICE_FLOAT = R(
    "ice_float", "冰块轻浮", ("process",), "product", "近景", "固定机位",
    "杯中冰块轻浮相碰，细小气泡缓缓上升，镜头固定，亮光穿过冰面",
    "冰块停稳，气泡零星上浮",
    "近景：只拍杯身上段靠近液面的区域，冰块和液体层次占满画面，杯口和杯底出画",
    "冰块在同色的饮品中轻微浮动，细气泡穿过稀薄的茶汤或从绵密的奶沫边缘上升，液体层次保持不变，镜头固定，主光透过冰块",
    "揭示特征", risk="mid", needs="iced", sfx_hint="冰块轻碰玻璃杯壁的清脆轻响和细小气泡声", crop=True,
)
LAYER_REVEAL = R(
    # Whole glass in frame: asking the image model to crop the rim out made it draw a truncated glass,
    # which the video model then "repaired" mid-shot (the product changed shape).
    "layer_reveal", "分层揭示", ("process", "hero"), "product", "近景", "缓慢上摇",
    "饮品静置，原有分层保持清晰，镜头从下层缓缓上摇并轻推到上层，焦点随之上移，主光照亮渐变",
    "画面停在上层与冰块，杯子完整，饮品原有的颜色、顺序与分层保持一致",
    "近景：完整的一整杯竖直入画，杯底、杯身、杯口和冰块都在画面内，杯子占画面高度的大部分，焦点落在下层；"
    "沿用照片的杯形、冰块与液体颜色",
    "杯子和液体保持静止，保留各层原有的稠度与边界，镜头从下层缓缓上摇并轻推，焦点从底层移到顶部，主光逐层映亮原有颜色与渐变",
    "揭示特征", needs="layered",
)
POWDER_FALL = R(
    "powder_fall", "粉末飘落", ("process",), "none", "微距特写", "固定机位",
    "原料细粉连续筛落到深色台面，镜头固定，颗粒在侧光中清晰可见",
    "少量细粉继续掠过光束，台面上已积起一层薄粉",
    "深色台面的微距，画面上方侧光穿过刚开始下落的细粉，台面在画面下缘，只出现原料",
    "细粉持续缓缓筛下，落到深色台面累成一层薄粉，固定微距对准下落轨迹，侧光照亮粉末",
    "原料来源", hook=True, needs="powder", angle="低角度仰拍",
)
STEAM_RISE = R(
    "steam_rise", "热气升腾", ("process", "hero"), "product", "特写", "固定机位",
    "杯口的热气缓缓升起并打着旋飘散，镜头固定，暗背景衬出亮边",
    "一缕热气停在杯口上方，逆光透亮",
    "特写：只拍杯口和上半部分，杯口在画面中下部，上方留出逆光的深色背景衬托热气",
    "杯子静置，热气持续升腾并舒展，镜头固定，暗背景让蒸汽在主光中清楚可见",
    "细节质感", hook=True, needs="hot", crop=True,
)
GARNISH_DROP = R(
    "garnish_drop", "点缀轻落", ("process",), "product", "特写", "固定机位",
    "几粒点缀轻落在商品顶部，轻弹后静止，镜头固定，柔光照出颗粒纹理",
    "点缀安静地停在顶部，和照片里的位置一致",
    "大特写：只拍商品顶部，顶部占满画面宽度并位于画面下半部，上方留出点缀落下的空间",
    "点缀缓缓落在商品顶部，商品本体保持原样，镜头固定，柔光照亮点缀的落点",
    "点缀细节", risk="mid", needs="garnish", crop=True, angle="斜俯拍 45°",
)

# ---------------------------------------------------------------- dessert / bakery pack
SUGAR_DUST = R(
    "sugar_dust", "糖粉轻撒", ("process",), "product", "特写", "固定机位",
    "细糖粉从上方轻轻飘落到甜品表面，镜头固定，粉末在光里闪着细小亮点",
    "糖粉薄薄地落在表面，纹理清晰",
    "大特写：只拍甜品表面，表面占满画面宽度，上方留出糖粉落下的空间",
    "糖粉缓缓飘落并覆盖表面，甜品本体形状保持不变，镜头固定，柔光照出细碎亮点",
    "点缀细节", risk="mid", crop=True, angle="斜俯拍 45°",
)

SHOP_DOORWAY = R(
    "shop_doorway", "推门迎客", ("process",), "none", "环境全景", "缓慢前移",
    "镜头从半开的门边缓缓向内移动，室内暖光逐渐映亮地面",
    "门框留在画面一侧，店内的暖光占据中心",
    "从无字木门边平视室内，只露门框、地面和模糊陈设，不出现店招、门牌或商品",
    "一个连续机位缓缓向门内平移，半开的门保持不动，暖光与门框产生柔和视差",
    "迎客氛围",
)
SHOP_PREP = R(
    "shop_prep", "备货台掠过", ("process",), "none", "中景", "缓慢平移",
    "镜头沿整理好的备货台平移，前景的空托盘和纸袋依次掠过",
    "画面停在整齐的空托盘与备货台面",
    "略俯拍开店前的备货台，只有整齐的空托盘、夹子和素色纸袋，不出现成品或人手",
    "镜头从空托盘向待用纸袋缓缓横移，物品保持静止，清晨侧光划过台面",
    "备货氛围", angle="斜俯拍 45°",
)
SHOP_QUIET = R(
    "shop_quiet", "开门前的窗光", ("process",), "none", "环境全景", "固定机位",
    "清晨窗光照进还没迎客的小店，椅边的树影轻轻移动",
    "窗光落在空椅和干净的地面上，画面安静",
    "清晨的店内空镜，拍窗边空椅和低斜光线，不出现人物、商品、钟表或日期文字",
    "保持固定机位，地面上的树影轻轻晃动，空椅与窗框保持原位",
    "预告氛围",
)
OVERHEAD_PRODUCT = R(
    "overhead_product", "俯拍完整商品", ("hero", "process"), "product", "中近景", "轻微平移",
    "俯拍完整商品，镜头轻微横移，保留原有容器和数量",
    "商品居中，原图里的摆放方式和轮廓清晰可见",
    "垂直俯拍，完整商品和容器边缘全部入画，只保留照片已有的份数、包装和摆放",
    "保持商品、份数与包装静止，镜头在台面上方短距离横移，光线自然过渡",
    "完整商品", angle="垂直俯拍",
)
# ---------------------------------------------------------------- dessert and retail packs
PASTRY_FLAKES = R(
    "pastry_flakes", "酥皮纹理微移", ("process",), "product", "微距特写", "缓慢平移",
    "酥皮保持原样，镜头贴着已有的层叠边缘横移，柔光依次照亮纹理",
    "焦点停在酥皮的层叠边缘，碎屑和商品都保持原位",
    "从桌面近处拍可见的酥皮边缘，只截取照片里原有的纹理，保留真实烘烤颜色",
    "微距镜头沿酥皮边缘缓慢横移，商品静置，酥皮不剥落",
    "酥皮层次", needs="flaky_pastry", crop=True,
)
DESSERT_SLICE = R(
    "dessert_slice", "切面层次横移", ("process",), "product", "特写", "缓慢平移",
    "沿照片已有的切面匀速横移，依次拍清可见的层次和孔隙",
    "镜头停在切面最清晰的位置，份量与形状保持原样",
    "从切面正前方拍已切开的局部，切口朝镜头，后景虚化",
    "镜头贴着可见切面平移，保留原有夹层、厚度和形状，不产生新的切口",
    "切面结构", hook=True, needs="dessert_cut", crop=True,
)
DESSERT_SURFACE = R(
    "dessert_surface", "甜品表面移焦", ("process",), "product", "微距特写", "固定机位",
    "镜头固定，焦点从甜品近端移到表面中部，已有的纹理逐渐清晰",
    "焦点停在原有表面，甜品和所有点缀保持原位",
    "斜俯拍甜品原有表面的局部，近端纹理清晰，其余区域保持浅景深",
    "固定机位，只做一次缓慢移焦，保留已有的纹理、点缀和颜色",
    "表面细节", crop=True, angle="斜俯拍 45°",
)
DESSERT_OVERHEAD = R(
    "dessert_overhead", "俯拍完整甜点", ("hero",), "product", "中近景", "缓慢下探",
    "从正上方缓慢下降，完整呈现甜点原有摆放与轮廓",
    "甜点轮廓完整，原有的摆放与承托物依然可见",
    "垂直俯拍，完整甜点居中，保留照片原有的摆放和承托物，四周留有余量",
    "相机垂直缓慢下降，主体保持完整，保留原有承托物和摆放方向",
    "完整甜点", angle="垂直俯拍",
)
DESSERT_SIDE_LIGHT = R(
    "dessert_side_light", "甜点侧逆光展示", ("hero",), "product", "中近景", "缓慢平移",
    "沿桌缘从斜侧面平移，柔和侧光逐渐勾出整份甜点的轮廓",
    "整份甜点清晰，轮廓和原来的摆放方式都能看见",
    "低机位侧拍完整甜点，柔和侧逆光勾亮边缘，背景干净",
    "相机沿桌缘小幅直线滑动，甜点保持完整静置，光线和摆放不变",
    "轮廓厚度", angle="低角度仰拍",
)
DESSERT_OUTRO = R(
    "dessert_outro", "甜品桌面留白", ("outro",), "product", "环境全景", "固定机位",
    "甜品在画面下半部保持静置，桌面上的柔光慢慢移开",
    "完整甜品留在下方，上方空出干净的位置",
    "斜俯拍完整甜品和桌面，保留原有承托物，上方约 45% 留白",
    "镜头固定，桌面光影轻轻变化，完整甜品维持原样并始终位于下半部",
    "甜品收尾", angle="斜俯拍 45°",
)
PRODUCT_EDGE = R(
    "product_edge", "商品边缘近拍", ("process",), "product", "微距特写", "缓慢平移",
    "沿商品照片已有的一条边缘匀速横移，表面与轮廓交接处逐渐变清楚",
    "边缘细节清晰，商品保持原来的形状与颜色",
    "斜侧大特写，只拍原商品表面和边缘交接的一段，不新增零件或装饰",
    "微距镜头沿原有边缘平稳移动，商品材质、轮廓和结构保持不变",
    "边缘做工", hook=True, crop=True, angle="斜俯拍 45°",
)
PRODUCT_MATERIAL = R(
    "product_material", "材质柔光扫过", ("process",), "product", "特写", "固定机位",
    "商品静置，柔和高光缓缓扫过照片已有的表面纹理",
    "高光停在表面一侧，原色与质地依然可辨",
    "平视特写，画面只放大已有材质细节，侧光柔和且保留商品原色",
    "保持机位和商品固定，只有柔和高光缓缓扫过，避免把哑光材质变成镜面",
    "原有材质", crop=True,
)
PRODUCT_OVERHEAD = R(
    "product_overhead", "俯拍陈列全貌", ("hero",), "product", "中近景", "缓慢平移",
    "在上方缓缓平移，把同一件完整商品及其周围的陈列台面一同带入画面",
    "商品处于画面中央，原有的包装与摆放方向清晰",
    "垂直俯拍完整商品，保持原有包装和摆放方向，四周留出短距平移空间",
    "俯拍机位短距离平滑横移，保持同一件商品、包装与摆放方向不变",
    "陈列全貌", angle="垂直俯拍",
)
PRODUCT_FRONT_SLIDE = R(
    "product_front_slide", "正面平移展示", ("hero",), "product", "中近景", "缓慢平移",
    "镜头在商品正前方短距横移，让完整正面与背景之间产生轻微视差",
    "正面保持清楚，商品轮廓完整居中",
    "从与商品等高的位置拍正面，完整轮廓入画，背景简洁",
    "镜头平行于正面缓慢横移，不转动商品，不补绘背面、零件或包装内容",
    "商品正面",
)
PRODUCT_CONTEXT = R(
    "product_context", "商品陈列带环境", ("process",), "product", "环境全景", "缓慢推近",
    "从商品所在的整洁陈列环境缓缓推近，主体逐渐从柔和的背景中突出",
    "原商品完整，背景陈设轻微虚化",
    "平视广角拍完整商品与周围陈列空间，邻近留空，避免生成同款副本",
    "相机连续缓慢推近，同一件商品完整保持静止，背景不增加文字与同款商品",
    "陈列环境",
)
PRODUCT_CLEAN_OUTRO = R(
    "product_clean_outro", "商品净背景定格", ("outro",), "product", "环境全景", "固定机位",
    "商品静置，镜头保持稳定，侧面的柔光轻微转淡",
    "原商品完整位于下半部，上方保留统一的净背景",
    "平视远拍，原商品在画面下半部，背景简洁，上方约 45% 留白",
    "固定机位，商品及原有包装保持不变，柔和光线逐渐平稳，留白保持干净",
    "商品信息留白",
)

# Saved storyboards and custom templates may still refer to retired built-in shots by ID.
TEMPLATE_SCENES = (SHOP_DOORWAY, SHOP_PREP, SHOP_QUIET)
TEMPLATE_RECIPES = (*TEMPLATE_SCENES, OVERHEAD_PRODUCT)

PACKS: dict[str, tuple[Recipe, ...]] = {
    "drink": (
        BROWN_SUGAR_DRIP, PEARL_DROP, MILK_MARBLING, MILK_TEA_ICE_DROP,
        MATCHA_WHISK, BREW_EXTRACT, FRESH_PREP, POUR_LAYER, BAR_HERO, WINDOW_HOLD,
        ICE_DROP, FRUIT_SPLASH, LAYER_REVEAL, POWDER_FALL, CONDENSATION, MACRO_PUSH, STEAM_RISE,
        ICE_FLOAT, GARNISH_DROP, INGREDIENT_MACRO, SCENE_WINDOW, LIGHT_SWEEP,
        HAND_PICKUP, ORBIT, PULL_BACK_OUTRO, STILL_OUTRO,
    ),
    "dessert": (
        PASTRY_FLAKES, DESSERT_SLICE, DESSERT_SURFACE, DESSERT_OVERHEAD, DESSERT_SIDE_LIGHT, DESSERT_OUTRO,
        MACRO_PUSH, SUGAR_DUST, STEAM_RISE, INGREDIENT_MACRO, BAR_HERO, WINDOW_HOLD, LIGHT_SWEEP,
        HAND_PICKUP, ORBIT, PULL_BACK_OUTRO, STILL_OUTRO,
    ),
    "generic": (
        PRODUCT_EDGE, PRODUCT_MATERIAL, PRODUCT_OVERHEAD, PRODUCT_FRONT_SLIDE, PRODUCT_CONTEXT, PRODUCT_CLEAN_OUTRO,
        MACRO_PUSH, INGREDIENT_MACRO, BAR_HERO, WINDOW_HOLD, LIGHT_SWEEP, HAND_PICKUP, ORBIT, PULL_BACK_OUTRO, STILL_OUTRO,
    ),
}
BY_ID: dict[str, Recipe] = {r.id: r for pack in PACKS.values() for r in pack}
BY_ID.update((r.id, r) for r in TEMPLATE_RECIPES)
DRINK_HOOKS = {ICE_DROP.id, FRUIT_SPLASH.id}
CRAFT_HOOKS = {
    MATCHA_WHISK.id, BREW_EXTRACT.id, FRESH_PREP.id, POUR_LAYER.id,
    BROWN_SUGAR_DRIP.id, PEARL_DROP.id, MILK_MARBLING.id, MILK_TEA_ICE_DROP.id,
}
PARTIAL_DRINKS = {POUR_LAYER.id, BROWN_SUGAR_DRIP.id, PEARL_DROP.id, MILK_MARBLING.id, MILK_TEA_ICE_DROP.id}
HAND_SHOTS = {HAND_PICKUP.id, WINDOW_HOLD.id}
RECIPE_SFX = {
    ICE_DROP.id: ("ice_clink", 0.3),
    MILK_TEA_ICE_DROP.id: ("ice_clink", 0.3),
    FRUIT_SPLASH.id: ("splash", 0.3),
    POUR_LAYER.id: ("splash", 0.2),
    FRESH_PREP.id: ("splash", 0.3),
    BREW_EXTRACT.id: ("splash", 0.3),
    ICE_FLOAT.id: ("ice_clink", 1.3),
    HAND_PICKUP.id: ("glass_lift", 1.0),
    WINDOW_HOLD.id: ("glass_lift", 0.8),
}
# Safe fallback per role when the storyboard picked nothing usable.
DEFAULT_FOR_ROLE = {"process": ("ingredient_macro", "macro_push", "light_sweep"),
                    "hero": ("bar_hero", "light_sweep", "orbit"),
                    "outro": ("pull_back_outro", "still_outro")}

_DRINK_WORDS = ("咖啡", "拿铁", "茶", "饮", "奶", "果汁", "汽水", "酒", "美式", "可可", "摩卡", "冰沙", "气泡")
_DESSERT_WORDS = ("蛋糕", "甜品", "面包", "烘焙", "冰淇淋", "雪糕", "布丁", "慕斯", "挞", "泡芙", "饼干", "可颂", "甜点", "点心")
_FRUIT_WORDS = ("柠檬", "香橙", "甜橙", "橙子", "橙", "葡萄", "草莓", "芒果", "水蜜桃", "桃", "西柚", "青提", "果肉", "果粒")
# "核桃" (walnut) and "桃酥" (a cookie) are not fruit.
_FRUIT = re.compile("|".join(w if w != "桃" else "(?<!核)桃(?!酥)" for w in _FRUIT_WORDS))
_FRUIT_ALIASES = {"香橙": "橙", "甜橙": "橙", "橙子": "橙", "水蜜桃": "桃"}
_NEGATED_FRUIT = re.compile(
    r"(?:不添加|不使用|不含有?|不加|没(?:有)?|看不到|未见|未添加|无)"
    r"(?:明显的?|可见的?|任何|新鲜|鲜切|真实的?|额外的?)*"
    rf"(?:(?:{_FRUIT.pattern})(?:、|和|或|及)?)*$"
)
_ABSENT_FRUIT = re.compile(r"(?:不含|不加|没有|看不到|未见|无)(?:可见的?|新鲜|任何)?(?:水果|鲜果|果片)")
_LAYER_WORDS = re.compile(r"渐变分层|上下(?:两|多)层|颜色渐变|分层|渐变|层次")
_DESSERT_CUT_WORDS = re.compile(r"切面|截面|剖面")
_FLAKY_PASTRY_WORDS = re.compile(r"酥皮|可颂|羊角面包")
_POWDER_WORDS = re.compile(r"抹茶|可可|咖啡粉|肉桂|黑芝麻|紫薯粉|芋头粉|豆乳粉|奶粉|茶粉|巧克力粉|粉末")
_NEGATED_TRAIT = re.compile(
    r"(?:不添加|不使用|不含有?|不加|不呈现|没有|看不出|看不到|未见|无)"
    r"(?:明显的?|清晰的?|可见的?|任何|额外的?)*$"
)
_NEGATED_TRAIT_END = re.compile(r"(?:不明显|不清晰|看不出|看不到|不可见|不存在)")


def fruit_detail(brief) -> str:
    features = getattr(brief, "visual_features", "") or ""
    named = getattr(brief, "name", "") or ""
    absent = set()
    visible = []
    for match in _FRUIT.finditer(features):
        if _NEGATED_FRUIT.search(features[:match.start()]):
            absent.add(_FRUIT_ALIASES.get(match[0], match[0]))
        elif not features[match.end():].startswith(("色", "黄色", "红色", "香味", "香精")):
            visible.append(match[0])
    named_fruit = next((m[0] for m in _FRUIT.finditer(named)
                        if _FRUIT_ALIASES.get(m[0], m[0]) not in absent
                        and not _NEGATED_FRUIT.search(named[:m.start()])
                        and not named[m.end():].startswith(("色", "香味", "香精"))), "")
    if visible:
        return next((word for word in visible if word not in {"果肉", "果粒"}), named_fruit or visible[0])
    if absent.intersection({"果肉", "果粒"}) or _ABSENT_FRUIT.search(features):
        return ""
    return named_fruit


def _trait_mentions(text: str, words: re.Pattern[str]):
    previous_end = 0
    previous_absent = False
    for m in words.finditer(text):
        before = text[:m.start()]
        after = text[m.end():]
        continued_list = previous_absent and re.fullmatch(r"(?:粉|的)?\s*(?:、|或|及|和)\s*", before[previous_end:])
        absent = bool(_NEGATED_TRAIT.search(before) or _NEGATED_TRAIT_END.match(after) or continued_list)
        yield m[0], absent
        previous_end, previous_absent = m.end(), absent


def powder_detail(brief) -> str:
    features = getattr(brief, "visual_features", "") or ""
    mentions = list(_trait_mentions(features, _POWDER_WORDS))
    for word, absent in mentions:
        if not absent:
            return word
    excluded = {word for word, absent in mentions if absent}
    if "粉末" in excluded:
        return ""
    name = getattr(brief, "name", "") or ""
    ingredients = getattr(brief, "ingredients", None) or []
    return next((word for item in (*ingredients, name) for word, absent in _trait_mentions(item, _POWDER_WORDS)
                 if not absent and word not in excluded), "")


def is_milk_tea(brief) -> bool:
    text = f"{getattr(brief, 'category', '')}{getattr(brief, 'name', '')}"
    return bool(re.search(r"奶茶|鲜奶茶|珍珠.{0,4}(?:奶|乳)|(?:奶|乳).{0,4}珍珠|波霸奶|黑糖鲜奶", text))


def pack_for(brief) -> str:
    name = getattr(brief, "name", "") or ""
    text = f"{getattr(brief, 'category', '')}{name}"
    if any(w in name for w in _DESSERT_WORDS):
        return "dessert"
    if is_milk_tea(brief):
        return "drink"
    if any(w in text for w in _DESSERT_WORDS):
        return "dessert"
    if any(w in text for w in _DRINK_WORDS):
        return "drink"
    return "generic"


def _has_ice(brief) -> bool:
    features = getattr(brief, "visual_features", "") or ""
    name = getattr(brief, "name", "") or ""
    if re.search(r"去冰|无冰|(?:没(?:有)?|不)(?:加|含|放|见)?冰", features):
        return False
    return "冰块" in features or ("冰" in name and "冰沙" not in name)


def _traits(brief) -> set[str]:
    vf = getattr(brief, "visual_features", "") or ""
    name = f"{getattr(brief, 'name', '')}{getattr(brief, 'category', '')}"
    ingredients = "、".join(getattr(brief, "ingredients", None) or [])
    all_text = f"{name} {vf} {ingredients}"
    t = set()
    if _has_ice(brief):
        t.add("iced")
    if "水珠" in vf and not any(n in vf for n in ("无水珠", "杯壁无", "没有水珠")):
        t.add("iced")
    negative_steam = re.search(r"(?:无|没(?:有)?|看不到|未见|不冒)[^，。；;]{0,4}热气", vf)
    if not negative_steam and ("热" in name or "热气" in vf):
        t.add("hot")
    if any(w in vf for w in ("点缀", "撒有", "装饰", "颗粒", "碎屑", "香草", "薄荷", "糖粉", "可可粉")):
        t.add("garnish")
    if fruit_detail(brief):
        t.add("fruit")
    if any(not absent for _, absent in _trait_mentions(vf, _LAYER_WORDS)):
        t.add("layered")
    if any(not absent for _, absent in _trait_mentions(vf, _DESSERT_CUT_WORDS)):
        t.add("dessert_cut")
    pastry_mentions = list(_trait_mentions(vf, _FLAKY_PASTRY_WORDS))
    if any(not absent for _, absent in (pastry_mentions or _trait_mentions(name, _FLAKY_PASTRY_WORDS))):
        t.add("flaky_pastry")
    if powder_detail(brief):
        t.add("powder")
    if "抹茶" in all_text and not re.search(r"(?:不含|无|没有)抹茶", all_text):
        t.add("matcha")
    if (
        any(w in all_text for w in ("咖啡", "美式", "浓缩", "摩卡", "澳白", "冷萃"))
        or ("拿铁" in all_text and "抹茶" not in all_text and "红茶" not in all_text)
    ):
        t.add("coffee")
    if is_milk_tea(brief):
        if any(word in name + ingredients for word in ("珍珠", "波霸", "粉圆")):
            t.add("pearl_tea")
        if "黑糖" in name + ingredients:
            t.add("brown_sugar_tea")
            if any(word in name + ingredients for word in ("鲜奶", "牛奶")):
                t.add("black_sugar_milk")
        if _has_ice(brief):
            t.add("iced_milk_tea")
    return t


def recipes_for(brief, has_photo: bool = True, shot_count: int = 4) -> list[Recipe]:
    traits = _traits(brief)
    out = []
    for r in PACKS[pack_for(brief)]:
        # A lone syrup drip on an empty cup reads as odd rather than appetizing; brown-sugar drinks
        # tell the craft with pearls and milk marbling instead. The recipe stays in the library.
        if r is BROWN_SUGAR_DRIP or r.min_shots > shot_count:
            continue
        if r.needs and r.needs not in traits:
            continue
        if r.needs == "hot" and "iced" in traits:
            continue
        if r in (ICE_DROP, ICE_FLOAT) and not _has_ice(brief):
            continue
        if r.ref_mode == "product" and not has_photo:
            continue
        out.append(r)
    return out


def menu_text(recipes: list[Recipe]) -> str:
    lines = []
    for r in recipes:
        roles = "/".join(r.roles)
        mode_tag = "【不锁原图·自由拍工艺/场景】" if r.ref_mode == "none" else "【锁商品原图·换机位展示】"
        tag = "（优先用于第 1 镜）" if r.id in CRAFT_HOOKS else ("（适合开场）" if r.hook else "")
        if r.risk != "low":
            tag += "（较难）"
        lines.append(f"- {r.id}｜{r.name}{mode_tag}{tag}｜信息任务：{r.job}｜可用于 {roles}｜{r.scale}·{r.angle}·{r.camera}｜{r.action}")
    return "\n".join(lines)


def drink_plan(recipes: list[Recipe], count: int, preferred: list[str] | None = None, *,
               prefer_shots: bool = False) -> list[Recipe]:
    """Story-driven commercial arc: craft/process (non-product) first -> faithful product hero/lifestyle -> clean outro."""
    if not any("hero" in r.roles for r in recipes):
        recipes = [*recipes, LIGHT_SWEEP, STILL_OUTRO]
    preferred = preferred or [""] * count
    process = [r for r in recipes if "process" in r.roles] or list(recipes)
    used: list[Recipe] = []

    def pick(candidates: list[Recipe], priorities: tuple[str, ...], prefer_safe: bool = False) -> Recipe:
        pool = candidates or list(recipes)
        used_jobs = {r.job for r in used}
        chosen = min(pool, key=lambda r: (
            r.job in used_jobs, r in used,
            prefer_safe and r.risk != "low",
            priorities.index(r.id) if r.id in priorities else len(priorities),
        ))
        used.append(chosen)
        return chosen

    heroes_pool = [r for r in recipes if "hero" in r.roles and not r.crop] or list(recipes)
    outros_pool = [r for r in recipes if "outro" in r.roles] or list(recipes)
    if count <= 2:
        hero = pick(heroes_pool, (preferred[-2], BAR_HERO.id, LIGHT_SWEEP.id, ORBIT.id))
        outro = pick(outros_pool, (preferred[-1], PULL_BACK_OUTRO.id, STILL_OUTRO.id))
        return [hero, outro]

    # 1) Opening hook: prefer non-product craft/ingredient shots so the film opens like a real commercial, not a static photo
    opening_priorities = (
        BROWN_SUGAR_DRIP.id, PEARL_DROP.id, MILK_TEA_ICE_DROP.id,
        preferred[0] if preferred[0] in CRAFT_HOOKS else "",
        MATCHA_WHISK.id, BREW_EXTRACT.id, FRESH_PREP.id,
        POUR_LAYER.id, POWDER_FALL.id, INGREDIENT_MACRO.id,
        ICE_DROP.id, FRUIT_SPLASH.id, STEAM_RISE.id, MACRO_PUSH.id,
    )
    opening_candidates = [r for r in process if r.hook] or process
    opening = pick(opening_candidates, opening_priorities)

    # 2) Hero & Outro: reserve distinct product shots with fresh café framing
    if count >= 5 and any(r.id == WINDOW_HOLD.id for r in heroes_pool) and any(r.id == BAR_HERO.id for r in process):
        # 5-shot commercial arc: craft -> process -> bar_hero -> window_hold -> pull_back_outro
        hand = HAND_PICKUP if preferred[-2] == HAND_PICKUP.id or opening.id == BROWN_SUGAR_DRIP.id else WINDOW_HOLD
        hero = pick(heroes_pool, (hand.id, BAR_HERO.id, LIGHT_SWEEP.id))
    else:
        hero = pick(heroes_pool, (preferred[-2], BAR_HERO.id, LIGHT_SWEEP.id, ORBIT.id))
    outro = pick(outros_pool, (preferred[-1], PULL_BACK_OUTRO.id, STILL_OUTRO.id))

    # 3) Second process shot (count >= 4): dynamic pour/layering or fresh material detail
    feature = None
    if count >= 4:
        feature_priorities = (
            MILK_MARBLING.id, PEARL_DROP.id, MILK_TEA_ICE_DROP.id,
            POUR_LAYER.id, FRESH_PREP.id, INGREDIENT_MACRO.id, POWDER_FALL.id,
            LAYER_REVEAL.id, ICE_FLOAT.id, CONDENSATION.id,
        )
        feature_pool = [r for r in process if r.id in feature_priorities and r not in used] or [r for r in process if r not in used]
        feature = pick(feature_pool, feature_priorities)

    # 4) Extra middle shots (count >= 5): bar hero showcase / lifestyle / café atmosphere
    extras = []
    details = [r for r in process if r.id not in DRINK_HOOKS]
    for index in range(2, count - 2):
        extras.append(pick(
            details,
            (preferred[index], BAR_HERO.id, SCENE_WINDOW.id, WINDOW_HOLD.id, HAND_PICKUP.id,
             PEARL_DROP.id, MILK_TEA_ICE_DROP.id, INGREDIENT_MACRO.id, CONDENSATION.id,
             MACRO_PUSH.id, POWDER_FALL.id, GARNISH_DROP.id),
            prefer_safe=any(r.risk != "low" for r in used),
        ))
    plan = [opening, *([feature] if feature else []), *extras, hero, outro]
    if prefer_shots:
        # Start with the template's sequence, keeping the usual drink plan for inapplicable shots.
        by_id = {recipe.id: recipe for recipe in recipes}
        pools = [process] * (count - 2) + [heroes_pool, outros_pool]
        for index, (recipe_id, pool) in enumerate(zip(preferred, pools)):
            recipe = by_id.get(recipe_id)
            if recipe in pool and (index == 0 or recipe_id not in DRINK_HOOKS):
                plan[index] = recipe
    return ensure_variety(plan, recipes, ["process"] * (count - 2) + ["hero", "outro"])


def framing(recipe: Recipe) -> tuple[str, str]:
    """Compare shot sizes by the amount in frame, grouping synonymous labels."""
    scale = recipe.scale
    if "微距" in scale:
        scale = "微距"
    elif "中" in scale:
        scale = "中景"
    elif "全" in scale:
        scale = "全景"
    else:
        scale = "特写"
    return scale, recipe.angle


def alternate_angle(recipe: Recipe | None, neighbors: list[Recipe]) -> str:
    scale, angle = framing(recipe) if recipe else ("", "平视")
    blocked = {other.angle for other in neighbors if framing(other)[0] == scale} | {angle}
    options = ("平视", "斜俯拍 45°", "低角度仰拍", "垂直俯拍")
    return next((option for option in options if option not in blocked), "平视侧拍")


def is_ingredient_or_craft(recipe: Recipe) -> bool:
    return recipe.ref_mode == "none" and recipe not in (SCENE_WINDOW, *TEMPLATE_SCENES)


def ensure_variety(plan: list[Recipe], recipes: list[Recipe], roles: list[str], *, require_craft: bool = True) -> list[Recipe]:
    """Keep the preferred sequence wherever it can meet the coverage rules."""
    if len(plan) < 3:
        return plan
    pools = [[recipe for recipe in recipes if role in recipe.roles] or [preferred]
             for role, preferred in zip(roles, plan)]
    needs_craft = require_craft and any(role == "process" and any(map(is_ingredient_or_craft, pool))
                                        for role, pool in zip(roles, pools))

    def complete(chosen: list[Recipe], scales: set[str], has_craft: bool, risky: bool) -> list[Recipe] | None:
        i = len(chosen)
        if i == len(plan):
            return chosen if len(scales) >= 3 and (has_craft or not needs_craft) else None
        if len(scales) + len(plan) - i < 3:
            return None
        previous = framing(chosen[-1]) if chosen else None
        candidates = sorted(pools[i], key=lambda r: (r != plan[i], r in chosen, framing(r)[0] in scales))
        for recipe in candidates:
            signature = framing(recipe)
            if signature == previous or (risky and recipe.risk != "low"):
                continue
            result = complete(
                [*chosen, recipe], scales | {signature[0]},
                has_craft or (roles[i] == "process" and is_ingredient_or_craft(recipe)),
                risky or recipe.risk != "low",
            )
            if result is not None:
                return result
        return None

    return complete([], set(), False, False) or plan


def bind(shot: dict, recipe: Recipe) -> None:
    shot.update(recipe=recipe.id, ref_mode=recipe.ref_mode, camera_scale=recipe.scale,
                camera_movement=recipe.camera, primary_action=recipe.action, end_state=recipe.end_state)


def apply(shots: list[dict], recipes: list[Recipe]) -> None:
    """Bind each storyboard shot to a recipe and take camera/action/end-state from it.

    The LLM's narration, subtitle and scene description are kept; the motion is the recipe's, so every
    shot uses an action that keeps the product intact and that video models render reliably.
    """
    if not recipes:
        return
    allowed = {r.id: r for r in recipes}
    used: set[str] = set()
    plan = []
    roles = []
    for s in shots:
        role = s.get("shot_type") or "process"
        r = allowed.get((s.get("recipe") or "").strip())
        if not r or role not in r.roles:
            preferred = DEFAULT_FOR_ROLE.get(role, ())
            r = next(
                (allowed[i] for i in preferred if i in allowed and i not in used),
                next((x for x in recipes if role in x.roles and x.id not in used),
                     next((x for x in recipes if role in x.roles), None)),
            )
        if not r:
            s["recipe"] = ""
            r = recipes[0]
        used.add(r.id)
        plan.append(r)
        roles.append(role)
    for shot, recipe in zip(shots, ensure_variety(plan, recipes, roles)):
        bind(shot, recipe)


def get(recipe_id: str | None) -> Recipe | None:
    return BY_ID.get(recipe_id or "")


def allows_short_opening(recipe_id: str | None, index: int, ref_mode: str) -> bool:
    recipe = get(recipe_id)
    # Saved hooks from before the product reference was added can still be two seconds long.
    return bool(index == 0 and recipe and recipe.id in DRINK_HOOKS and ref_mode in ("product", "none"))
