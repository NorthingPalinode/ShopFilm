"""Business operations shared by API routes and the autopilot ("一键导演")."""
from __future__ import annotations

import asyncio
import io
import math
import shutil

from fastapi import HTTPException
from PIL import Image, ImageDraw, ImageOps
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import MAX_SHOT_SECONDS, MIN_SHOT_SECONDS, STORAGE_DIR
from ..db import session_scope
from ..models import CreativeBrief, ExportJob, GenerationTask, MediaAsset, Project, ProductBrief, Shot, iso, new_id, now
from ..framing import LANDSCAPE, PORTRAIT, compose_for_ratio, frame_size
from . import director, journal, model_registry, poster, product_photo, shop, shot_recipes, templates
from .bootstrap_assets import DEMO_DIR
from .media import abs_path, fit_cover, register_asset, short_hash
from .providers import get_image_provider, get_tts_provider, get_video_provider
from .providers.image import IMAGE_TEXT_REJECTION, image_request_id, image_text_rejected
from .render import FPS, MAX_TEMPO, MAX_TOTAL, MIN_TOTAL, VOICE_LEAD, VOICE_TAIL
from .subtitles import CAPTION_VERSION
from .worker import active_video_asset, cached_voice, keyframe_hash, new_seed, save_voice, synthesize_voice, video_too_short, voice_tag, worker

EDITABLE_SHOT_FIELDS = {
    "title", "duration_sec", "camera_scale", "camera_movement", "visual_description_zh", "director_intent_zh",
    "narration_text", "subtitle_text", "overlay_badge_text", "keyframe_prompt", "video_prompt",
}
CAMPAIGN_GOALS = {"new_launch": "新品上市", "promotion": "限时促销", "seasonal": "节日活动", "visit": "探店打卡", "opening": "开业宣传"}
BRIEF_FIELDS = {"shop_name", "name", "category", "price_text", "promo_text", "selling_points", "ingredients", "visual_features"}


# ================================================================ lookups
def get_project(db: Session, pid: str) -> Project:
    p = db.get(Project, pid)
    if not p:
        raise HTTPException(404, "项目不存在")
    return p


def get_shot(db: Session, sid: str) -> Shot:
    s = db.get(Shot, sid)
    if not s:
        raise HTTPException(404, "镜头不存在")
    return s


def selected_concept(db: Session, p: Project) -> CreativeBrief | None:
    return db.get(CreativeBrief, p.selected_concept_id) if p.selected_concept_id else None


def project_shots(db: Session, p: Project) -> list[Shot]:
    if not p.selected_concept_id:
        return []
    return list(db.scalars(select(Shot).where(Shot.concept_id == p.selected_concept_id).order_by(Shot.order_index)))


def product_images(db: Session, p: Project) -> list[MediaAsset]:
    return list(db.scalars(
        select(MediaAsset).where(MediaAsset.project_id == p.id, MediaAsset.asset_type == "product_image").order_by(MediaAsset.created_at)
    ))


def touch(p: Project):
    p.updated_at = now()


# ================================================================ step 1
def create_project(db: Session, title: str | None = None) -> Project:
    from ..guest_access import guest_session

    p = Project(title=title or "未命名项目", guest_session=guest_session.get())
    db.add(p)
    db.flush()
    db.add(ProductBrief(project_id=p.id))
    return p


def save_product_image(db: Session, p: Project, data: bytes) -> MediaAsset:
    try:
        im = Image.open(io.BytesIO(data))
        im = ImageOps.exif_transpose(im).convert("RGB")
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, f"无法识别的图片：{e}") from e
    im.thumbnail((2048, 2048))
    out = STORAGE_DIR / "uploads" / f"{p.id}_{new_id()}.jpg"
    out.parent.mkdir(parents=True, exist_ok=True)
    im.save(out, quality=92)
    return register_asset(db, p.id, "product_image", out, "upload")


def create_demo_project(db: Session) -> Project:
    demo = director.DEMO
    p = create_project(db, demo["project_title"])
    p.platform = demo["platform"]
    p.campaign_goal, p.is_demo = demo["campaign_goal"], True
    p.brief.raw_prompt = demo["raw_prompt"]
    form_fields = ("name", "category", "price_text", "promo_text", "selling_points")
    for field in form_fields:
        setattr(p.brief, field, demo["brief"][field])
    p.brief.field_sources = dict.fromkeys(form_fields, "user_form")
    for name in demo["images"]:
        src = DEMO_DIR / name
        if src.exists():
            save_product_image(db, p, src.read_bytes())
    return p


async def analyze(db: Session, p: Project, raw_prompt: str | None) -> ProductBrief:
    b = p.brief
    if raw_prompt is not None:
        b.raw_prompt = raw_prompt
    if not b.raw_prompt.strip():
        raise HTTPException(400, "请先用一句话描述你的商品和宣传想法")
    imgs_rows = product_images(db, p)
    images_ids = [a.id for a in imgs_rows]
    images = [abs_path(a) for a in imgs_rows]
    db.commit()
    fields, sources = await director.analyze(b.raw_prompt, [i for i in images if i])
    b = db.get(ProductBrief, b.id)
    prev_sources = dict(b.field_sources or {})
    for k, v in fields.items():
        if k not in BRIEF_FIELDS:
            continue
        previous_source = prev_sources.get(k)
        if (previous_source == "user_form" and getattr(b, k)) or (k == "shop_name" and previous_source == "user_edit"):
            sources[k] = previous_source
            continue
        setattr(b, k, v)
    b.field_sources = sources
    b.is_locked = False
    if b.name and p.title in ("未命名项目", ""):
        p.title = b.name
    facts = "，".join(x for x in [f"价格 {b.price_text}" if b.price_text else "", f"优惠「{b.promo_text}」" if b.promo_text else ""] if x)
    journal.log(db, p.id, 1, "analyze",
                f"认出了「{b.name}」：{(b.visual_features or '')[:46]}。" + (f"{facts}——只取自你的原话，不会编造。" if facts else "价格与优惠留空。"),
                asset_url(db, images_ids[0]) if images_ids else None)
    touch(p)
    return b


def update_brief(db: Session, p: Project, data: dict, lock: bool) -> ProductBrief:
    b = p.brief
    sources = dict(b.field_sources or {})
    changed = False
    for k in BRIEF_FIELDS:
        if k in data and data[k] is not None and data[k] != getattr(b, k):
            setattr(b, k, data[k])
            sources[k] = "user_edit"
            changed = True
    b.field_sources = sources
    if lock:
        if not b.name.strip():
            raise HTTPException(400, "商品名称不能为空")
        if changed or not b.is_locked:
            b.version += 1
        b.is_locked = True
        if p.stage == "input":
            p.stage = "concept"
    elif changed:
        b.is_locked = False
    touch(p)
    return b


# ================================================================ step 2
def _hex(c: str, fallback=(120, 90, 60)) -> tuple[int, int, int]:
    try:
        c = c.lstrip("#")
        return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]
    except Exception:  # noqa: BLE001
        return fallback


def _make_cover(db: Session, p: Project, concept: dict, index: int) -> MediaAsset | None:
    """Visually distinct cover per concept: different framing + palette grade + title typography."""
    from PIL import ImageEnhance, ImageFilter

    from .fonts import font, wrap_text

    imgs = product_images(db, p)
    if not imgs:
        return None
    W, H = (960, 540) if p.aspect_ratio == LANDSCAPE else (540, 720)
    palette = (concept.get("style_bible") or {}).get("palette") or ["#F3E6D3", "#C98B3A", "#4A3222"]
    src_asset = imgs[index % len(imgs)]
    with Image.open(abs_path(src_asset)) as src:
        src = src.convert("RGB")
        mode = index % 3
        if mode == 0:      # hero framing
            cover = fit_cover(src, (W, H))
        elif mode == 1:    # macro / appetite: punch in
            big = fit_cover(src, (int(W * 1.45), int(H * 1.45)))
            l, t = (big.width - W) // 2, int((big.height - H) * 0.38)
            cover = big.crop((l, t, l + W, t + H))
            cover = ImageEnhance.Contrast(cover).enhance(1.12)
        else:              # lifestyle: product smaller on a blurred, airy backdrop
            cover = fit_cover(src, (W, H)).filter(ImageFilter.GaussianBlur(18))
            cover = ImageEnhance.Brightness(cover).enhance(1.12)
            inner = src.copy()
            inner.thumbnail((int(W * 0.72), int(H * 0.62)))
            cover.paste(inner, ((W - inner.width) // 2, int(H * 0.16)))
    # palette grade: soft tint with the accent colour
    tint = Image.new("RGB", (W, H), _hex(palette[1 if len(palette) > 1 else 0]))
    cover = Image.blend(cover, tint, 0.16 if index % 3 != 1 else 0.1)
    d = ImageDraw.Draw(cover, "RGBA")
    lum = lambda c: 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]  # noqa: E731
    dark = min((_hex(c) for c in palette), key=lum)
    if lum(dark) > 90:
        dark = (52, 36, 26)
    for y in range(H // 2, H):  # bottom gradient for the title
        a = int(215 * ((y - H / 2) / (H / 2)) ** 1.4)
        d.line([(0, y), (W, y)], fill=dark + (a,))
    tag = (concept.get("tag") or "").strip()
    if tag:
        tf = font(22, "bold")
        tw = tf.getlength(tag)
        d.rounded_rectangle([20, 20, 20 + tw + 28, 58], radius=19, fill=(255, 255, 255, 225))
        d.text((34, 25), tag, font=tf, fill=dark + (255,))
    title_f = font(50, "black")
    lines = wrap_text(concept.get("title") or "", title_f, W - 56)[:2]
    hook_f = font(21, "medium")
    hook = wrap_text((concept.get("hook") or "").replace("开场 3 秒：", ""), hook_f, W - 56)[:2]
    y = H - 34 - len(hook) * 30 - len(lines) * 62
    for ln in lines:
        d.text((28, y), ln, font=title_f, fill=(255, 255, 255, 255))
        y += 62
    for ln in hook:
        d.text((28, y + 6), ln, font=hook_f, fill=(255, 255, 255, 215))
        y += 30
    for i, c in enumerate(palette[:4]):  # palette dots, top-right
        x = W - 30 - i * 30
        d.ellipse([x - 11, 28, x + 11, 50], fill=_hex(c) + (255,), outline=(255, 255, 255, 255), width=2)
    out = STORAGE_DIR / "covers" / f"{p.id}_{short_hash(concept.get('title'), palette, src_asset.id, index, W, H, 2)}.jpg"
    out.parent.mkdir(parents=True, exist_ok=True)
    cover.save(out, quality=88)
    return register_asset(db, p.id, "cover", out, "pillow")


async def generate_concepts(db: Session, p: Project, refine: str = "") -> list[CreativeBrief]:
    b = p.brief
    if not b.is_locked:
        raise HTTPException(400, "请先确认并锁定商品事实")
    last_round = db.scalar(select(func.max(CreativeBrief.round_no)).where(CreativeBrief.project_id == p.id)) or 0
    previous = list(db.scalars(select(CreativeBrief).where(CreativeBrief.project_id == p.id, CreativeBrief.round_no == last_round)))
    db.commit()
    template = templates.find(p.template_id)
    if template:
        summary = f"以{b.name}为主角，按模板镜头顺序宣传{CAMPAIGN_GOALS.get(p.campaign_goal, '新品上市')}。"
        if refine.strip():
            summary += f"商家希望{refine.strip()[:180]}。"
        items = [{
            "title": template["title"], "tag": "模板", "is_recommended": True,
            "theme": template["description"], "hook": f"从{b.name}的细节开场",
            "script_summary": summary, "duration_sec": templates.duration_for(p.target_shot_count or template["shot_count"]),
            "style_bible": p.style_override or template["style_bible"],
            "audio_tone": template["style_bible"]["pace"], "director_rationale": "按模板定下镜头、光线和音乐，商品信息来自事实锁。",
        }]
    else:
        items = await director.generate_concepts(b, "抖音 + 小红书", refine, previous, CAMPAIGN_GOALS.get(p.campaign_goal, ""), aspect_ratio=p.aspect_ratio)
        if p.style_override:
            for item in items:
                item["style_bible"] = p.style_override
    if p.sound_only:
        for item in items:
            item.update(duration_sec=templates.SOUND_ONLY_DURATION, audio_tone="饮品音效与背景音乐")
    rows = []
    for i, c in enumerate(items):
        row = CreativeBrief(project_id=p.id, round_no=last_round + 1, brief_version=b.version, refine_instruction=refine, **c)
        cover = _make_cover(db, p, c, i)
        row.cover_asset_id = cover.id if cover else None
        db.add(row)
        rows.append(row)
    db.flush()
    rec = next((r for r in rows if r.is_recommended), rows[0])
    journal.log(db, p.id, 2, "concepts",
                f"{'已应用模板' if template else '构思了 3 个方向'}：{' / '.join(r.title for r in rows)}{'（按「' + refine + '」调整）' if refine else ''}。"
                f"推荐「{rec.title}」——{(rec.director_rationale or '')[:60]}",
                asset_url(db, rec.cover_asset_id))
    touch(p)
    return rows


def pick_bgm(c: CreativeBrief) -> str:
    """Match the concept's audio tone / mood / pace against the BGM tags."""
    from .bootstrap_assets import BGM_TRACKS

    sb = c.style_bible or {}
    text = " ".join([c.audio_tone or "", sb.get("mood", ""), sb.get("pace", ""), c.title or "", c.tag or ""])
    best, score = BGM_TRACKS[0]["id"], 0
    for t in BGM_TRACKS:
        sc = sum(2 if tag in (c.audio_tone or "") else 1 for tag in t.get("tags", []) if tag in text)
        if sc > score:
            best, score = t["id"], sc
    return best


def select_concept(db: Session, p: Project, concept_id: str):
    c = db.get(CreativeBrief, concept_id)
    if not c or c.project_id != p.id:
        raise HTTPException(404, "创意方案不存在")
    p.selected_concept_id = c.id
    if not p.template_id and not p.style_override:
        p.bgm_id = pick_bgm(c)
    from .bootstrap_assets import BGM_TRACKS
    track = next((t for t in BGM_TRACKS if t["id"] == p.bgm_id), None)
    journal.log(db, p.id, 2, "select", f"选定「{c.title}」，配乐按声音基调「{c.audio_tone}」自动匹配为「{track['title'] if track else p.bgm_id}」。",
                asset_url(db, c.cover_asset_id))
    if p.stage in ("input", "concept"):
        p.stage = "storyboard"
    touch(p)


# ================================================================ step 3
async def generate_storyboard(db: Session, p: Project, shot_count: int | None = None) -> list[Shot]:
    concept = selected_concept(db, p)
    if not concept:
        raise HTTPException(400, "请先选择一个创意方案")
    if p.sound_only:
        p.target_shot_count = templates.SOUND_ONLY_SHOT_COUNT
    elif shot_count is not None:
        p.target_shot_count = max(3, min(8, int(shot_count)))
    count = max(3, min(8, int(p.target_shot_count or 4)))
    existing = list(db.scalars(select(Shot).where(Shot.concept_id == concept.id)))
    db.commit()
    has_photo = bool(product_images(db, p))
    max_duration = (templates.SOUND_ONLY_DURATION if p.sound_only else int(MAX_TOTAL)) - (shop.CARD_SECONDS if shop.active_card() else 0)
    template = templates.find(p.template_id)
    if template:
        items, set_zh = await director.generate_template_storyboard(p.brief, concept, template, count, has_photo, max_duration,
                                                                   sound_only=p.sound_only)
    else:
        items, set_zh = await director.generate_storyboard(p.brief, concept, count, has_photo, max_duration, sound_only=p.sound_only, aspect_ratio=p.aspect_ratio)
    if p.sound_only:
        roles = [item["shot_type"] for item in items]
        lengths = templates.shot_durations(max(max_duration, MIN_SHOT_SECONDS * len(items)), roles, False)
        for item, length in zip(items, lengths):
            item["duration_sec"] = length
    # shared set/props line: every keyframe and video prompt reuses it so shots look like one continuous scene
    concept.style_bible = {**(concept.style_bible or {}), "set": set_zh}
    for s in existing:
        db.delete(db.get(Shot, s.id))
    imgs = product_images(db, p)
    shots = []
    for i, s in enumerate(items):
        # Product shots and product close-ups share the main photo; raw ingredients and sets have no reference.
        ref_id = None
        if imgs and s.get("ref_mode", "product") == "product":
            ref_id = imgs[0].id  # the main photo matches the product anchors the critic checks against
        shot = Shot(project_id=p.id, concept_id=concept.id, order_index=i, ref_asset_id=ref_id, **s)
        db.add(shot)
        shots.append(shot)
    p.stage = "storyboard"
    locked = sum(1 for x in shots if x.ref_asset_id)
    journal.log(db, p.id, 3, "storyboard",
                f"拆成 {len(shots)} 个镜头：" + " → ".join(x.title for x in shots) +
                f"。{locked} 个镜头锁定你的商品照片保证外观一致，{len(shots) - locked} 个原料/场景镜头交给 AI 自由发挥。")
    touch(p)
    db.flush()
    return shots


def _reindex_shots(shots: list[Shot]) -> None:
    for idx, s in enumerate(shots):
        s.order_index = idx
        if idx and s.duration_sec == 2:
            s.duration_sec = 3
            if s.voice_duration_sec is not None:
                s.voice_duration_sec = max(3, s.voice_duration_sec)


def add_shot(db: Session, p: Project, after_shot_id: str | None = None, shot_type: str = "process") -> Shot:
    concept = selected_concept(db, p)
    if not concept:
        raise HTTPException(400, "请先选择一个创意方案")
    shots = project_shots(db, p)
    if len(shots) >= 8:
        raise HTTPException(400, "最多支持 8 个镜头")
    st = shot_type if shot_type in ("process", "hero", "outro") else "process"
    total_now = sum(s.timeline_duration for s in shots)
    dur = 5 if total_now + 5 <= 25 else (4 if total_now + 4 <= 30 else 3)
    imgs = product_images(db, p)
    ref_mode = "product" if (st in ("hero", "outro") or bool(imgs)) else "none"
    ref_id = imgs[0].id if (imgs and ref_mode == "product") else None
    name = (p.brief.name if p.brief else "") or "招牌新品"
    vf = (p.brief.visual_features if p.brief else "") or "the product"
    style = (concept.style_bible or {})
    light = style.get("lighting", "bright natural window light")
    pos = style.get("positive", "clean, appetizing")
    title_map = {"process": "补充过程镜头", "hero": "补充成品特写", "outro": "补充收尾镜头"}
    shot = Shot(
        project_id=p.id,
        concept_id=concept.id,
        order_index=len(shots),
        shot_type=st,
        title=title_map[st],
        duration_sec=dur,
        camera_scale="近景" if st != "outro" else "中景",
        camera_movement="缓慢推近" if st != "outro" else "缓慢拉远",
        visual_description_zh=f"自然光下展示{name}的细腻质感与光影层次，画面干净通透",
        director_intent_zh="补充视觉节奏与细节层次，让整体成片更连贯",
        photo_elements_zh="商品主体参考你的照片" if ref_id else "",
        ai_elements_zh="桌面光线与背景氛围为 AI 补充",
        narration_text=f"细看这杯{name}，质感在线"[:director.NARRATION_LIMIT],
        subtitle_text=f"细看这杯{name}，质感在线"[:director.NARRATION_LIMIT],
        overlay_badge_text="",
        keyframe_prompt=f"Close-up commercial shot of {vf} on a clean wooden cafe table, {light}, {pos}, vertical 9:16",
        video_prompt=f"Gentle slow push-in toward {vf}, natural window sunlight shimmering, {light}",
        ref_mode=ref_mode,
        ref_asset_id=ref_id,
        primary_action="镜头缓慢推近，光影在商品表面轻柔流转",
        end_state="主体清晰居中，画面通透自然",
        transition_in="fade" if shots else "",
        keywords=[],
    )
    db.add(shot)
    db.flush()
    ordered = list(shots)
    if after_shot_id:
        idx = next((i for i, x in enumerate(ordered) if x.id == after_shot_id), len(ordered) - 1)
        ordered.insert(idx + 1, shot)
    elif st != "outro" and ordered and ordered[-1].shot_type == "outro":
        ordered.insert(len(ordered) - 1, shot)
    else:
        ordered.append(shot)
    _reindex_shots(ordered)
    p.target_shot_count = len(ordered)
    touch(p)
    return shot


def delete_shot(db: Session, shot: Shot) -> Project:
    p = get_project(db, shot.project_id)
    shots = project_shots(db, p)
    if len(shots) <= 1:
        raise HTTPException(400, "至少需要保留 1 个镜头")
    remaining = [s for s in shots if s.id != shot.id]
    too_few = next((recipe for s in remaining if (recipe := shot_recipes.get(s.recipe)) and recipe.min_shots > len(remaining)), None)
    if too_few:
        raise HTTPException(422, f"「{too_few.name}」镜头需要至少 {too_few.min_shots} 镜，请先移除该镜头")
    db.delete(shot)
    db.flush()
    _reindex_shots(remaining)
    p.target_shot_count = len(remaining)
    touch(p)
    return p


# ================================================================ voice-first timing
def apply_sound_only_timing(db: Session, p: Project) -> None:
    shots = project_shots(db, p)
    if not shots:
        return
    card = shop.CARD_SECONDS if shop.active_card() else 0
    total = max(templates.SOUND_ONLY_DURATION - card, MIN_SHOT_SECONDS * len(shots))
    for shot, duration in zip(shots, templates.shot_durations(total, [shot.shot_type for shot in shots], False)):
        shot.duration_sec = duration
        shot.voice_duration_sec = None


async def prepare_voice(db: Session, p: Project, *, expand: bool = False) -> dict:
    """Refine the script against a word budget, then time shots from the accepted audio."""
    shots = project_shots(db, p)
    if not shots:
        raise HTTPException(400, "还没有分镜")
    if p.sound_only:
        total = sum(shot.timeline_duration for shot in shots) + (shop.CARD_SECONDS if shop.active_card() else 0)
        return {"changed": [], "expanded": [], "total_duration": total, "retake": []}
    pid = p.id
    brief = p.brief
    provider = get_tts_provider(p.voice_key, p.voice_style, p.speech_rate)
    ids = [s.id for s in shots]
    original = [s.narration_text.strip() for s in shots]
    texts = original
    card = shop.CARD_SECONDS if shop.active_card() else 0

    def voice_inputs(project, rows, end_card_seconds):
        return (
            project.sound_only, project.voice_key, project.voice_style, project.speech_rate, end_card_seconds,
            [(s.id, s.narration_text, s.duration_sec, s.recipe, s.order_index, s.ref_mode, s.shot_type,
              (s.title, s.visual_description_zh) if expand else None) for s in rows],
            director.brief_dict(project.brief) if expand else None,
        )

    inputs = voice_inputs(p, shots, card)
    cap = int(MAX_TOTAL) - card
    if expand and not any(texts):
        raise HTTPException(422, "请先为分镜填写口播，再扩充文案")
    clips = cached_voice(db, shots, texts, voice_tag(provider, texts))
    reuse_audio = clips is not None
    db.commit()
    if clips is None:
        clips = await synthesize_voice(pid, provider, texts)

    opening = shots[0]
    short = opening.duration_sec == 2 and shot_recipes.allows_short_opening(opening.recipe, opening.order_index, opening.ref_mode)
    longest_voice = (MAX_SHOT_SECONDS - VOICE_LEAD - VOICE_TAIL) * MAX_TEMPO

    def durations(audio):
        result = []
        for shot, clip in zip(shots, audio):
            length = math.ceil((clip.duration + VOICE_LEAD + VOICE_TAIL) * FPS) / FPS if clip.path else shot.duration_sec
            result.append(min(MAX_SHOT_SECONDS, max(MIN_SHOT_SECONDS, length)))
        return result

    too_long = [str(i) for i, clip in enumerate(clips, 1) if clip.path and clip.duration > longest_voice + 1e-6]
    if too_long:
        raise HTTPException(422, f"镜头 {'、'.join(too_long)} 的口播无法在 5 秒内完整播放，请缩短对应文案")

    timing = durations(clips)
    target = director.narration_target(len(shots), cap)
    for _ in range(2 if expand else 0):
        lengths = [len(director.spoken_chars(text)) for text in texts]
        spoken_seconds = sum(clip.duration for clip in clips)
        if not spoken_seconds or sum(timing) >= cap:
            break
        chars_per_second = sum(lengths) / spoken_seconds
        # Use the observed speaking rate to budget additional words across the full script.
        deficit = max(0, MIN_TOTAL - card - sum(timing))
        suggested = max(target, math.ceil((sum(lengths) + deficit * chars_per_second) / sum(bool(text) for text in texts)))
        remaining = max(0, int((cap - sum(timing) - 0.4) * chars_per_second))
        rows = []
        for i in sorted(range(len(shots)), key=lengths.__getitem__):
            if (short and i == 0) or not texts[i] or not remaining or lengths[i] >= suggested - 1:
                continue
            shot_room = int((MAX_SHOT_SECONDS - timing[i]) * chars_per_second)
            desired = min(suggested + int(deficit > 0), lengths[i] + min(remaining, shot_room), director.NARRATION_LIMIT - 4)
            if desired <= lengths[i]:
                continue
            shot = shots[i]
            rows.append({"id": shot.id, "分镜顺序": i + 1, "镜头": shot.title, "画面": shot.visual_description_zh,
                         "原口播": texts[i], "建议字数": desired, "最多字数": desired + 2})
            remaining -= desired - lengths[i]
        if not rows:
            break
        expansions = await director.expand_narration(brief, rows)
        limits = {row["id"]: row["最多字数"] for row in rows}
        revised = texts.copy()
        for i, sid in enumerate(ids):
            candidate = expansions.get(sid, "").strip()
            if sid in limits and director.valid_narration_expansion(texts[i], candidate, brief, limits[sid]):
                revised[i] = candidate
        if revised == texts:
            break
        updated = await synthesize_voice(pid, provider, revised)
        updated_timing = durations(updated)
        if (sum(updated_timing) > cap + 1e-6
                or any(clip.path and clip.duration > longest_voice + 1e-6 for clip in updated)):
            break
        reuse_audio = False
        texts, clips, timing = revised, updated, updated_timing

    if sum(timing) + card < MIN_TOTAL:
        # Give concise commercial copy natural visual breathing room (up to 5s/shot) instead of forcing filler words.
        deficit = MIN_TOTAL - card - sum(timing)
        for i in range(len(timing) - 1, -1, -1):
            if deficit <= 1e-6:
                break
            room = MAX_SHOT_SECONDS - timing[i]
            add = min(room, math.ceil(round(deficit * FPS, 6)) / FPS)
            timing[i] += add
            deficit -= add
    total = round(sum(timing), 6) + card
    if total > MAX_TOTAL or (expand and total < MIN_TOTAL):
        action = "补充有用的商品细节后重试" if total < MIN_TOTAL else "精简口播后重试"
        raise HTTPException(422, f"试配后成片约 {total:.1f} 秒，请{action}，使成片达到 15–30 秒")

    db.expire_all()
    p = get_project(db, pid)
    current_shots = project_shots(db, p)
    current_voice = get_tts_provider(p.voice_key, p.voice_style, p.speech_rate)
    current_card = shop.CARD_SECONDS if shop.active_card() else 0
    if voice_inputs(p, current_shots, current_card) != inputs or current_voice.cache_key != provider.cache_key:
        raise HTTPException(409, "分镜或配音设置在试配时已更新，请重新配音")
    expanded, changed = [], []
    for i, (shot, text, clip, length) in enumerate(zip(current_shots, texts, clips, timing), start=1):
        if text != original[i - 1]:
            shot.narration_text = shot.subtitle_text = text
            expanded.append(i)
        aligned = length if clip.path or length != shot.duration_sec else None
        if shot.voice_duration_sec != aligned:
            shot.voice_duration_sec = aligned
            changed.append(i)
        if not text:
            shot.tts_asset_id, shot.tts_text, shot.tts_words = None, "", []
    if not reuse_audio:
        save_voice(db, current_shots, texts, clips, provider)
    if expanded or changed or not reuse_audio:
        summary = f"已扩充镜头 {'、'.join(map(str, expanded))} 的口播，" if expanded else ""
        durs = " / ".join(f"{d:.2f}" for d in timing)
        journal.log(db, pid, 3, "voice", f"{summary}先录好配音，再按真实语速安排每个镜头的时长：{durs} 秒。")
        touch(p)
    db.flush()
    return {"changed": changed, "expanded": expanded, "total_duration": total,
            "retake": [i for i, shot in enumerate(current_shots, 1) if video_too_short(db, shot)]}


async def ensure_voice_timing(db: Session, p: Project, *, for_video: bool = False) -> None:
    shots = project_shots(db, p)
    if p.sound_only:
        if for_video:
            total = sum(s.timeline_duration for s in shots) + (shop.CARD_SECONDS if shop.active_card() else 0)
            if not MIN_TOTAL <= total <= MAX_TOTAL:
                raise HTTPException(422, f"当前成片约 {total:.1f} 秒，请将镜头总时长调整到 15–30 秒")
        return
    texts = [s.narration_text.strip() for s in shots]
    provider = get_tts_provider(p.voice_key, p.voice_style, p.speech_rate)
    aligned = any(s.voice_duration_sec is not None for s in shots)
    edited = any(s.tts_text and s.tts_text != text for s, text in zip(shots, texts))
    needs_timing = any(s.timeline_duration > MAX_SHOT_SECONDS for s in shots)
    if needs_timing or ((for_video or aligned or edited) and (
        any(text and s.voice_duration_sec is None for s, text in zip(shots, texts))
        or any(not text and s.tts_asset_id and s.voice_duration_sec is not None for s, text in zip(shots, texts))
        or cached_voice(db, shots, texts, voice_tag(provider, texts)) is None
    )):
        try:
            await prepare_voice(db, p, expand=for_video and not aligned)
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(502, f"配音准备失败：{str(e)[:300]}") from e
        shots = project_shots(db, p)
    if for_video:
        total = round(sum(s.timeline_duration for s in shots), 6) + (shop.CARD_SECONDS if shop.active_card() else 0)
        if not MIN_TOTAL <= total <= MAX_TOTAL:
            raise HTTPException(422, f"当前口播对应成片约 {total:.1f} 秒。请调整口播，使成片达到 15–30 秒")


def patch_shot(db: Session, shot: Shot, data: dict) -> Shot:
    if data.get("ref_mode") in ("product", "none") and data["ref_mode"] != shot.ref_mode:
        shot.ref_mode = data["ref_mode"]
        imgs = product_images(db, db.get(Project, shot.project_id))
        shot.ref_asset_id = imgs[0].id if (imgs and shot.ref_mode == "product") else None
    for k, v in data.items():
        if k not in EDITABLE_SHOT_FIELDS or v is None:
            continue
        if k == "duration_sec":
            v = int(v)
            if not MIN_SHOT_SECONDS <= v <= MAX_SHOT_SECONDS:
                raise HTTPException(422, f"本镜头时长需在 {MIN_SHOT_SECONDS}–{MAX_SHOT_SECONDS} 秒之间")
        setattr(shot, k, v)
    # Narration and subtitle are unified: keep them strictly identical
    if "narration_text" in data and data["narration_text"] is not None:
        shot.subtitle_text = shot.narration_text
    elif "subtitle_text" in data and data["subtitle_text"] is not None:
        shot.narration_text = shot.subtitle_text
    lim = director.NARRATION_LIMIT
    if len(shot.narration_text or "") > lim:
        raise HTTPException(422, f"单幕口播超出 {lim} 字，请精简")
    touch(db.get(Project, shot.project_id))
    return shot


def _has_open_task(db: Session, shot: Shot, kind: str) -> GenerationTask | None:
    return db.scalar(select(GenerationTask).where(
        GenerationTask.shot_id == shot.id, GenerationTask.task_kind == kind,
        GenerationTask.status.in_(["pending", "running"]),
    ))


def _next_version(db: Session, shot: Shot, kind: str) -> int:
    n = db.scalar(select(func.max(GenerationTask.version_no)).where(
        GenerationTask.shot_id == shot.id, GenerationTask.task_kind == kind)) or 0
    return n + 1


def _anchors(db: Session, shot: Shot) -> str:
    p = db.get(Project, shot.project_id)
    if not p or not p.brief:
        return ""
    anchors = (p.brief.visual_features or "").strip()
    if shot.recipe == "fruit_splash":
        fruit = shot_recipes.fruit_detail(p.brief)
        if fruit:
            anchors = "。".join(x for x in (anchors.rstrip("。"), f"落下的果片为{fruit}") if x)
    return anchors


async def regenerate_keyframe(db: Session, shot: Shot, feedback: str, chips: list[str], *, composition_only: bool = False) -> GenerationTask:
    open_t = _has_open_task(db, shot, "keyframe")
    if open_t:
        return open_t
    if composition_only:
        if feedback.strip() or chips:
            raise HTTPException(422, "简洁重绘仅使用商品原图和基础构图，请单独提交修改意见")
        ref = abs_path(db.get(MediaAsset, shot.ref_asset_id)) if shot.ref_asset_id else None
        if not ref or not ref.is_file():
            raise HTTPException(400, "简洁重绘需要商品原图，请先为该镜头锁定照片")
        concept = db.get(CreativeBrief, shot.concept_id)
        return enqueue_keyframe(
            db, shot, summary="保留商品原图，使用简洁构图重绘",
            prompt_override=director.compact_product_keyframe_prompt(shot, concept.style_bible or {}, _anchors(db, shot)),
        )
    summary = ""
    if feedback.strip() or chips:
        concept = db.get(CreativeBrief, shot.concept_id)
        db.commit()
        kp, desc, summary = await director.rewrite_keyframe(shot, concept.style_bible or {}, feedback, chips)
        shot = db.get(Shot, shot.id)
        shot.keyframe_prompt, shot.visual_description_zh = kp, desc
    label = "、".join([*chips, feedback] if feedback.strip() else chips)
    return enqueue_keyframe(db, shot, feedback=label, summary=summary)


def aspect_ratio_locked(project: Project) -> bool:
    return project.stage not in ("input", "concept") or bool((project.autopilot or {}).get("running"))


def enqueue_keyframe(db: Session, shot: Shot, feedback: str = "", summary: str = "", *, prompt_override: str | None = None) -> GenerationTask:
    open_t = _has_open_task(db, shot, "keyframe")
    if open_t:
        return open_t  # idempotent
    concept = db.get(CreativeBrief, shot.concept_id)
    project = db.get(Project, shot.project_id)
    ratio = project.aspect_ratio
    prompt = prompt_override if prompt_override is not None else director.keyframe_prompt(shot, concept.style_bible or {}, _anchors(db, shot))
    w, h = frame_size(ratio)
    t = GenerationTask(
        user_feedback_zh=feedback, change_summary_zh=summary,
        project_id=shot.project_id, shot_id=shot.id, task_kind="keyframe",
        version_no=_next_version(db, shot, "keyframe"),
        prompt_used=compose_for_ratio(prompt, ratio),
        input_ref_asset_ids=[shot.ref_asset_id] if shot.ref_asset_id else [],
        params={"size": f"{w}x{h}", "ratio": ratio, "template_id": project.template_id},
    )
    db.add(t)
    db.commit()
    worker.submit_task(t.id)
    return t


# ================================================================ step 4/5
def enqueue_video(db: Session, shot: Shot, feedback: str = "", summary: str = "") -> GenerationTask:
    open_t = _has_open_task(db, shot, "video")
    if open_t:
        return open_t  # idempotent: no duplicate paid calls
    if not shot.keyframe_asset_id:
        raise HTTPException(400, "该镜头还没有首帧图")
    concept = db.get(CreativeBrief, shot.concept_id)
    p = db.get(Project, shot.project_id)
    profile = model_registry.video_profile(p.video_profile_id, p.video_resolution)
    provider = get_video_provider(profile.id, profile.extra.get("resolution"))
    generated_seconds = provider.gen_duration(math.ceil(shot.timeline_duration))
    if generated_seconds < shot.timeline_duration:
        raise HTTPException(422, f"镜头 {shot.order_index + 1} 的配音超出当前视频模型支持的单镜时长，请精简这幕口播")
    recipe = shot_recipes.get(shot.recipe)
    audio_requested = bool(p.use_native_audio and recipe and recipe.sfx_hint and shot_recipes.pack_for(p.brief) == "drink")
    # first/last-frame: a process shot followed by the hero shot ends on the hero keyframe
    last_frame_id = None
    nxt = db.scalar(select(Shot).where(Shot.concept_id == shot.concept_id, Shot.order_index == shot.order_index + 1))
    # Only chain when both shots share framing; chaining a mid shot into a macro keyframe makes Seedance
    # morph the cup in the last second (and the xfade then repeats the same picture).
    if (p.video_last_frame is not False and shot.shot_type == "process" and nxt and nxt.shot_type == "hero" and nxt.keyframe_asset_id
            and shot.ref_mode == "product" and nxt.ref_mode == "product"
            and not (recipe and recipe.crop)
            and (shot.camera_scale or "").strip() == (nxt.camera_scale or "").strip()):
        last_frame_id = nxt.keyframe_asset_id
    t = GenerationTask(
        project_id=shot.project_id, shot_id=shot.id, task_kind="video",
        version_no=_next_version(db, shot, "video"),
        prompt_used=compose_for_ratio(director.video_prompt(
            shot, concept.style_bible or {}, _anchors(db, shot), feedback=feedback,
            generated_seconds=generated_seconds, generate_audio=audio_requested,
        ), p.aspect_ratio),
        input_keyframe_asset_id=shot.keyframe_asset_id,
        input_ref_asset_ids=[shot.ref_asset_id] if shot.ref_asset_id else [],
        seed=new_seed(), user_feedback_zh=feedback, change_summary_zh=summary,
        params={
            "duration": shot.timeline_duration, "gen_duration": generated_seconds,
            "profile_id": profile.id, "resolution": profile.extra.get("resolution"),
            "base_prompt": shot.video_prompt, "last_frame_asset_id": last_frame_id, "ratio": p.aspect_ratio,
            "audio_requested": audio_requested,
        },
    )
    db.add(t)
    if p.stage == "storyboard":
        p.stage = "generating"
    db.commit()
    worker.submit_task(t.id)
    return t


async def regenerate_video(db: Session, shot: Shot, feedback: str, chips: list[str]) -> GenerationTask:
    open_t = _has_open_task(db, shot, "video")
    if open_t:
        return open_t
    concept = db.get(CreativeBrief, shot.concept_id)
    db.commit()
    new_prompt, summary = await director.rewrite_video_prompt(shot, concept.style_bible or {}, feedback, chips)
    shot = db.get(Shot, shot.id)
    shot.video_prompt = new_prompt
    label = "、".join([*chips, feedback] if feedback else chips)
    return enqueue_video(db, shot, feedback=label, summary=summary)


def choose_keyframe(db: Session, shot: Shot, asset_id: str):
    t = db.scalar(select(GenerationTask).where(
        GenerationTask.shot_id == shot.id, GenerationTask.task_kind == "keyframe", GenerationTask.status == "succeeded",
    ).order_by(GenerationTask.version_no.desc()))
    if not t or asset_id not in ((t.params or {}).get("candidates") or []):
        raise HTTPException(400, "该候选图不可用")
    shot.keyframe_asset_id = asset_id
    shot.keyframe_approved = False
    t.result_asset_id = asset_id
    touch(db.get(Project, shot.project_id))


def select_version(db: Session, shot: Shot, task_id: str):
    t = db.get(GenerationTask, task_id)
    if not t or t.shot_id != shot.id or t.task_kind != "video" or t.status != "succeeded":
        raise HTTPException(400, "该版本不可用")
    shot.active_video_task_id = t.id
    if (t.params or {}).get("base_prompt"):
        shot.video_prompt = t.params["base_prompt"]


# ================================================================ render
def render_signature(db: Session, p: Project) -> str:
    from .overlay import OVERLAY_VERSION, launch_label
    from .render import RENDER_VERSION

    parts = []
    b = p.brief
    for s in project_shots(db, p):
        v = active_video_asset(db, s)
        part = [v.id if v else s.keyframe_asset_id, s.timeline_duration, s.narration_text, s.subtitle_text,
                s.overlay_badge_text, s.transition_in, s.keywords, s.shot_type, s.recipe]
        if not p.sound_only and s.voice_duration_sec is not None:
            part.append(s.tts_asset_id)
        parts.append(part)
    facts = [b.name, b.category, b.price_text, b.promo_text, b.shop_name, b.selling_points, launch_label(b)] if b else []
    voice = None if p.sound_only else get_tts_provider(p.voice_key, p.voice_style, p.speech_rate).cache_key
    args = [parts, facts, p.bgm_id, voice, p.use_native_audio, p.sound_only, RENDER_VERSION, OVERLAY_VERSION]
    if p.aspect_ratio == LANDSCAPE:
        args.append(p.aspect_ratio)
    if p.sound_only and b:
        args.append(b.selling_points)
    profile = shop.load()
    args.append(profile["brand_color"])
    if card := shop.active_card(profile):
        args.append(card)
    if p.subtitle_style and p.subtitle_style != "classic":
        args.append(p.subtitle_style)
    return short_hash(*args)


def publish_signature(db: Session, p: Project, render_sig: str | None = None) -> str:
    profile = shop.load()
    signature = render_sig or render_signature(db, p)
    return short_hash(signature, profile["address"], profile["hours"]) if profile["address"] or profile["hours"] else signature


def enqueue_render(db: Session, p: Project, kind: str, confirmations: dict | None = None) -> ExportJob:
    shots = project_shots(db, p)
    if not shots:
        raise HTTPException(400, "还没有分镜")
    sig = render_signature(db, p)
    if kind == "export":
        cl = checklist(db, p)
        blocking = [i for i in cl["items"] if i["blocking"] and not i["ok"]]
        if blocking:
            raise HTTPException(400, "导出前请先解决：" + "；".join(i["label"] for i in blocking))
    existing = db.scalar(select(ExportJob).where(
        ExportJob.project_id == p.id, ExportJob.kind == kind, ExportJob.signature == sig,
        ExportJob.status.in_(["pending", "rendering"] + (["succeeded"] if kind == "preview" else [])),
    ).order_by(ExportJob.created_at.desc()))
    if existing:
        if existing.status != "succeeded":
            return existing
        current_captions = p.sound_only or (existing.config_snapshot or {}).get("caption_version") == CAPTION_VERSION
        output_path = abs_path(db.get(MediaAsset, existing.output_asset_id)) if existing.output_asset_id else None
        if current_captions and output_path and output_path.is_file():
            return existing
    job = ExportJob(project_id=p.id, kind=kind, signature=sig, config_snapshot={
        "bgm_id": p.bgm_id,
        "aspect_ratio": p.aspect_ratio,
        "shop_card": shop.active_card(),
        "subtitle_style": p.subtitle_style,
        "confirmations": confirmations or {},
        "shots": [{"id": s.id, "duration": s.timeline_duration, "subtitle": s.subtitle_text, "narration": s.narration_text,
                   "badge": s.overlay_badge_text, "video_task": s.active_video_task_id} for s in shots],
        "facts": {"name": p.brief.name, "price": p.brief.price_text, "promo": p.brief.promo_text},
    })
    db.add(job)
    db.commit()
    worker.submit_job(job.id)
    return job


# ================================================================ publish pack
async def publish_pack(db: Session, p: Project) -> dict:
    from . import publish

    concept = selected_concept(db, p)
    shots = project_shots(db, p)
    if not concept or not shots:
        raise HTTPException(400, "请先完成分镜")
    pid = p.id
    profile = shop.load()
    signature = publish_signature(db, p)
    saved = p.publish_pack or {}
    replace_covers = (saved.get("signature") == signature and (saved.get("cover_version") != poster.COVER_VERSION
                      or saved.get("cover_art_fallback"))
                      and all(key in saved for key in publish.PLATFORMS))
    brief = p.brief
    images = product_images(db, p)
    raw_product = abs_path(images[0]) if images else None
    if raw_product is not None and not raw_product.is_file():
        raw_product = None
    hero = publish.cover_source(db, shots)
    source = raw_product or hero
    template = templates.find(p.template_id)
    theme = template["title"].split(" · ", 1)[0] if template and not template["mine"] else CAMPAIGN_GOALS.get(p.campaign_goal, "")
    wide = p.aspect_ratio == LANDSCAPE
    shop_name = brief.shop_name or profile["name"]
    matching_shop = not brief.shop_name or brief.shop_name == profile["name"]
    if matching_shop and profile["branch"]:
        shop_name = " · ".join(filter(None, (shop_name, profile["branch"])))
    details = " · ".join(filter(None, (profile["address"], profile["hours"]))) if matching_shop else ""
    db.commit()
    packs = {key: dict(saved[key]) for key in publish.PLATFORMS} if replace_covers else await publish.make_copy(brief, concept, shots, profile)
    covers = {}
    cover_fallback = False
    if source:
        image_provider = get_image_provider()
        style = (concept.style_bible or {}).get("lighting", "")
        pack_type = shot_recipes.pack_for(brief)
        prepared = source
        studio_photo = not raw_product
        if raw_product:
            async with worker.image_sem:
                prepared, studio_photo = await product_photo.prepare(
                    image_provider, raw_product, ratio=p.aspect_ratio, template_id=p.template_id, pack=pack_type,
                    lighting=style, anchors=brief.visual_features, name=brief.name, retry_studio=True,
                )

        async def generate_art(ratio):
            async with worker.image_sem:
                return await product_photo.cover_art(
                    image_provider, prepared, ratio=ratio, template_id=p.template_id, pack=pack_type,
                    lighting=style, anchors=brief.visual_features, has_shop=bool(shop_name or details),
                    name=brief.name, original=source,
                )

        ratios = [ratio for _, ratio in publish.PLATFORMS.values()]
        if wide:
            ratios.append(LANDSCAPE)
        artworks = await asyncio.gather(*(generate_art(ratio) for ratio in ratios))
        cover_fallback = image_provider.supports_references and (not studio_photo or None in artworks)
        sources = {ratio: artwork or (prepared if studio_photo else hero or prepared) for ratio, artwork in zip(ratios, artworks)}
        headline = brief.name if brief.name and not publish._issues(brief.name, brief) else "小店上新"
        if publish._issues(theme, brief):
            theme = ""
        price = director.price_number(brief.price_text)
        offer = " · ".join(filter(None, (brief.promo_text, f"¥{price}" if price else "")))
        if publish._issues(offer, brief):
            offer = ""
        covers = await asyncio.to_thread(poster.write_covers, sources, pid, theme, headline, offer, shop_name, details)
    db.expire_all()
    p = get_project(db, pid)
    if signature != publish_signature(db, p):
        raise HTTPException(409, "作品已更新，请重新生成发布包")
    for platform, (_, ratio) in publish.PLATFORMS.items():
        packs[platform]["cover_url"] = covers.get(ratio)
        packs[platform]["landscape_cover_url"] = covers.get(LANDSCAPE)
    p.publish_pack = {**packs, "signature": signature, "cover_version": poster.COVER_VERSION, "cover_art_fallback": cover_fallback}
    journal.log(db, pid, 5, "publish", "已更新抖音和小红书的发布封面。" if replace_covers else "已准备抖音和小红书的标题、正文、话题与封面。",
                packs["xiaohongshu"]["cover_url"])
    touch(p)
    return p.publish_pack


# ================================================================ checklist
def checklist(db: Session, p: Project) -> dict:
    b = p.brief
    shots = project_shots(db, p)
    card_seconds = shop.CARD_SECONDS if shots and shop.active_card() else 0
    total = round(sum(s.timeline_duration for s in shots), 6) + card_seconds
    items = []

    def add(key, label, ok, detail="", blocking=True, manual=False):
        items.append({"key": key, "label": label, "ok": ok, "detail": detail, "blocking": blocking, "manual": manual})

    add("facts_locked", "商品事实已锁定", bool(b and b.is_locked), "" if b and b.is_locked else "回到第 1 步确认商品信息")
    card_note = f"（含 {card_seconds} 秒门店卡，镜头总时长最多 {int(MAX_TOTAL) - card_seconds} 秒）" if card_seconds else ""
    add("duration", "总时长 15–30 秒（系统判定）", MIN_TOTAL <= total <= MAX_TOTAL, f"当前 {total:.2f} 秒{card_note}")
    missing = [i + 1 for i, s in enumerate(shots) if not active_video_asset(db, s)]
    add("videos", "所有镜头已生成视频", bool(shots) and not missing, f"镜头 {missing} 未完成" if missing else "")
    retake = [i + 1 for i, s in enumerate(shots) if video_too_short(db, s)]
    add("video_length", "画面覆盖完整配音", not retake, f"镜头 {retake} 需重新生成" if retake else "")
    stale = []
    for i, s in enumerate(shots):
        t = db.get(GenerationTask, s.active_video_task_id) if s.active_video_task_id else None
        if t and t.input_keyframe_asset_id != s.keyframe_asset_id:
            stale.append(i + 1)
    add("stale", "没有过期的镜头视频", not stale, f"镜头 {stale} 的首帧已更换，视频已过期" if stale else "", blocking=False)
    fact_problems, extreme, too_long = [], [], []
    for i, s in enumerate(shots):
        seen_fields = []
        if p.sound_only:
            fields = (director.sound_only_badge(b, i - 1, s.overlay_badge_text),) if b and i < len(shots) else ()
        else:
            fields = (s.narration_text, s.subtitle_text, s.overlay_badge_text)
        for field in fields:
            if field and field not in seen_fields:
                seen_fields.append(field)
        for field in seen_fields:
            for issue in director.fact_issues(field, b.price_text, b.promo_text):
                fact_problems.append(f"镜头{i + 1}：{issue}")
            for w in director.find_extreme_words(field):
                extreme.append(f"镜头{i + 1}「{w}」")
        lim = director.NARRATION_LIMIT
        if not p.sound_only and (len(s.narration_text) > lim or len(s.subtitle_text) > lim):
            too_long.append(i + 1)
    add("facts_match", "价格与活动信息与事实锁一致", not fact_problems, "；".join(fact_problems[:4]))
    add("ad_law", "无广告法极限词", not extreme, "、".join(extreme[:6]))
    add("subtitle_len", "口播字数在编辑上限内", not too_long, f"镜头 {too_long} 超过 {director.NARRATION_LIMIT} 字" if too_long else "")
    crit = []
    for s in shots:
        kt = db.scalar(select(GenerationTask).where(GenerationTask.shot_id == s.id, GenerationTask.task_kind == "keyframe",
                                                    GenerationTask.result_asset_id == s.keyframe_asset_id))
        c = (kt.params or {}).get("critic") if kt else None
        if c and c.get("has_ref"):
            sc = next((x for x in c["scores"] if x["index"] == c["best"]), None)
            if sc:
                crit.append(sc["product_fidelity"])
    detail = "请对照你的照片检查杯型、颜色与装饰"
    if crit:
        detail = f"AI 已初检 {len(crit)} 个成品镜头首帧，商品一致性平均 {sum(crit) / len(crit):.1f}/10；视频中仍请人工确认"
    vqc = []
    for s in shots:
        vt = db.get(GenerationTask, s.active_video_task_id) if s.active_video_task_id else None
        q = (vt.params or {}).get("qc") if vt else None
        if q:
            vqc.append((s.order_index + 1, q))
    if vqc:
        bad = [str(i) for i, q in vqc if not q["passed"]]
        detail += f"；视频质检 {len(vqc)} 段" + (f"，镜头 {'、'.join(bad)} 建议重拍" if bad else "，均通过")
    add("appearance", "商品外观与实物一致（请人工确认）", False, detail, blocking=False, manual=True)
    return {"total_duration": total, "items": items}


# ================================================================ aggregate
def task_dict(t: GenerationTask, db: Session) -> dict:
    asset = db.get(MediaAsset, t.result_asset_id) if t.result_asset_id else None
    elapsed = None
    if t.started_at and t.finished_at:
        elapsed = round((t.finished_at - t.started_at).total_seconds(), 1)
    error = t.error_message or ""
    text_rejected = t.task_kind == "keyframe" and image_text_rejected(error)
    return {
        "id": t.id, "kind": t.task_kind, "version_no": t.version_no, "status": t.status, "provider": t.provider,
        "model_name": t.model_name, "feedback": t.user_feedback_zh,
        "error": "方舟未通过首帧提示词的文字审核，请调整画面描述后重绘。" if text_rejected else error,
        "error_code": IMAGE_TEXT_REJECTION if text_rejected else None,
        "request_id": image_request_id(error) if text_rejected else None,
        "change_summary": t.change_summary_zh, "prompt_used": t.prompt_used,
        "url": f"/media/{asset.local_path}" if asset else None, "is_mock": bool(asset.is_mock) if asset else None,
        "input_keyframe_asset_id": t.input_keyframe_asset_id, "elapsed_sec": elapsed,
        "candidates": [{"asset_id": a, "url": asset_url(db, a)} for a in ((t.params or {}).get("candidates") or [])],
        "critic": (t.params or {}).get("critic"),
        "qc": (t.params or {}).get("qc"),
        "qc_status": (t.params or {}).get("qc_status"),
        "created_at": iso(t.created_at),
    }


def asset_url(db: Session, aid: str | None) -> str | None:
    a = db.get(MediaAsset, aid) if aid else None
    return f"/media/{a.local_path}" if a else None


def production_status(db: Session, p: Project, shots: list[Shot], preview: dict | None) -> dict:
    auto = p.autopilot or {}
    count = len(shots)
    keyframes = sum(bool(s.keyframe_asset_id) for s in shots)
    videos = sum(bool(s.active_video_task_id) for s in shots)
    total = max(1, count)
    ready = bool(preview and preview["status"] == "succeeded")
    active = db.scalar(select(GenerationTask.id).where(
        GenerationTask.project_id == p.id, GenerationTask.status.in_(["pending", "running"])
    ).limit(1))
    running = bool(auto.get("running") or active or (preview and preview["status"] in ("pending", "rendering")))
    step = 5 if ready or videos else 4 if p.stage == "generating" else 3 if count else 2 if p.brief.is_locked else 1
    if auto.get("running"):
        step = auto["step"]
    elif auto.get("error"):
        step = auto.get("step") or step
    progress = 100 if ready and not running else min(98, 5 * step + round(20 * keyframes / total + 50 * videos / total))
    card_seconds = shop.CARD_SECONDS if shop.active_card() else 0
    try:
        estimate = model_registry.estimate_production(
            count or p.target_shot_count or 4, p.video_profile_id, p.video_resolution, end_card_seconds=card_seconds,
        )
    except ValueError:
        estimate = model_registry.estimate_production(count or p.target_shot_count or 4, end_card_seconds=card_seconds)
    if p.sound_only:
        estimate["duration"] = templates.SOUND_ONLY_DURATION
    remaining = round(((estimate["min_seconds"] + estimate["max_seconds"]) / 2) * (100 - progress) / 100)
    return {"status": "running" if running else "done" if ready else "draft", "step": step, "progress": progress,
            "remaining_seconds": remaining, **estimate,
            "duration": (round(sum(s.timeline_duration for s in shots), 6) + card_seconds) if shots else estimate["duration"]}


def project_summary(db: Session, p: Project) -> dict:
    shots = project_shots(db, p)
    job = db.scalar(select(ExportJob).where(ExportJob.project_id == p.id, ExportJob.kind == "preview").order_by(ExportJob.created_at.desc()).limit(1))
    preview = {"status": job.status} if job else None
    images = product_images(db, p)
    thumb = next((s.keyframe_asset_id for s in shots if s.keyframe_asset_id), None)
    return {
        "id": p.id, "title": p.title, "stage": p.stage, "is_demo": p.is_demo, "updated_at": iso(p.updated_at),
        "thumb": asset_url(db, thumb) or (f"/media/{images[0].local_path}" if images else None),
        "category": p.brief.category, "campaign_goal": p.campaign_goal, "aspect_ratio": p.aspect_ratio,
        **production_status(db, p, shots, preview),
    }


def aggregate(db: Session, p: Project) -> dict:
    from .overlay import ensure_overlay
    from .providers import providers_info

    b = p.brief
    concepts = list(db.scalars(select(CreativeBrief).where(CreativeBrief.project_id == p.id).order_by(CreativeBrief.round_no, CreativeBrief.created_at)))
    shots = project_shots(db, p)
    concept = selected_concept(db, p)
    style = (concept.style_bible if concept else {}) or {}
    tasks = list(db.scalars(select(GenerationTask).where(GenerationTask.project_id == p.id).order_by(GenerationTask.version_no)))
    provider = None if p.sound_only else get_tts_provider(p.voice_key, p.voice_style, p.speech_rate)
    tts_tag = voice_tag(provider, [s.narration_text.strip() for s in shots]) if provider else None
    shot_list, t0 = [], 0
    for i, s in enumerate(shots):
        st = [t for t in tasks if t.shot_id == s.id]
        kf_tasks = [t for t in st if t.task_kind == "keyframe"]
        vid_tasks = [t for t in st if t.task_kind == "video"]
        active = next((t for t in vid_tasks if t.id == s.active_video_task_id), None)
        is_last = i == len(shots) - 1
        badge = (director.sound_only_badge(b, i, s.overlay_badge_text) if p.sound_only else "") if not is_last else None
        overlay = ensure_overlay(s, b, is_last, with_subtitle=not p.sound_only, badge=badge, aspect_ratio=p.aspect_ratio)
        kf_asset = db.get(MediaAsset, s.keyframe_asset_id) if s.keyframe_asset_id else None
        audio = db.get(MediaAsset, s.tts_asset_id) if not p.sound_only and s.tts_asset_id else None
        shot_list.append({
            "id": s.id, "order_index": s.order_index, "shot_type": s.shot_type, "title": s.title,
            "duration_sec": s.timeline_duration, "voice_timed": s.voice_duration_sec is not None,
            "camera_scale": s.camera_scale, "camera_movement": s.camera_movement,
            "visual_description_zh": s.visual_description_zh, "director_intent_zh": s.director_intent_zh,
            "photo_elements_zh": s.photo_elements_zh, "ai_elements_zh": s.ai_elements_zh,
            "narration_text": s.narration_text, "subtitle_text": s.subtitle_text, "overlay_badge_text": s.overlay_badge_text,
            "keyframe_prompt": s.keyframe_prompt, "video_prompt": s.video_prompt,
            "char_limit": director.NARRATION_LIMIT,
            "ref_url": asset_url(db, s.ref_asset_id),
            "tts_url": asset_url(db, audio.id) if audio and s.tts_text == s.narration_text.strip() else None,
            "tts_duration": audio.duration_sec if audio else None,
            "ref_mode": s.ref_mode or "product", "primary_action": s.primary_action, "end_state": s.end_state,
            "transition_in": s.transition_in, "keywords": s.keywords or [],
            "recipe": s.recipe or "",
            "recipe_name": (shot_recipes.get(s.recipe).name if shot_recipes.get(s.recipe) else ""),
            "keyframe_url": f"/media/{kf_asset.local_path}" if kf_asset else None,
            "keyframe_is_mock": bool(kf_asset.is_mock) if kf_asset else None,
            "keyframe_approved": s.keyframe_approved,
            "keyframe_task": task_dict(kf_tasks[-1], db) if kf_tasks else None,
            "keyframe_stale": bool(s.keyframe_asset_id) and s.keyframe_source_hash != keyframe_hash(s, style),
            "video_versions": [task_dict(t, db) for t in vid_tasks],
            "active_video_task_id": s.active_video_task_id,
            "video_stale": bool(active and active.input_keyframe_asset_id != s.keyframe_asset_id),
            "video_too_short": video_too_short(db, s),
            "tts_stale": not p.sound_only and bool(s.narration_text.strip()) and (s.tts_text != s.narration_text.strip() or not audio or audio.source_provider != tts_tag),
            "overlay_url": f"/media/overlays/{overlay.name}",
            "start": t0, "end": round(t0 + s.timeline_duration, 6),
        })
        t0 += s.timeline_duration

    def job_dict(kind):
        j = db.scalar(select(ExportJob).where(ExportJob.project_id == p.id, ExportJob.kind == kind).order_by(ExportJob.created_at.desc()))
        if not j:
            return None
        return {"id": j.id, "status": j.status, "url": asset_url(db, j.output_asset_id), "duration_sec": j.duration_sec,
                "aspect_ratio": (j.config_snapshot or {}).get("aspect_ratio", p.aspect_ratio),
                "caption_version": (j.config_snapshot or {}).get("caption_version"),
                "warnings": j.warnings, "error": j.error_message, "signature": j.signature,
                "created_at": iso(j.created_at)}

    video_tasks = [t for t in tasks if t.task_kind == "video"]
    kf_all = [t for t in tasks if t.task_kind == "keyframe"]
    gen_secs = sum((t.finished_at - t.started_at).total_seconds() for t in tasks if t.started_at and t.finished_at)
    preview = job_dict("preview")
    sig = render_signature(db, p) if shots else ""
    return {
        "project": {
            "id": p.id, "title": p.title, "stage": p.stage, "platform": p.platform, "campaign_goal": p.campaign_goal,
            "bgm_id": p.bgm_id, "is_demo": p.is_demo, "selected_concept_id": p.selected_concept_id,
            "target_shot_count": int(p.target_shot_count or 4),
            "aspect_ratio": p.aspect_ratio, "aspect_ratio_locked": aspect_ratio_locked(p),
            "video_profile_id": p.video_profile_id, "video_resolution": p.video_resolution, "video_last_frame": p.video_last_frame,
            "use_native_audio": p.use_native_audio, "sound_only": p.sound_only,
            "voice_key": p.voice_key, "template_id": p.template_id,
            "subtitle_style": p.subtitle_style,
            "voice_style": p.voice_style, "speech_rate": p.speech_rate,
            "production": production_status(db, p, shots, preview),
            "autopilot": p.autopilot, "updated_at": iso(p.updated_at), "journal": p.journal or [],
            "publish_pack": p.publish_pack,
            "publish_stale": bool(p.publish_pack and p.publish_pack.get("signature") and p.publish_pack["signature"] != publish_signature(db, p, sig)),
            "publish_cover_outdated": bool(p.publish_pack and (
                p.publish_pack.get("cover_version") != poster.COVER_VERSION or p.publish_pack.get("cover_art_fallback")
            )),
        },
        "brief": {
            "raw_prompt": b.raw_prompt, "shop_name": b.shop_name, "name": b.name, "category": b.category,
            "price_text": b.price_text, "promo_text": b.promo_text, "selling_points": b.selling_points,
            "ingredients": b.ingredients, "visual_features": b.visual_features, "field_sources": b.field_sources,
            "is_locked": b.is_locked, "version": b.version,
        },
        "images": [{"id": a.id, "url": f"/media/{a.local_path}"} for a in product_images(db, p)],
        "concepts": [{
            "id": c.id, "round_no": c.round_no, "title": c.title, "tag": c.tag, "is_recommended": c.is_recommended,
            "theme": c.theme, "hook": c.hook, "script_summary": c.script_summary, "duration_sec": c.duration_sec,
            "style_bible": c.style_bible, "audio_tone": c.audio_tone, "director_rationale": c.director_rationale,
            "refine_instruction": c.refine_instruction, "cover_url": asset_url(db, c.cover_asset_id),
            "stale": c.brief_version != b.version,
        } for c in concepts],
        "style_bible": style or None,
        "edit_chips": director.edit_chips(b),
        "shots": shot_list,
        "total_duration": round(t0, 6),
        "narration_target": director.narration_target(len(shots), int(MAX_TOTAL) - (shop.CARD_SECONDS if shop.active_card() else 0)) if shots and not p.sound_only else 0,
        "end_card_seconds": shop.CARD_SECONDS if shots and shop.active_card() else 0,
        "preview": preview,
        "preview_stale": bool(shots) and (not preview or preview["signature"] != sig or (
            preview["status"] == "succeeded" and not p.sound_only and preview["caption_version"] != CAPTION_VERSION
        )),
        "export": job_dict("export"),
        "stats": {
            "video_generations": len(video_tasks),
            "keyframe_generations": len(kf_all),
            "failed": sum(1 for t in tasks if t.status == "failed"),
            "generation_seconds": round(gen_secs, 1),
            "running": sum(1 for t in tasks if t.status in ("pending", "running")),
        },
        "providers": providers_info(p),
    }


# ================================================================ autopilot
def _set_auto(pid: str, **kw):
    with session_scope() as db:
        p = db.get(Project, pid)
        p.autopilot = {**(p.autopilot or {}), **kw}


async def _wait_tasks(pid: str, kind: str, timeout: float = 1800):
    deadline = asyncio.get_running_loop().time() + timeout
    while True:
        with session_scope() as db:
            p = db.get(Project, pid)
            shots = project_shots(db, p)
            open_n = db.scalar(select(func.count()).select_from(GenerationTask).where(
                GenerationTask.project_id == pid, GenerationTask.task_kind == kind,
                GenerationTask.status.in_(["pending", "running"])))
        if not open_n:
            return shots
        if asyncio.get_running_loop().time() > deadline:
            raise RuntimeError("等待生成超时")
        await asyncio.sleep(1.5)


async def run_autopilot(pid: str):
    try:
        with session_scope() as db:
            p = get_project(db, pid)
            if not p.brief.name or (product_images(db, p) and not p.brief.visual_features):
                _set_auto(pid, step=1, message="AI 正在识别商品与需求…")
                await analyze(db, p, None)
                db.commit()
            p = get_project(db, pid)
            if not p.brief.is_locked:
                update_brief(db, p, {}, lock=True)
                db.commit()
            p = get_project(db, pid)
            concept = selected_concept(db, p)
            if not concept or concept.brief_version != p.brief.version:
                _set_auto(pid, step=2, message="导演正在构思创意方案…")
                rows = await generate_concepts(db, p, "")
                db.commit()
                rec = next((r for r in rows if r.is_recommended), rows[0])
                select_concept(db, get_project(db, pid), rec.id)
                db.commit()
            p = get_project(db, pid)
            if not project_shots(db, p):
                _set_auto(pid, step=3, message="正在拆解分镜…")
                await generate_storyboard(db, p)
                db.commit()
            if not p.sound_only:
                _set_auto(pid, step=3, message="正在补充口播并试配，画面时长由实测配音决定…")
            # Progress is committed in another session and updates the project's timestamp.
            db.refresh(p)
            await ensure_voice_timing(db, p, for_video=True)
            db.commit()
            _set_auto(pid, step=3, message="正在准备商品参考图和分镜首帧…")
            for s in project_shots(db, get_project(db, pid)):
                if not s.keyframe_asset_id:
                    enqueue_keyframe(db, s)
        shots = await _wait_tasks(pid, "keyframe")
        with session_scope() as db:
            for s in shots:
                shot = db.get(Shot, s.id)
                if not shot.keyframe_asset_id:
                    raise RuntimeError(f"镜头 {s.order_index + 1} 首帧生成失败，请在第 3 步重试")
                shot.keyframe_approved = True
        _set_auto(pid, step=4, message="正在生成视频镜头（可能需要几分钟）…")
        with session_scope() as db:
            for s in project_shots(db, get_project(db, pid)):
                if not active_video_asset(db, s) or video_too_short(db, s):
                    enqueue_video(db, s)
        await _wait_tasks(pid, "video")
        with session_scope() as db:
            missing = [s.order_index + 1 for s in project_shots(db, get_project(db, pid))
                       if not active_video_asset(db, s) or video_too_short(db, s)]
            if missing:
                raise RuntimeError(f"镜头 {missing} 视频生成失败，请在第 4 步重试")
        _set_auto(pid, step=5, message="正在合成预览…")
        with session_scope() as db:
            job = enqueue_render(db, get_project(db, pid), "preview")
            jid = job.id
        deadline = asyncio.get_running_loop().time() + 600
        while True:
            with session_scope() as db:
                st = db.get(ExportJob, jid).status
            if st in ("succeeded", "failed"):
                break
            if asyncio.get_running_loop().time() >= deadline:
                raise RuntimeError("等待预览合成超时，请到第 5 步查看进度或重新合成。")
            await asyncio.sleep(1)
        if st == "failed":
            with session_scope() as db:
                raise RuntimeError(db.get(ExportJob, jid).error_message or "预览合成失败")
        try:
            _set_auto(pid, message="成片预览已就绪，正在生成发布封面…")
            with session_scope() as db:
                await publish_pack(db, get_project(db, pid))
        except Exception:
            journal_message = "成片已就绪，发布文案可在发布助手中重新生成。"
        else:
            journal_message = "成片与双平台发布包已就绪"
        _set_auto(pid, running=False, step=5, message=journal_message, error=None)
    except HTTPException as e:
        _set_auto(pid, running=False, error=str(e.detail))
    except Exception as e:  # noqa: BLE001
        _set_auto(pid, running=False, error=str(e)[:500])


def start_autopilot(db: Session, p: Project):
    if p.autopilot and p.autopilot.get("running"):
        return
    p.autopilot = {"running": True, "step": 1, "message": "一键导演已启动…", "error": None, "started_at": iso(now())}
    db.commit()
    worker.spawn(run_autopilot(p.id))
