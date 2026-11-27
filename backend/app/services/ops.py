"""Business operations shared by API routes and the autopilot ("一键导演")."""
from __future__ import annotations

import asyncio
import io
import shutil

from fastapi import HTTPException
from PIL import Image, ImageDraw, ImageOps
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import STORAGE_DIR
from ..db import session_scope
from ..models import CreativeBrief, ExportJob, GenerationTask, MediaAsset, Project, ProductBrief, Shot, iso, new_id, now
from . import director
from .bootstrap_assets import DEMO_DIR
from .media import abs_path, fit_cover, register_asset, short_hash
from .providers import get_tts_provider, get_video_provider
from .render import MAX_TOTAL, MIN_TOTAL
from .worker import active_video_asset, keyframe_hash, new_seed, worker

EDITABLE_SHOT_FIELDS = {
    "title", "duration_sec", "camera_scale", "camera_movement", "visual_description_zh", "director_intent_zh",
    "narration_text", "subtitle_text", "overlay_badge_text", "keyframe_prompt", "video_prompt",
}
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
    p = Project(title=title or "未命名项目")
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
    p.platform, p.campaign_goal, p.is_demo = demo["platform"], demo["campaign_goal"], True
    p.brief.raw_prompt = demo["raw_prompt"]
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
    images = [abs_path(a) for a in product_images(db, p)]
    db.commit()
    fields, sources = await director.analyze(b.raw_prompt, [i for i in images if i])
    b = db.get(ProductBrief, b.id)
    for k, v in fields.items():
        if k in BRIEF_FIELDS:
            setattr(b, k, v)
    b.field_sources = sources
    b.is_locked = False
    if b.name and p.title in ("未命名项目", ""):
        p.title = f"{b.name} · 新品宣传"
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
def _make_cover(db: Session, p: Project, palette: list[str]) -> MediaAsset | None:
    imgs = product_images(db, p)
    if not imgs:
        return None
    W, H = 540, 720
    with Image.open(abs_path(imgs[0])) as src:
        cover = fit_cover(src.convert("RGB"), (W, H))
    d = ImageDraw.Draw(cover, "RGBA")
    d.rectangle([0, H - 70, W, H], fill=(255, 255, 255, 200))
    for i, c in enumerate(palette[:5]):
        x = 24 + i * 52
        d.ellipse([x, H - 54, x + 38, H - 16], fill=c, outline=(255, 255, 255, 255), width=3)
    out = STORAGE_DIR / "covers" / f"{p.id}_{short_hash(palette, imgs[0].id)}.jpg"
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
    items = await director.generate_concepts(b, p.platform, refine, previous)
    rows = []
    for c in items:
        row = CreativeBrief(project_id=p.id, round_no=last_round + 1, brief_version=b.version, refine_instruction=refine, **c)
        cover = _make_cover(db, p, c["style_bible"].get("palette", []))
        row.cover_asset_id = cover.id if cover else None
        db.add(row)
        rows.append(row)
    db.flush()
    touch(p)
    return rows


def select_concept(db: Session, p: Project, concept_id: str):
    c = db.get(CreativeBrief, concept_id)
    if not c or c.project_id != p.id:
        raise HTTPException(404, "创意方案不存在")
    p.selected_concept_id = c.id
    if p.stage in ("input", "concept"):
        p.stage = "storyboard"
    touch(p)


# ================================================================ step 3
async def generate_storyboard(db: Session, p: Project) -> list[Shot]:
    concept = selected_concept(db, p)
    if not concept:
        raise HTTPException(400, "请先选择一个创意方案")
    existing = list(db.scalars(select(Shot).where(Shot.concept_id == concept.id)))
    db.commit()
    items = await director.generate_storyboard(p.brief, concept)
    for s in existing:
        db.delete(db.get(Shot, s.id))
    imgs = product_images(db, p)
    ref_id = imgs[0].id if imgs else None
    shots = []
    for i, s in enumerate(items):
        shot = Shot(project_id=p.id, concept_id=concept.id, order_index=i, ref_asset_id=ref_id, **s)
        db.add(shot)
        shots.append(shot)
    p.stage = "storyboard"
    touch(p)
    db.flush()
    return shots


def patch_shot(db: Session, shot: Shot, data: dict) -> Shot:
    for k, v in data.items():
        if k not in EDITABLE_SHOT_FIELDS or v is None:
            continue
        if k == "duration_sec":
            v = int(v)
            if not 3 <= v <= 5:
                raise HTTPException(422, "单镜时长需在 3–5 秒之间")
        setattr(shot, k, v)
    lim = director.char_limit(shot.duration_sec)
    for k, label in (("narration_text", "口播"), ("subtitle_text", "字幕")):
        if len(getattr(shot, k) or "") > lim:
            raise HTTPException(422, f"{label}超出 {lim} 字（{shot.duration_sec} 秒镜头建议上限），请精简")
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


def enqueue_keyframe(db: Session, shot: Shot) -> GenerationTask:
    open_t = _has_open_task(db, shot, "keyframe")
    if open_t:
        return open_t  # idempotent
    concept = db.get(CreativeBrief, shot.concept_id)
    t = GenerationTask(
        project_id=shot.project_id, shot_id=shot.id, task_kind="keyframe",
        version_no=_next_version(db, shot, "keyframe"),
        prompt_used=director.keyframe_prompt(shot, concept.style_bible or {}),
        input_ref_asset_ids=[shot.ref_asset_id] if shot.ref_asset_id else [],
        params={"size": "1080x1920"},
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
    provider = get_video_provider()
    # first/last-frame: a process shot followed by the hero shot ends on the hero keyframe
    last_frame_id = None
    nxt = db.scalar(select(Shot).where(Shot.concept_id == shot.concept_id, Shot.order_index == shot.order_index + 1))
    if shot.shot_type == "process" and nxt and nxt.shot_type == "hero" and nxt.keyframe_asset_id:
        last_frame_id = nxt.keyframe_asset_id
    t = GenerationTask(
        project_id=shot.project_id, shot_id=shot.id, task_kind="video",
        version_no=_next_version(db, shot, "video"),
        prompt_used=director.video_prompt(shot, concept.style_bible or {}),
        input_keyframe_asset_id=shot.keyframe_asset_id,
        input_ref_asset_ids=[shot.ref_asset_id] if shot.ref_asset_id else [],
        seed=new_seed(), user_feedback_zh=feedback, change_summary_zh=summary,
        params={
            "duration": shot.duration_sec, "gen_duration": provider.gen_duration(shot.duration_sec),
            "base_prompt": shot.video_prompt, "last_frame_asset_id": last_frame_id, "ratio": "9:16",
        },
    )
    db.add(t)
    p = db.get(Project, shot.project_id)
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


def select_version(db: Session, shot: Shot, task_id: str):
    t = db.get(GenerationTask, task_id)
    if not t or t.shot_id != shot.id or t.task_kind != "video" or t.status != "succeeded":
        raise HTTPException(400, "该版本不可用")
    shot.active_video_task_id = t.id
    if (t.params or {}).get("base_prompt"):
        shot.video_prompt = t.params["base_prompt"]


# ================================================================ render
def render_signature(db: Session, p: Project) -> str:
    parts = []
    for s in project_shots(db, p):
        v = active_video_asset(db, s)
        parts.append([v.id if v else s.keyframe_asset_id, s.duration_sec, s.narration_text])
    return short_hash(parts, p.bgm_id, get_tts_provider().cache_key)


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
        if existing.status != "succeeded" or (existing.output_asset_id and abs_path(db.get(MediaAsset, existing.output_asset_id)).exists()):
            return existing
    job = ExportJob(project_id=p.id, kind=kind, signature=sig, config_snapshot={
        "bgm_id": p.bgm_id,
        "confirmations": confirmations or {},
        "shots": [{"id": s.id, "duration": s.duration_sec, "subtitle": s.subtitle_text, "narration": s.narration_text,
                   "badge": s.overlay_badge_text, "video_task": s.active_video_task_id} for s in shots],
        "facts": {"name": p.brief.name, "price": p.brief.price_text, "promo": p.brief.promo_text},
    })
    db.add(job)
    db.commit()
    worker.submit_job(job.id)
    return job


# ================================================================ checklist
def checklist(db: Session, p: Project) -> dict:
    b = p.brief
    shots = project_shots(db, p)
    total = sum(s.duration_sec for s in shots)
    items = []

    def add(key, label, ok, detail="", blocking=True, manual=False):
        items.append({"key": key, "label": label, "ok": ok, "detail": detail, "blocking": blocking, "manual": manual})

    add("facts_locked", "商品事实已锁定", bool(b and b.is_locked), "" if b and b.is_locked else "回到第 1 步确认商品信息")
    add("duration", "总时长 15–30 秒（系统判定）", MIN_TOTAL <= total <= MAX_TOTAL, f"当前 {total} 秒")
    missing = [i + 1 for i, s in enumerate(shots) if not active_video_asset(db, s)]
    add("videos", "所有镜头已生成视频", bool(shots) and not missing, f"镜头 {missing} 未完成" if missing else "")
    stale = []
    for i, s in enumerate(shots):
        t = db.get(GenerationTask, s.active_video_task_id) if s.active_video_task_id else None
        if t and t.input_keyframe_asset_id != s.keyframe_asset_id:
            stale.append(i + 1)
    add("stale", "没有过期的镜头视频", not stale, f"镜头 {stale} 的首帧已更换，视频已过期" if stale else "", blocking=False)
    fact_problems, extreme, too_long = [], [], []
    for i, s in enumerate(shots):
        for field in (s.narration_text, s.subtitle_text, s.overlay_badge_text):
            for issue in director.fact_issues(field, b.price_text, b.promo_text):
                fact_problems.append(f"镜头{i + 1}：{issue}")
            for w in director.find_extreme_words(field):
                extreme.append(f"镜头{i + 1}「{w}」")
        lim = director.char_limit(s.duration_sec)
        if len(s.narration_text) > lim or len(s.subtitle_text) > lim:
            too_long.append(i + 1)
    add("facts_match", "价格与活动信息与事实锁一致", not fact_problems, "；".join(fact_problems[:4]))
    add("ad_law", "无广告法极限词", not extreme, "、".join(extreme[:6]))
    add("subtitle_len", "字幕/口播字数符合镜头时长", not too_long, f"镜头 {too_long} 偏长" if too_long else "")
    add("appearance", "商品外观与实物一致（请人工确认）", False, "请对照你的照片检查杯型、颜色与装饰", blocking=False, manual=True)
    return {"total_duration": total, "items": items}


# ================================================================ aggregate
def task_dict(t: GenerationTask, db: Session) -> dict:
    asset = db.get(MediaAsset, t.result_asset_id) if t.result_asset_id else None
    elapsed = None
    if t.started_at and t.finished_at:
        elapsed = round((t.finished_at - t.started_at).total_seconds(), 1)
    return {
        "id": t.id, "kind": t.task_kind, "version_no": t.version_no, "status": t.status, "provider": t.provider,
        "model_name": t.model_name, "error": t.error_message, "feedback": t.user_feedback_zh,
        "change_summary": t.change_summary_zh, "prompt_used": t.prompt_used,
        "url": f"/media/{asset.local_path}" if asset else None, "is_mock": bool(asset.is_mock) if asset else None,
        "input_keyframe_asset_id": t.input_keyframe_asset_id, "elapsed_sec": elapsed,
        "created_at": iso(t.created_at),
    }


def asset_url(db: Session, aid: str | None) -> str | None:
    a = db.get(MediaAsset, aid) if aid else None
    return f"/media/{a.local_path}" if a else None


def aggregate(db: Session, p: Project) -> dict:
    from .overlay import ensure_overlay
    from .providers import providers_info

    b = p.brief
    concepts = list(db.scalars(select(CreativeBrief).where(CreativeBrief.project_id == p.id).order_by(CreativeBrief.round_no, CreativeBrief.created_at)))
    shots = project_shots(db, p)
    concept = selected_concept(db, p)
    style = (concept.style_bible if concept else {}) or {}
    tasks = list(db.scalars(select(GenerationTask).where(GenerationTask.project_id == p.id).order_by(GenerationTask.version_no)))
    shot_list, t0 = [], 0
    for i, s in enumerate(shots):
        st = [t for t in tasks if t.shot_id == s.id]
        kf_tasks = [t for t in st if t.task_kind == "keyframe"]
        vid_tasks = [t for t in st if t.task_kind == "video"]
        active = next((t for t in vid_tasks if t.id == s.active_video_task_id), None)
        overlay = ensure_overlay(s, b, i == len(shots) - 1)
        kf_asset = db.get(MediaAsset, s.keyframe_asset_id) if s.keyframe_asset_id else None
        shot_list.append({
            "id": s.id, "order_index": s.order_index, "shot_type": s.shot_type, "title": s.title,
            "duration_sec": s.duration_sec, "camera_scale": s.camera_scale, "camera_movement": s.camera_movement,
            "visual_description_zh": s.visual_description_zh, "director_intent_zh": s.director_intent_zh,
            "photo_elements_zh": s.photo_elements_zh, "ai_elements_zh": s.ai_elements_zh,
            "narration_text": s.narration_text, "subtitle_text": s.subtitle_text, "overlay_badge_text": s.overlay_badge_text,
            "keyframe_prompt": s.keyframe_prompt, "video_prompt": s.video_prompt,
            "char_limit": director.char_limit(s.duration_sec),
            "ref_url": asset_url(db, s.ref_asset_id),
            "keyframe_url": f"/media/{kf_asset.local_path}" if kf_asset else None,
            "keyframe_is_mock": bool(kf_asset.is_mock) if kf_asset else None,
            "keyframe_approved": s.keyframe_approved,
            "keyframe_task": task_dict(kf_tasks[-1], db) if kf_tasks else None,
            "keyframe_stale": bool(s.keyframe_asset_id) and s.keyframe_source_hash != keyframe_hash(s, style),
            "video_versions": [task_dict(t, db) for t in vid_tasks],
            "active_video_task_id": s.active_video_task_id,
            "video_stale": bool(active and active.input_keyframe_asset_id != s.keyframe_asset_id),
            "tts_stale": bool(s.narration_text) and s.tts_text != s.narration_text,
            "overlay_url": f"/media/overlays/{overlay.name}",
            "start": t0, "end": t0 + s.duration_sec,
        })
        t0 += s.duration_sec

    def job_dict(kind):
        j = db.scalar(select(ExportJob).where(ExportJob.project_id == p.id, ExportJob.kind == kind).order_by(ExportJob.created_at.desc()))
        if not j:
            return None
        return {"id": j.id, "status": j.status, "url": asset_url(db, j.output_asset_id), "duration_sec": j.duration_sec,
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
            "autopilot": p.autopilot, "updated_at": iso(p.updated_at),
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
        "shots": shot_list,
        "total_duration": t0,
        "preview": preview,
        "preview_stale": bool(shots) and (not preview or preview["signature"] != sig),
        "export": job_dict("export"),
        "stats": {
            "video_generations": len(video_tasks),
            "keyframe_generations": len(kf_all),
            "failed": sum(1 for t in tasks if t.status == "failed"),
            "generation_seconds": round(gen_secs, 1),
            "running": sum(1 for t in tasks if t.status in ("pending", "running")),
        },
        "providers": providers_info(),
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
            if not p.brief.name:
                _set_auto(pid, step=1, message="AI 正在识别商品与需求…")
                await analyze(db, p, None)
                db.commit()
            p = get_project(db, pid)
            if not p.brief.is_locked:
                if not p.brief.price_text:
                    raise RuntimeError("没有从你的描述里找到价格，请在第 1 步补充后再试")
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
            _set_auto(pid, step=3, message="正在生成分镜首帧图…")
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
                if not active_video_asset(db, s):
                    enqueue_video(db, s)
        await _wait_tasks(pid, "video")
        with session_scope() as db:
            missing = [s.order_index + 1 for s in project_shots(db, get_project(db, pid)) if not active_video_asset(db, s)]
            if missing:
                raise RuntimeError(f"镜头 {missing} 视频生成失败，请在第 4 步重试")
        _set_auto(pid, step=5, message="正在合成预览…")
        with session_scope() as db:
            job = enqueue_render(db, get_project(db, pid), "preview")
            jid = job.id
        while True:
            with session_scope() as db:
                st = db.get(ExportJob, jid).status
            if st in ("succeeded", "failed"):
                break
            await asyncio.sleep(1)
        _set_auto(pid, running=False, step=5, message="成片预览已就绪，可以检查并导出", error=None)
    except HTTPException as e:
        _set_auto(pid, running=False, error=str(e.detail))
    except Exception as e:  # noqa: BLE001
        _set_auto(pid, running=False, error=str(e)[:500])


def start_autopilot(db: Session, p: Project):
    if p.autopilot and p.autopilot.get("running"):
        return
    p.autopilot = {"running": True, "step": 1, "message": "一键导演已启动…", "error": None}
    db.commit()
    worker.spawn(run_autopilot(p.id))
