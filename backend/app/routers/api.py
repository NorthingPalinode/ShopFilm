from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import CreativeBrief, ExportJob, GenerationTask, MediaAsset, Project, iso
from ..services import model_registry, ops
from ..services.archive import archive_summary
from ..services.bootstrap_assets import BGM_TRACKS
from ..services.media import abs_path
from ..services.overlay import ensure_overlay
from ..services.providers import providers_info, test_profile_connection

router = APIRouter(prefix="/api")


# ---------------------------------------------------------------- bodies
class ProjectCreate(BaseModel):
    title: str | None = None


class ProjectPatch(BaseModel):
    title: str | None = None
    platform: str | None = None
    campaign_goal: str | None = None
    bgm_id: str | None = None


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


class SelectVersionBody(BaseModel):
    task_id: str


class ExportBody(BaseModel):
    confirmations: dict = {}


class ActiveModelBody(BaseModel):
    slot: str
    profile_id: str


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


@router.get("/system/archive")
def system_archive():
    return archive_summary()


@router.get("/bgm")
def list_bgm():
    return [{k: v for k, v in t.items() if k != "file"} | {"url": f"/builtin/bgm/{t['file']}"} for t in BGM_TRACKS]


# ---------------------------------------------------------------- projects
@router.get("/projects")
def list_projects(db: Session = Depends(get_db)):
    rows = db.scalars(select(Project).order_by(Project.updated_at.desc())).all()
    out = []
    for p in rows:
        imgs = ops.product_images(db, p)
        out.append({
            "id": p.id, "title": p.title, "stage": p.stage, "is_demo": p.is_demo,
            "updated_at": iso(p.updated_at),
            "thumb": f"/media/{imgs[0].local_path}" if imgs else None,
        })
    return out


@router.post("/projects")
def create_project(body: ProjectCreate, db: Session = Depends(get_db)):
    p = ops.create_project(db, body.title)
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
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(p, k, v)
    ops.touch(p)
    db.commit()
    return ops.aggregate(db, p)


@router.delete("/projects/{pid}")
def delete_project(pid: str, db: Session = Depends(get_db)):
    db.delete(ops.get_project(db, pid))
    db.commit()
    return {"ok": True}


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
    await ops.analyze(db, p, body.raw_prompt)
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
    await ops.generate_concepts(db, p, body.refine.strip())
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
async def gen_storyboard(pid: str, db: Session = Depends(get_db)):
    p = ops.get_project(db, pid)
    await ops.generate_storyboard(db, p)
    db.commit()
    return ops.aggregate(db, ops.get_project(db, pid))


@router.patch("/shots/{sid}")
def patch_shot(sid: str, body: dict, db: Session = Depends(get_db)):
    shot = ops.patch_shot(db, ops.get_shot(db, sid), body)
    db.commit()
    p = ops.get_project(db, shot.project_id)
    shots = ops.project_shots(db, p)
    overlay = ensure_overlay(shot, p.brief, shot.id == shots[-1].id if shots else False)
    return {"ok": True, "overlay_url": f"/media/overlays/{overlay.name}"}


@router.post("/projects/{pid}/keyframes/generate-all")
def gen_keyframes(pid: str, only_missing: bool = True, db: Session = Depends(get_db)):
    p = ops.get_project(db, pid)
    for s in ops.project_shots(db, p):
        if not only_missing or not s.keyframe_asset_id:
            ops.enqueue_keyframe(db, s)
    return ops.aggregate(db, p)


@router.post("/shots/{sid}/keyframe/regenerate")
def regen_keyframe(sid: str, db: Session = Depends(get_db)):
    t = ops.enqueue_keyframe(db, ops.get_shot(db, sid))
    return {"task_id": t.id}


@router.post("/shots/{sid}/keyframe/approve")
def approve_keyframe(sid: str, approved: bool = True, db: Session = Depends(get_db)):
    s = ops.get_shot(db, sid)
    if approved and not s.keyframe_asset_id:
        raise HTTPException(400, "还没有首帧图")
    s.keyframe_approved = approved
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- step 4/5
@router.post("/projects/{pid}/videos/generate-all")
def gen_videos(pid: str, db: Session = Depends(get_db)):
    p = ops.get_project(db, pid)
    shots = ops.project_shots(db, p)
    not_ready = [s.order_index + 1 for s in shots if not s.keyframe_asset_id or not s.keyframe_approved]
    if not_ready:
        raise HTTPException(400, f"请先审核通过镜头 {not_ready} 的首帧")
    for s in shots:
        if not ops.active_video_asset(db, s):
            ops.enqueue_video(db, s)
    return ops.aggregate(db, p)


@router.post("/shots/{sid}/video/generate")
def gen_video(sid: str, db: Session = Depends(get_db)):
    t = ops.enqueue_video(db, ops.get_shot(db, sid))
    return {"task_id": t.id}


@router.post("/shots/{sid}/video/regenerate")
async def regen_video(sid: str, body: RegenerateBody, db: Session = Depends(get_db)):
    if not body.feedback.strip() and not body.chips:
        raise HTTPException(400, "请选择快捷修改或输入修改意见")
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
def preview(pid: str, db: Session = Depends(get_db)):
    j = ops.enqueue_render(db, ops.get_project(db, pid), "preview")
    return {"job_id": j.id}


@router.get("/projects/{pid}/checklist")
def get_checklist(pid: str, db: Session = Depends(get_db)):
    return ops.checklist(db, ops.get_project(db, pid))


@router.post("/projects/{pid}/export")
def export(pid: str, body: ExportBody, db: Session = Depends(get_db)):
    if not body.confirmations.get("appearance"):
        raise HTTPException(400, "请先人工确认商品外观与实物一致")
    j = ops.enqueue_render(db, ops.get_project(db, pid), "export", body.confirmations)
    return {"job_id": j.id}


@router.get("/exports/{jid}")
def get_export(jid: str, db: Session = Depends(get_db)):
    j = db.get(ExportJob, jid)
    if not j:
        raise HTTPException(404, "导出任务不存在")
    return {"id": j.id, "status": j.status, "duration_sec": j.duration_sec, "warnings": j.warnings, "error": j.error_message,
            "url": ops.asset_url(db, j.output_asset_id)}


@router.get("/exports/{jid}/download")
def download_export(jid: str, db: Session = Depends(get_db)):
    j = db.get(ExportJob, jid)
    if not j or j.status != "succeeded":
        raise HTTPException(404, "成片尚未就绪")
    path = abs_path(db.get(MediaAsset, j.output_asset_id))
    return FileResponse(path, media_type="video/mp4", filename=path.name)
