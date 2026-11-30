import logging

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..db import get_db
from ..framing import AspectRatio, PORTRAIT
from ..models import CreativeBrief, ExportJob, GenerationTask, MediaAsset, Project, iso
from ..services import model_registry, ops
from ..services import shop, shot_recipes, templates
from ..services.archive import archive_summary
from ..services.bootstrap_assets import BGM_TRACKS
from ..services.media import abs_path
from ..services.overlay import ensure_overlay
from ..services.providers import providers_info, test_profile_connection
from ..services.worker import VideoSubmissionUncertain, worker

router = APIRouter(prefix="/api")
log = logging.getLogger("shopfilm.api")


# ---------------------------------------------------------------- bodies
class ProjectCreate(BaseModel):
    title: str | None = None
    raw_prompt: str | None = None
    product_name: str | None = None
    category: str | None = None
    price_text: str | None = None
    promo_text: str | None = None
    selling_points: list[str] | None = None
    campaign_goal: str = "new_launch"
    target_shot_count: int = 4
    aspect_ratio: AspectRatio | None = None
    video_profile_id: str | None = None
    video_resolution: str | None = None
    use_native_audio: bool = True
    sound_only: bool = False
    voice_key: str | None = None
    template_id: str | None = None
    bgm_id: str | None = None


class ProjectPatch(BaseModel):
    title: str | None = None
    campaign_goal: str | None = None
    bgm_id: str | None = None
    aspect_ratio: AspectRatio | None = None
    target_shot_count: int | None = None
    video_profile_id: str | None = None
    video_resolution: str | None = None
    video_last_frame: bool | None = None
    use_native_audio: bool | None = None
    sound_only: bool | None = None
    voice_key: str | None = None
    voice_style: str | None = None
    speech_rate: int | None = None
    template_id: str | None = None


class AnalyzeBody(BaseModel):
    raw_prompt: str | None = None


class BriefBody(BaseModel):
    shop_name: str | None = None
    name: str | None = None
    category: str | None = None
    price_text: str | None = None
    promo_text: str | None = None
    selling_points: list[str] | None = None
    ingredients: list[str] | None = None
    visual_features: str | None = None
    lock: bool = True


class RefineBody(BaseModel):
    refine: str = ""


class RegenerateBody(BaseModel):
    feedback: str = ""
    chips: list[str] = []


class KeyframeRegenerateBody(RegenerateBody):
    composition_only: bool = False


class SelectVersionBody(BaseModel):
    task_id: str


class ExportBody(BaseModel):
    confirmations: dict = {}


class ActiveModelBody(BaseModel):
    slot: str
    profile_id: str


class ModelOptionsBody(BaseModel):
    slot: str
    profile_id: str | None = None
    extra: dict = {}


class StoryboardGenerateBody(BaseModel):
    shot_count: int | None = None


class AddShotBody(BaseModel):
    after_shot_id: str | None = None
    shot_type: str = "process"


class CustomModelBody(BaseModel):
    id: str | None = None
    slot: str
    label: str
    provider_type: str | None = None
    provider_label: str = "自定义导入"
    model: str
    vlm_model: str = ""
    base_url: str = ""
    api_key: str = ""
    voice: str = ""
    voice_reference_audio: str = ""
    extra: dict = {}
    description: str = "用户自定义导入"
    activate: bool = True


class BatchImportBody(BaseModel):
    models: list[dict]


class VoiceBody(BaseModel):
    key: str | None = None
    style: str | None = None
    speech_rate: int | None = None


class VoicePreviewBody(BaseModel):
    key: str
    style: str | None = None
    speech_rate: int | None = None
    text: str | None = None


# ---------------------------------------------------------------- system
@router.get("/system/providers")
def system_providers():
    return providers_info()


@router.get("/system/models")
def system_models():
    return model_registry.registry_state()


@router.put("/system/models/active")
def system_set_active_model(body: ActiveModelBody):
    if body.slot not in model_registry.SLOTS:
        raise HTTPException(400, f"不支持的模型槽位：{body.slot}")
    try:
        model_registry.set_active(body.slot, body.profile_id)  # type: ignore[arg-type]
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return {"registry": model_registry.registry_state(), "providers": providers_info()}


@router.put("/system/models/options")
def system_update_model_options(body: ModelOptionsBody):
    if body.slot not in model_registry.SLOTS:
        raise HTTPException(400, f"不支持的模型槽位：{body.slot}")
    try:
        model_registry.update_profile_options(body.slot, body.extra, body.profile_id)  # type: ignore[arg-type]
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return {"registry": model_registry.registry_state(), "providers": providers_info()}


@router.post("/system/models/custom")
def system_upsert_custom_model(body: CustomModelBody):
    if not body.model.strip():
        raise HTTPException(400, "Model ID 不能为空")
    try:
        profile = model_registry.upsert_custom(body.model_dump())
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return {
        "profile": model_registry.serialize_profile(profile),
        "registry": model_registry.registry_state(),
        "providers": providers_info(),
    }


@router.post("/system/models/import")
def system_import_models(body: BatchImportBody):
    imported = model_registry.import_custom_batch(body.models)
    return {
        "imported_count": len(imported),
        "registry": model_registry.registry_state(),
        "providers": providers_info(),
    }


@router.delete("/system/models/custom/{pid}")
def system_delete_custom_model(pid: str):
    if not model_registry.delete_custom(pid):
        raise HTTPException(404, "自定义模型不存在")
    return {"registry": model_registry.registry_state(), "providers": providers_info()}


@router.post("/system/models/{pid}/test")
async def system_test_model(pid: str):
    try:
        return await test_profile_connection(pid)
    except ValueError as e:
        raise HTTPException(404, str(e)) from e


@router.get("/system/voices")
def system_voices():
    return model_registry.voice_state()


@router.put("/system/voices")
def system_set_voice(body: VoiceBody):
    try:
        state = model_registry.set_tts_voice(body.key, body.style, body.speech_rate)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return {**state, "providers": providers_info()}


@router.post("/system/voices/preview")
async def system_preview_voice(body: VoicePreviewBody):
    from ..services.providers import preview_voice

    try:
        url = await preview_voice(body.key, body.style, body.speech_rate, body.text)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"试听生成失败：{str(e)[:300]}") from e
    return {"url": url}


@router.get("/system/archive")
def system_archive():
    return archive_summary()


@router.get("/bgm")
def list_bgm():
    return [{k: v for k, v in t.items() if k != "file"} | {"url": f"/builtin/bgm/{t['file']}"} for t in BGM_TRACKS]


@router.get("/system/estimate")
def system_estimate(shot_count: int = 4, video_profile_id: str | None = None, video_resolution: str | None = None):
    if not 3 <= shot_count <= 8:
        raise HTTPException(422, "镜头数须为 3–8")
    try:
        return model_registry.estimate_production(
            shot_count, video_profile_id, video_resolution,
            end_card_seconds=shop.CARD_SECONDS if shop.active_card() else 0,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/shop")
def get_shop():
    return shop.load()


@router.get("/templates")
def list_templates():
    return templates.all_templates()


@router.get("/recipes")
def list_recipes():
    pack_labels = {"drink": "饮品", "dessert": "甜品烘焙", "generic": "通用商品"}
    items: dict[str, dict] = {}
    for pack_id, recipes in shot_recipes.PACKS.items():
        for r in recipes:
            if r.id in items:
                items[r.id]["packs"].append(pack_id)
                continue
            items[r.id] = {
                "id": r.id,
                "name": r.name,
                "pack": pack_id,
                "pack_label": pack_labels.get(pack_id, pack_id),
                "packs": [pack_id],
                "roles": list(r.roles),
                "ref_mode": r.ref_mode,
                "scale": r.scale,
                "camera": r.camera,
                "action": r.action,
                "job": r.job,
                "risk": r.risk,
                "hook": r.hook,
            }
    return list(items.values())


@router.put("/shop")
def put_shop(body: shop.ShopSettings):
    try:
        return shop.update(body.model_dump(exclude_unset=True))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/shop/assets/{kind}")
async def upload_shop_asset(kind: str, file: UploadFile = File(...)):
    if kind not in ("logo", "qr"):
        raise HTTPException(404, "不支持的店铺图片类型")
    data = await file.read(shop.MAX_IMAGE_BYTES + 1)
    if len(data) > shop.MAX_IMAGE_BYTES:
        raise HTTPException(413, "图片不能超过 12 MB")
    try:
        return shop.save_image(kind, data)
    except (OSError, ValueError) as exc:
        raise HTTPException(422, "无法读取图片，请上传 JPG、PNG 或 WebP") from exc


# ---------------------------------------------------------------- projects
@router.get("/projects")
def list_projects(db: Session = Depends(get_db)):
    from ..guest_access import guest_session

    query = select(Project).order_by(Project.updated_at.desc())
    if owner := guest_session.get():
        query = query.where(Project.guest_session == owner)
    rows = db.scalars(query).all()
    return [ops.project_summary(db, p) for p in rows]


def configure_project(p: Project, values: dict):
    if values.get("aspect_ratio") is None:
        values.pop("aspect_ratio", None)
    template_id = values.get("template_id")
    if template_id and template_id != p.template_id:
        template = templates.find(template_id)
        if not template:
            raise HTTPException(404, "模板不存在")
        values.setdefault("target_shot_count", template["shot_count"])
        values.setdefault("campaign_goal", template["goal"])
        values.setdefault("bgm_id", template["bgm_id"])
        voice = next((item for item in model_registry.voice_state()["voices"] if item["key"] == template["voice_key"]), None)
        if voice and voice["available"] and not model_registry.get_active_profile("tts").is_mock:
            values.setdefault("voice_key", voice["key"])
        p.subtitle_style = template["subtitle_style"]
        p.style_override = None
    elif "template_id" in values and not template_id and p.template_id:
        p.subtitle_style = "classic"
    count = values.get("target_shot_count")
    if count is not None and not 3 <= count <= 8:
        raise HTTPException(422, "镜头数须为 3–8")
    if values.get("sound_only", p.sound_only):
        values["target_shot_count"] = templates.SOUND_ONLY_SHOT_COUNT
    if "campaign_goal" in values and values["campaign_goal"] not in ops.CAMPAIGN_GOALS:
        raise HTTPException(422, "不支持的宣传目标")
    rate = values.get("speech_rate")
    if rate is not None and not -50 <= rate <= 100:
        raise HTTPException(422, "语速超出范围")
    try:
        if "video_profile_id" in values and values["video_profile_id"] != p.video_profile_id:
            values.setdefault("video_resolution", None)
        if "video_profile_id" in values or "video_resolution" in values:
            model_registry.video_profile(values.get("video_profile_id", p.video_profile_id), values.get("video_resolution", p.video_resolution))
        if "voice_key" in values:
            model_registry.project_voice(values["voice_key"])
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    for key, value in values.items():
        setattr(p, key, value)


@router.post("/projects")
def create_project(body: ProjectCreate, db: Session = Depends(get_db)):
    p = ops.create_project(db, body.title or (body.product_name.strip() if body.product_name else None))
    configure_project(
        p,
        body.model_dump(
            exclude={"title", "raw_prompt", "product_name", "category", "price_text", "promo_text", "selling_points"},
            exclude_unset=True,
        ),
    )
    p.brief.raw_prompt = body.raw_prompt or ""
    sources = dict(p.brief.field_sources or {})
    if body.product_name and body.product_name.strip():
        p.brief.name = body.product_name.strip()
        sources["name"] = "user_form"
    if body.category and body.category.strip():
        p.brief.category = body.category.strip()
        sources["category"] = "user_form"
    if body.price_text is not None and body.price_text.strip():
        p.brief.price_text = body.price_text.strip()
        sources["price_text"] = "user_form"
    if body.promo_text is not None and body.promo_text.strip():
        p.brief.promo_text = body.promo_text.strip()
        sources["promo_text"] = "user_form"
    if body.selling_points:
        cleaned = [x.strip() for x in body.selling_points if x and x.strip()][:5]
        if cleaned:
            p.brief.selling_points = cleaned
            sources["selling_points"] = "user_form"
    if sources:
        p.brief.field_sources = sources
    db.commit()
    return {"id": p.id}


@router.post("/projects/demo")
def create_demo(db: Session = Depends(get_db)):
    p = ops.create_demo_project(db)
    db.commit()
    return {"id": p.id}


@router.get("/projects/{pid}")
def get_project(pid: str, db: Session = Depends(get_db)):
    data = ops.aggregate(db, ops.get_project(db, pid))
    db.commit()
    return data


@router.patch("/projects/{pid}")
def patch_project(pid: str, body: ProjectPatch, db: Session = Depends(get_db)):
    p = ops.get_project(db, pid)
    prior_sound_only = p.sound_only
    values = body.model_dump(exclude_unset=True)
    ratio = values.pop("aspect_ratio", None)
    if ratio is not None and ratio != p.aspect_ratio:
        # Check the current row in the same write so a concurrent start cannot admit a format change.
        changed = db.execute(update(Project).where(
            Project.id == pid,
            Project.stage.in_(("input", "concept")),
            Project.autopilot["running"].as_boolean().is_not(True),
        ).values(aspect_ratio=ratio).execution_options(synchronize_session=False))
        if not changed.rowcount:
            raise HTTPException(409, "已进入分镜或拍摄，请复用为新作品后切换画幅")
        db.expire(p, ["aspect_ratio"])
    nullable = {"video_profile_id", "video_resolution", "video_last_frame", "voice_key", "voice_style", "speech_rate", "template_id"}
    configure_project(p, {key: val for key, val in values.items() if val is not None or key in nullable})
    if p.sound_only and not prior_sound_only:
        ops.apply_sound_only_timing(db, p)
    ops.touch(p)
    db.commit()
    return ops.aggregate(db, p)


@router.delete("/projects/{pid}")
def delete_project(pid: str, db: Session = Depends(get_db)):
    p = ops.get_project(db, pid)
    if ((p.autopilot and p.autopilot.get("running"))
            or db.scalar(select(GenerationTask.id).where(GenerationTask.project_id == pid, GenerationTask.status.in_(["pending", "running"])).limit(1))
            or db.scalar(select(ExportJob.id).where(ExportJob.project_id == pid, ExportJob.status.in_(["pending", "rendering"])).limit(1))):
        raise HTTPException(409, "作品正在生成，请在完成后删除")
    db.delete(p)
    db.commit()
    return {"ok": True}


@router.post("/projects/{pid}/reuse")
def reuse_project(pid: str, db: Session = Depends(get_db)):
    source = ops.get_project(db, pid)
    p = ops.create_project(db)
    for field in ("campaign_goal", "target_shot_count", "aspect_ratio", "video_profile_id", "video_resolution", "video_last_frame", "voice_key", "voice_style", "speech_rate", "template_id", "bgm_id", "subtitle_style", "use_native_audio", "sound_only"):
        setattr(p, field, getattr(source, field))
    if p.template_id and not templates.find(p.template_id):
        p.template_id = None
    shots = ops.project_shots(db, source)
    if shots and not p.sound_only:
        p.target_shot_count = max(3, min(8, len(shots)))
    concept = ops.selected_concept(db, source)
    if concept:
        p.style_override = {key: value for key, value in (concept.style_bible or {}).items() if key != "set"}
    db.commit()
    return {"id": p.id}


@router.post("/projects/{pid}/template")
def save_template(pid: str, db: Session = Depends(get_db)):
    p = ops.get_project(db, pid)
    concept = ops.selected_concept(db, p)
    shots = ops.project_shots(db, p)
    if not concept or len(shots) < 3:
        raise HTTPException(409, "完成至少 3 个镜头的分镜后可保存模板")
    actions = []
    for i, shot in enumerate(shots):
        fallback = "pull_back_outro" if i == len(shots) - 1 else "light_sweep" if i else "macro_push"
        recipe = shot_recipes.get(shot.recipe) or shot_recipes.BY_ID[fallback]
        actions.append({"id": recipe.id, "name": recipe.name})
    cover = ops.project_summary(db, p)["thumb"] or templates.BUILTINS[0]["covers"][p.aspect_ratio]
    style = {key: value for key, value in (concept.style_bible or {}).items() if key != "set"}
    return templates.save({
        "source": p.id, "title": p.title, "category": p.brief.category or "通用", "goal": p.campaign_goal,
        "description": "沿用这条作品的镜头结构、光线和声音风格。",
        "shot_count": len(shots), "duration": round(sum(shot.timeline_duration for shot in shots), 6),
        "shots": actions, "style_bible": style, "bgm_id": p.bgm_id, "subtitle_style": p.subtitle_style,
        "subtitle_name": templates.SUBTITLE_NAMES.get(p.subtitle_style, templates.SUBTITLE_NAMES["classic"]),
        "voice_key": p.voice_key or model_registry.voice_state()["current"]["key"], "cover_url": cover,
        "aspect_ratio": p.aspect_ratio,
    })


@router.post("/projects/{pid}/autopilot")
def autopilot(pid: str, db: Session = Depends(get_db)):
    ops.start_autopilot(db, ops.get_project(db, pid))
    return {"ok": True}


# ---------------------------------------------------------------- step 1
@router.post("/projects/{pid}/assets")
async def upload_assets(pid: str, files: list[UploadFile] = File(...), db: Session = Depends(get_db)):
    p = ops.get_project(db, pid)
    if len(ops.product_images(db, p)) + len(files) > 3:
        raise HTTPException(400, "最多上传 3 张商品图")
    for f in files:
        ops.save_product_image(db, p, await f.read())
    ops.touch(p)
    db.commit()
    return ops.aggregate(db, p)


@router.delete("/projects/{pid}/assets/{aid}")
def delete_asset(pid: str, aid: str, db: Session = Depends(get_db)):
    a = db.get(MediaAsset, aid)
    if not a or a.project_id != pid or a.asset_type != "product_image":
        raise HTTPException(404, "图片不存在")
    db.delete(a)
    db.commit()
    return ops.aggregate(db, ops.get_project(db, pid))


@router.post("/projects/{pid}/analyze")
async def analyze(pid: str, body: AnalyzeBody, db: Session = Depends(get_db)):
    p = ops.get_project(db, pid)
    try:
        await ops.analyze(db, p, body.raw_prompt)
    except HTTPException:
        raise
    except Exception as exc:
        log.exception("Product analysis failed")
        raise HTTPException(502, "商品识别失败，请稍后重试，或在「模型配置」中检查识图模型。") from exc
    db.commit()
    return ops.aggregate(db, ops.get_project(db, pid))


@router.put("/projects/{pid}/product-brief")
def put_brief(pid: str, body: BriefBody, db: Session = Depends(get_db)):
    p = ops.get_project(db, pid)
    ops.update_brief(db, p, body.model_dump(exclude={"lock"}), body.lock)
    db.commit()
    return ops.aggregate(db, p)


# ---------------------------------------------------------------- step 2
@router.post("/projects/{pid}/concepts/generate")
async def gen_concepts(pid: str, body: RefineBody, db: Session = Depends(get_db)):
    p = ops.get_project(db, pid)
    try:
        await ops.generate_concepts(db, p, body.refine.strip())
    except HTTPException:
        raise
    except Exception as exc:
        log.exception("Creative generation failed")
        raise HTTPException(502, "创意生成失败，请稍后重试，或在「模型配置」中检查文本模型。") from exc
    db.commit()
    return ops.aggregate(db, ops.get_project(db, pid))


@router.post("/projects/{pid}/concepts/{cid}/select")
def select_concept(pid: str, cid: str, db: Session = Depends(get_db)):
    p = ops.get_project(db, pid)
    ops.select_concept(db, p, cid)
    db.commit()
    return ops.aggregate(db, p)


# ---------------------------------------------------------------- step 3
@router.post("/projects/{pid}/storyboard/generate")
async def gen_storyboard(pid: str, body: StoryboardGenerateBody | None = None, db: Session = Depends(get_db)):
    p = ops.get_project(db, pid)
    try:
        await ops.generate_storyboard(db, p, shot_count=body.shot_count if body else None)
    except HTTPException:
        raise
    except Exception as exc:
        log.exception("Storyboard generation failed")
        raise HTTPException(502, "分镜生成失败，请稍后重试，或在「模型配置」中检查文本模型。") from exc
    db.commit()
    try:
        await ops.prepare_voice(db, ops.get_project(db, pid), expand=True)
        db.commit()
    except Exception:  # noqa: BLE001 — keep the draft editable for a retry
        db.rollback()
    return ops.aggregate(db, ops.get_project(db, pid))


@router.post("/projects/{pid}/shots")
def create_shot(pid: str, body: AddShotBody | None = None, db: Session = Depends(get_db)):
    p = ops.get_project(db, pid)
    b = body or AddShotBody()
    ops.add_shot(db, p, after_shot_id=b.after_shot_id, shot_type=b.shot_type)
    db.commit()
    return ops.aggregate(db, ops.get_project(db, pid))


@router.delete("/shots/{sid}")
def remove_shot(sid: str, db: Session = Depends(get_db)):
    p = ops.delete_shot(db, ops.get_shot(db, sid))
    db.commit()
    return ops.aggregate(db, p)


@router.post("/projects/{pid}/voice/prepare")
async def prepare_voice(pid: str, expand: bool = False, db: Session = Depends(get_db)):
    try:
        info = await ops.prepare_voice(db, ops.get_project(db, pid), expand=expand)
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"配音失败：{str(e)[:300]}") from e
    db.commit()
    return {**ops.aggregate(db, ops.get_project(db, pid)), "voice": info}


@router.patch("/shots/{sid}")
def patch_shot(sid: str, body: dict, db: Session = Depends(get_db)):
    shot = ops.patch_shot(db, ops.get_shot(db, sid), body)
    db.commit()
    p = ops.get_project(db, shot.project_id)
    shots = ops.project_shots(db, p)
    overlay = ensure_overlay(shot, p.brief, shot.id == shots[-1].id if shots else False, aspect_ratio=p.aspect_ratio)
    return {"ok": True, "overlay_url": f"/media/overlays/{overlay.name}"}


@router.post("/projects/{pid}/keyframes/generate-all")
async def gen_keyframes(pid: str, only_missing: bool = True, db: Session = Depends(get_db)):
    p = ops.get_project(db, pid)
    for s in ops.project_shots(db, p):
        if not only_missing or not s.keyframe_asset_id:
            ops.enqueue_keyframe(db, s)
    return ops.aggregate(db, p)


@router.post("/shots/{sid}/keyframe/regenerate")
async def regen_keyframe(sid: str, body: KeyframeRegenerateBody | None = None, db: Session = Depends(get_db)):
    body = body or KeyframeRegenerateBody()
    t = await ops.regenerate_keyframe(
        db, ops.get_shot(db, sid), body.feedback, body.chips, composition_only=body.composition_only,
    )
    return {"task_id": t.id}


class ChooseBody(BaseModel):
    asset_id: str


@router.post("/shots/{sid}/keyframe/choose")
def choose_keyframe(sid: str, body: ChooseBody, db: Session = Depends(get_db)):
    ops.choose_keyframe(db, ops.get_shot(db, sid), body.asset_id)
    db.commit()
    return {"ok": True}


@router.post("/shots/{sid}/keyframe/approve")
def approve_keyframe(sid: str, approved: bool = True, db: Session = Depends(get_db)):
    s = ops.get_shot(db, sid)
    if approved and not s.keyframe_asset_id:
        raise HTTPException(400, "还没有首帧图")
    s.keyframe_approved = approved
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- step 4/5
def _resume_video(db: Session, sid: str) -> GenerationTask | None:
    try:
        return worker.resume_video(db, sid)
    except VideoSubmissionUncertain as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/projects/{pid}/videos/generate-all")
async def gen_videos(pid: str, db: Session = Depends(get_db)):
    p = ops.get_project(db, pid)
    shots = ops.project_shots(db, p)
    not_ready = [s.order_index + 1 for s in shots if not s.keyframe_asset_id or not s.keyframe_approved]
    if not_ready:
        raise HTTPException(400, f"请先审核通过镜头 {not_ready} 的首帧")
    await ops.ensure_voice_timing(db, p, for_video=True)
    db.commit()
    shots = ops.project_shots(db, p)
    for s in shots:
        if (not ops.active_video_asset(db, s) or ops.video_too_short(db, s)) and not _resume_video(db, s.id):
            ops.enqueue_video(db, s)
    return ops.aggregate(db, p)


@router.post("/shots/{sid}/video/generate")
async def gen_video(sid: str, db: Session = Depends(get_db)):
    shot = ops.get_shot(db, sid)
    retry = _resume_video(db, sid)
    if retry:
        return {"task_id": retry.id}
    await ops.ensure_voice_timing(db, ops.get_project(db, shot.project_id), for_video=True)
    db.commit()
    t = _resume_video(db, sid) or ops.enqueue_video(db, ops.get_shot(db, sid))
    return {"task_id": t.id}


@router.post("/shots/{sid}/video/regenerate")
async def regen_video(sid: str, body: RegenerateBody, db: Session = Depends(get_db)):
    if not body.feedback.strip() and not body.chips:
        raise HTTPException(400, "请选择快捷修改或输入修改意见")
    shot = ops.get_shot(db, sid)
    await ops.ensure_voice_timing(db, ops.get_project(db, shot.project_id), for_video=True)
    db.commit()
    t = await ops.regenerate_video(db, ops.get_shot(db, sid), body.feedback.strip(), body.chips)
    return {"task_id": t.id}


@router.post("/shots/{sid}/video/select")
def select_video(sid: str, body: SelectVersionBody, db: Session = Depends(get_db)):
    ops.select_version(db, ops.get_shot(db, sid), body.task_id)
    db.commit()
    return {"ok": True}


@router.get("/tasks/{tid}")
def get_task(tid: str, db: Session = Depends(get_db)):
    t = db.get(GenerationTask, tid)
    if not t:
        raise HTTPException(404, "任务不存在")
    return ops.task_dict(t, db)


@router.post("/projects/{pid}/preview")
async def preview(pid: str, db: Session = Depends(get_db)):
    p = ops.get_project(db, pid)
    await ops.ensure_voice_timing(db, p)
    j = ops.enqueue_render(db, p, "preview")
    return {"job_id": j.id}


@router.post("/projects/{pid}/publish-pack")
async def publish_pack(pid: str, db: Session = Depends(get_db)):
    try:
        await ops.publish_pack(db, ops.get_project(db, pid))
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"发布包生成失败：{str(e)[:300]}") from e
    db.commit()
    return ops.aggregate(db, ops.get_project(db, pid))


@router.get("/projects/{pid}/checklist")
def get_checklist(pid: str, db: Session = Depends(get_db)):
    return ops.checklist(db, ops.get_project(db, pid))


@router.post("/projects/{pid}/export")
async def export(pid: str, body: ExportBody, db: Session = Depends(get_db)):
    if not body.confirmations.get("appearance"):
        raise HTTPException(400, "请先人工确认商品外观与实物一致")
    p = ops.get_project(db, pid)
    await ops.ensure_voice_timing(db, p)
    j = ops.enqueue_render(db, p, "export", body.confirmations)
    return {"job_id": j.id}


@router.get("/exports/{jid}")
def get_export(jid: str, db: Session = Depends(get_db)):
    j = db.get(ExportJob, jid)
    if not j:
        raise HTTPException(404, "导出任务不存在")
    return {"id": j.id, "status": j.status, "duration_sec": j.duration_sec, "warnings": j.warnings, "error": j.error_message,
            "aspect_ratio": (j.config_snapshot or {}).get("aspect_ratio", PORTRAIT),
            "url": ops.asset_url(db, j.output_asset_id)}


@router.get("/exports/{jid}/download")
def download_export(jid: str, db: Session = Depends(get_db)):
    j = db.get(ExportJob, jid)
    if not j or j.status != "succeeded":
        raise HTTPException(404, "成片尚未就绪")
    path = abs_path(db.get(MediaAsset, j.output_asset_id))
    return FileResponse(path, media_type="video/mp4", filename=path.name)
