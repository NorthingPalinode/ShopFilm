"""In-process async task runner: keyframe/video generation, TTS + render jobs.

- Concurrency limited per kind (semaphores).
- Idempotent scheduling (a task id is never run twice concurrently in this process).
- Startup recovery: pending/running tasks are resumed (running ones with external ids are re-polled).
"""
from __future__ import annotations

import asyncio
import logging
import random
import time
from pathlib import Path
from threading import Lock

import httpx
from sqlalchemy import select

from ..config import STORAGE_DIR, settings
from ..db import session_scope
from ..models import CreativeBrief, ExportJob, GenerationTask, MediaAsset, Project, Shot, new_id, now
from . import director, journal, process_qc, product_photo, shop, shot_recipes, video_qc
from .archive import archive_media
from .media import abs_path, register_asset, rel, short_hash
from .overlay import ensure_overlay, overlay_has_content
from .providers import get_image_provider, get_tts_provider, get_video_provider
from .providers.tts import ScriptClip, TTSProvider, synth_script
from .providers.video import PollResult, VideoSubmissionRejected
from .critic import critique_keyframes
from .render import FPS, Segment, render
from .subtitles import CAPTION_VERSION
from ..framing import PORTRAIT, frame_size

log = logging.getLogger("shopfilm.worker")
MAX_POLL_ERRORS = 10
SUBMISSION_UNCERTAIN = "视频提交结果不明，可能已扣费。请先到模型平台人工确认该任务，再决定是否发起新一轮重拍。"


class VideoSubmissionUncertain(RuntimeError):
    pass


def _latest_video(db, shot_id: str, before_version: int | None = None) -> GenerationTask | None:
    query = select(GenerationTask).where(GenerationTask.shot_id == shot_id, GenerationTask.task_kind == "video")
    if before_version is not None:
        query = query.where(GenerationTask.version_no < before_version)
    return db.scalar(query.order_by(GenerationTask.version_no.desc(), GenerationTask.created_at.desc()).limit(1))


def keyframe_hash(shot: Shot, style: dict) -> str:
    return short_hash(shot.keyframe_prompt, shot.visual_description_zh, shot.camera_scale, shot.ref_asset_id, style)


def voice_tag(provider: TTSProvider, texts: list[str]) -> str:
    return f"{provider.cache_key}|{short_hash(texts, provider.cache_key)}"


def cached_voice(db, shots: list[Shot], texts: list[str], tag: str) -> list[ScriptClip] | None:
    clips = []
    for shot, text in zip(shots, texts):
        if not text:
            clips.append(ScriptClip(None))
            continue
        asset = db.get(MediaAsset, shot.tts_asset_id) if shot.tts_asset_id else None
        path = abs_path(asset)
        if not (asset and asset.duration_sec and shot.tts_text == text and asset.source_provider == tag
                and path and path.is_file()):
            return None
        clips.append(ScriptClip(path, asset.duration_sec, shot.tts_words or []))
    return clips


async def synthesize_voice(project_id: str, provider: TTSProvider, texts: list[str]) -> list[ScriptClip]:
    # Isolate concurrent synthesis attempts. Only publish clips for the accepted script.
    clips = await synth_script(provider, texts, STORAGE_DIR / "audio" / f"{project_id}_{new_id()}")
    if any(text and (not clip.path or clip.duration <= 0) for text, clip in zip(texts, clips)):
        raise RuntimeError("配音音频缺失或无法读取时长")
    return clips


def save_voice(db, shots: list[Shot], texts: list[str], clips: list[ScriptClip], provider: TTSProvider):
    tag = voice_tag(provider, texts)
    for shot, text, clip in zip(shots, texts, clips):
        if not text or not clip.path:
            shot.tts_asset_id, shot.tts_text, shot.tts_words = None, "", []
            continue
        asset = register_asset(db, shot.project_id, "tts_audio", clip.path, tag, provider.is_mock, clip.duration)
        shot.tts_asset_id, shot.tts_text, shot.tts_words = asset.id, text, clip.words


class Worker:
    def __init__(self):
        self.loop: asyncio.AbstractEventLoop | None = None
        self._running: set[str] = set()
        self._running_lock = Lock()
        self._bg: set[asyncio.Task] = set()
        self.video_sem = asyncio.Semaphore(settings.video_concurrency)
        self.image_sem = asyncio.Semaphore(settings.image_concurrency)
        self.render_sem = asyncio.Semaphore(1)

    # ------------------------------------------------------------ scheduling
    def start(self, loop: asyncio.AbstractEventLoop):
        self.loop = loop
        self.recover()

    def spawn(self, coro):
        assert self.loop is not None
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is self.loop:
            t = self.loop.create_task(coro)
            self._bg.add(t)
            t.add_done_callback(self._bg.discard)
        else:
            asyncio.run_coroutine_threadsafe(coro, self.loop)

    def submit_task(self, task_id: str):
        self._submit(task_id, self._run_task)

    def submit_job(self, job_id: str):
        self._submit(job_id, self._run_job)

    def _submit(self, job_id, run):
        with self._running_lock:
            if job_id in self._running:
                return
            self._running.add(job_id)
        coro = run(job_id)
        try:
            self.spawn(coro)
        except Exception:
            coro.close()
            with self._running_lock:
                self._running.discard(job_id)
            raise

    def resume_video(self, db, shot_id: str) -> GenerationTask | None:
        t = _latest_video(db, shot_id)
        if not t:
            return None
        if t.status in ("pending", "running"):
            return t
        if t.status != "failed":
            return None
        if (t.params or {}).get("submission_needs_confirmation"):
            raise VideoSubmissionUncertain(SUBMISSION_UNCERTAIN)
        if not t.external_task_id or (t.params or {}).get("process_qc_rejected"):
            return None
        t.status, t.error_message, t.finished_at = "pending", "", None
        db.commit()
        self.submit_task(t.id)
        return t

    def recover(self):
        with session_scope() as db:
            tasks = db.scalars(select(GenerationTask).where(GenerationTask.status.in_(["pending", "running"]))).all()
            jobs = db.scalars(select(ExportJob).where(ExportJob.status.in_(["pending", "rendering"]))).all()
            projects = db.scalars(select(Project)).all()
            for p in projects:
                if p.autopilot and p.autopilot.get("running"):
                    p.autopilot = {**p.autopilot, "running": False, "error": "服务重启，一键导演已中断，可重新开始"}
            task_ids = []
            for t in tasks:
                if t.task_kind == "video" and t.status == "running" and not t.external_task_id:
                    t.params = {**(t.params or {}), "submission_needs_confirmation": True}
                    t.status, t.error_message, t.finished_at = "failed", SUBMISSION_UNCERTAIN, now()
                    log.warning("video task %s needs submission confirmation after restart", t.id)
                else:
                    task_ids.append(t.id)
            for t in db.scalars(select(GenerationTask).where(
                GenerationTask.task_kind == "video", GenerationTask.params["qc_status"].as_string() == "running",
            )):
                t.params = {**t.params, "qc_status": "skipped"}
            job_ids = [j.id for j in jobs]
        for tid in task_ids:
            log.info("recover task %s", tid)
            self.submit_task(tid)
        for jid in job_ids:
            self.submit_job(jid)

    # ------------------------------------------------------------ tasks
    async def _run_task(self, task_id: str):
        try:
            with session_scope() as db:
                t = db.get(GenerationTask, task_id)
                if not t or t.status not in ("pending", "running"):
                    return
                kind = t.task_kind
            if kind == "keyframe":
                async with self.image_sem:
                    await self._keyframe(task_id)
            else:
                async with self.video_sem:
                    await self._video(task_id)
        except Exception as e:  # noqa: BLE001
            log.exception("task %s failed", task_id)
            with session_scope() as db:
                t = db.get(GenerationTask, task_id)
                if t:
                    message = str(e)[:1000]
                    if isinstance(e, process_qc.ProcessMismatch):
                        t.params = {**(t.params or {}), "process_qc_rejected": True}
                    if t.task_kind == "video" and not t.external_task_id and not isinstance(e, process_qc.ProcessCheckError) and (
                        isinstance(e, VideoSubmissionUncertain) or (
                            t.status == "running"
                            and not isinstance(e, (VideoSubmissionRejected, httpx.ConnectError, httpx.ConnectTimeout))
                        )
                    ):
                        t.params = {**(t.params or {}), "submission_needs_confirmation": True}
                        message = SUBMISSION_UNCERTAIN
                    t.status, t.error_message, t.finished_at = "failed", message, now()
        finally:
            with self._running_lock:
                self._running.discard(task_id)

    async def _keyframe(self, task_id: str):
        from . import critic as frame_qa

        provider = get_image_provider()
        with session_scope() as db:
            t = db.get(GenerationTask, task_id)
            shot = db.get(Shot, t.shot_id)
            concept_id = shot.concept_id
            shot_id = shot.id
            order_index = shot.order_index
            ref_ids = set(t.input_ref_asset_ids or [])
            concept = db.get(CreativeBrief, shot.concept_id)
            style = concept.style_bible or {}
            refs = [abs_path(db.get(MediaAsset, a)) for a in (t.input_ref_asset_ids or [])]
            refs = [p for p in refs if p and p.exists()]
            ctx = {
                "palette": style.get("palette"), "shot_type": shot.shot_type, "index": shot.order_index,
                "title": shot.title, "description": shot.visual_description_zh,
                "aspect_ratio": (t.params or {}).get("ratio", PORTRAIT),
            }
            prompt = t.prompt_used
            t.status, t.started_at, t.provider, t.model_name = "running", t.started_at or now(), provider.name, provider.model
            n = max(1, int((t.params or {}).get("candidates", settings.keyframe_candidates)))
            outs = [STORAGE_DIR / "keyframes" / f"{shot.id}_v{t.version_no}_c{k}.png" for k in range(n)]
            retry_path = STORAGE_DIR / "keyframes" / f"{shot.id}_v{t.version_no}_angle.png"
            process_path = retry_path.with_name(f"{shot.id}_v{t.version_no}_process.png")
            retry_angle = (t.params or {}).get("variety_retry_angle", "")
            source_hash = keyframe_hash(shot, style)
            shot_snapshot = Shot(title=shot.title, recipe=shot.recipe, visual_description_zh=shot.visual_description_zh)
            proj = db.get(Project, t.project_id)
            anchors = (proj.brief.visual_features or "") if proj and proj.brief else ""
            product_name = proj.brief.name if proj.brief else ""
            template_id = (t.params or {}).get("template_id", proj.template_id)
            pack = shot_recipes.pack_for(proj.brief)
            recipe = shot_recipes.get(shot.recipe)
            liquid_rule = recipe.liquid_path if recipe and not provider.is_mock else None
        # A recovered task can reuse fully written candidates from before the restart.
        pending = [(k, o) for k, o in enumerate(outs) if not frame_qa.readable_keyframe(o)]
        generation_refs = refs
        if refs and pending:
            prepared, studio = await product_photo.prepare(
                provider, refs[0], ratio=ctx["aspect_ratio"], template_id=template_id, pack=pack,
                lighting=style.get("lighting", ""), anchors=anchors, name=product_name,
            )
            with session_scope() as db:
                t = db.get(GenerationTask, task_id)
                asset = db.scalar(select(MediaAsset).where(
                    MediaAsset.project_id == t.project_id, MediaAsset.local_path == rel(prepared),
                ).limit(1))
                if asset is None:
                    asset = register_asset(db, t.project_id, "styled_product_image", prepared, provider.name if studio else "local_grade")
                    journal.log(db, t.project_id, 3, "product_photo",
                                "已按模板风格布光并美化商品，后续商品镜头沿用这张参考图。" if studio else
                                "已调整商品照片的明暗与清晰度，后续商品镜头沿用这张参考图。",
                                f"/media/{asset.local_path}")
                t.params = {**(t.params or {}), "styled_product_asset_id": asset.id}
            generation_refs = [prepared, *refs]
            prompt += "\n参考图顺序：图1是用于本镜的美化商品图，图2是商家实拍原图，两张是同一商品。沿用图1的光感与质感；杯型、颜色、层次、包装或装饰若有出入，以图2为准。"
        results = await asyncio.gather(
            *[provider.generate(prompt, generation_refs, o, {**ctx, "variant": k}) for k, o in pending],
            return_exceptions=True,
        )
        errors = {o: r for (_, o), r in zip(pending, results) if isinstance(r, Exception)}
        ok = [o for o in outs if o not in errors and frame_qa.readable_keyframe(o)]
        if not ok:
            raise next(iter(errors.values()), RuntimeError("生图模型未返回可用图片"))
        if liquid_rule:
            ok = await process_qc.filter_keyframes(ok, liquid_rule)
            if not ok:
                if not frame_qa.readable_keyframe(process_path):
                    correction = "修正首帧：来源、液流与接收位置必须完整入画并清晰可辨。" + liquid_rule.instruction
                    await provider.generate(f"{prompt}\n{correction}", generation_refs, process_path, {**ctx, "variant": n})
                if frame_qa.readable_keyframe(process_path):
                    ok = await process_qc.filter_keyframes([process_path], liquid_rule)
            if not ok:
                raise process_qc.ProcessMismatch("首帧工艺质检未通过，出液口、液流或接收位置与配方不一致。请重绘首帧。")
        critic = None
        if not provider.is_mock or len(ok) > 1 or refs:
            critic = await critique_keyframes(refs[0] if refs else None, ok, shot_snapshot, anchors)
        best = critic["best"] if critic else 0
        async with frame_qa.selection_lock(concept_id):
            with session_scope() as db:
                other_shots = db.scalars(select(Shot).where(Shot.concept_id == concept_id, Shot.id != shot_id)).all()
                selected = {}
                for other in other_shots:
                    if other.keyframe_asset_id:
                        path = abs_path(db.get(MediaAsset, other.keyframe_asset_id))
                        if path is not None:
                            selected[path] = other.ref_asset_id
                same_reference = {path for path, ref_id in selected.items() if ref_id in ref_ids}
                neighbors = [r for s in other_shots if abs(s.order_index - order_index) == 1
                             and (r := shot_recipes.get(s.recipe)) is not None]

            duplicates = set()
            retry_selected = False
            if not provider.is_mock:
                duplicates = frame_qa.duplicate_keyframes(ok, list(selected), same_reference)
                chosen = frame_qa.distinct_choice(len(ok), critic, duplicates)
                if chosen is None and not retry_angle:
                    retry_angle = shot_recipes.alternate_angle(shot_recipes.get(shot_snapshot.recipe), neighbors)
                    with session_scope() as db:
                        t = db.get(GenerationTask, task_id)
                        t.params = {**(t.params or {}), "variety_retry_angle": retry_angle}
                    alternate = (
                        f"本次重绘的机位必须是「{retry_angle}」。以此覆盖原机位及前后景布局，保持同一景别、"
                        "主体、商品外观、动作瞬间和留白需求。\n" + prompt
                    )
                    try:
                        await provider.generate(alternate, generation_refs, retry_path, {**ctx, "variant": n})
                    except Exception:
                        log.warning("keyframe angle retry failed for task %s", task_id)
                retry_usable = bool(retry_angle and frame_qa.readable_keyframe(retry_path))
                if retry_usable and liquid_rule:
                    try:
                        retry_usable = bool(await process_qc.filter_keyframes([retry_path], liquid_rule))
                    except process_qc.ProcessCheckError:
                        retry_usable = False
                if retry_usable:
                    retry_index = len(ok)
                    ok.append(retry_path)
                    if frame_qa.duplicate_keyframes([retry_path], list(selected), same_reference):
                        duplicates.add(retry_index)
                    if chosen is None:
                        retry = await critique_keyframes(refs[0] if refs else None, [retry_path], shot_snapshot,
                                                         anchors, angle=retry_angle)
                        if retry_index not in duplicates and (retry is None or retry["passed"]):
                            chosen = retry_index
                            retry_selected = True
                        if retry:
                            scores = [{**score, "index": retry_index} for score in retry["scores"]]
                            critic = {**(critic or retry), "best": critic["best"] if critic else retry_index,
                                      "scores": [*(critic["scores"] if critic else []), *scores]}
                if chosen is None:
                    chosen = min(range(len(ok)), key=lambda i: (i in duplicates, i != best))
                best = chosen
                critic = frame_qa.selection_report(critic, best, duplicates, retry_selected=retry_selected)

            with session_scope() as db:
                t = db.get(GenerationTask, task_id)
                shot = db.get(Shot, t.shot_id)
                assets = [register_asset(db, t.project_id, "keyframe", o, provider.name, provider.is_mock) for o in ok]
                t.params = {**(t.params or {}), "candidates": [a.id for a in assets], "critic": critic,
                            "similar_candidates": sorted(duplicates)}
                if liquid_rule:
                    t.params = {**t.params, "liquid_path_checked": liquid_rule.instruction}
                if retry_angle and ok[best] == retry_path:
                    t.params = {**t.params, "selected_camera_angle": retry_angle}
                t.status, t.result_asset_id, t.finished_at = "succeeded", assets[best].id, now()
                shot.keyframe_asset_id = assets[best].id
                shot.keyframe_source_hash = source_hash
                shot.keyframe_approved = False
                if critic:
                    sc = next((x for x in critic["scores"] if x["index"] == best), None)
                    journal.log(db, t.project_id, 3, "critic",
                                f"镜头 {shot.order_index + 1} 首帧 {len(assets)} 选 1：AI 质检 {sc['total'] if sc else '—'} 分"
                                f"{'' if critic['passed'] else '（建议修改）'}——{critic['summary'][:70]}",
                                f"/media/{assets[best].local_path}")

    async def _video(self, task_id: str):
        with session_scope() as db:
            t = db.get(GenerationTask, task_id)
            if t.status == "pending" and not t.external_task_id and not t.user_feedback_zh:
                # Autopilot uses the same enqueue path for a fresh shot and a previously failed one.
                prior = _latest_video(db, t.shot_id, before_version=t.version_no)
                if prior and prior.status == "failed" and not (prior.params or {}).get("process_qc_rejected"):
                    if (prior.params or {}).get("submission_needs_confirmation"):
                        raise VideoSubmissionUncertain(SUBMISSION_UNCERTAIN)
                    if prior.external_task_id:
                        t.external_task_id, t.params, t.seed = prior.external_task_id, prior.params, prior.seed
                        t.provider, t.model_name, t.prompt_used = prior.provider, prior.model_name, prior.prompt_used
                        t.input_keyframe_asset_id = prior.input_keyframe_asset_id
                        t.input_ref_asset_ids = prior.input_ref_asset_ids
                        t.user_feedback_zh, t.change_summary_zh = prior.user_feedback_zh, prior.change_summary_zh
                        db.commit()
            params = t.params or {}
            provider = get_video_provider(params.get("profile_id"), params.get("resolution"))
            shot = db.get(Shot, t.shot_id)
            recipe = shot_recipes.get(shot.recipe)
            liquid_rule = recipe.liquid_path if recipe and not provider.is_mock else None
            retained_seconds = float(params.get("duration") or shot.timeline_duration)
            ext_id = t.external_task_id
            if ext_id and ((t.provider and t.provider != provider.name) or (t.model_name and t.model_name != provider.model)):
                raise RuntimeError("原视频模型配置已变更，请恢复原配置后重试查询。")
            first = last = None
            checked_keyframe = False
            if not ext_id:
                first_id, last_id = t.input_keyframe_asset_id, params.get("last_frame_asset_id")
                first = abs_path(db.get(MediaAsset, first_id)) if first_id else None
                if not first or not first.exists():
                    raise RuntimeError("首帧图不存在，请先生成首帧")
                last = abs_path(db.get(MediaAsset, last_id)) if last_id else None
                if liquid_rule:
                    verified = db.scalar(select(GenerationTask).where(
                        GenerationTask.shot_id == shot.id, GenerationTask.task_kind == "keyframe",
                        GenerationTask.status == "succeeded", GenerationTask.result_asset_id == first_id,
                    ))
                    checked_keyframe = bool(verified and (verified.params or {}).get("liquid_path_checked") == liquid_rule.instruction)
            gen_dur = params.get("gen_duration", 5)
            if t.status != "running":
                t.status, t.started_at = "running", now()
            t.provider, t.model_name = provider.name, provider.model
            prompt, seed = t.prompt_used, t.seed
        if not ext_id:
            if liquid_rule and not checked_keyframe and not await process_qc.filter_keyframes([first], liquid_rule):
                raise process_qc.ProcessMismatch("当前首帧的出液口、液流或接收位置不符合工艺配方，请先重绘首帧。")
            ext_id = await provider.submit(prompt, first, last, gen_dur, seed, generate_audio=bool(params.get("audio_requested")))
            if not ext_id:
                raise VideoSubmissionUncertain(SUBMISSION_UNCERTAIN)
            with session_scope() as db:
                db.get(GenerationTask, task_id).external_task_id = ext_id
        interval = 1.0 if provider.is_mock else settings.video_poll_interval_sec
        deadline = time.monotonic() + settings.video_timeout_sec
        poll_errors = 0
        while True:
            try:
                res = await provider.poll(ext_id)
            except (httpx.TransportError, TimeoutError) as exc:
                res = PollResult("running", error=f"轮询网络异常：{type(exc).__name__}")
            if res.status == "succeeded":
                if not res.result_url or not res.result_url.strip():
                    raise RuntimeError("视频任务已生成，但模型平台未返回可下载的视频地址。")
                break
            if res.status == "failed":
                raise RuntimeError(res.error or "视频生成失败")
            poll_errors = poll_errors + 1 if res.error else 0
            if poll_errors >= MAX_POLL_ERRORS:
                raise RuntimeError(f"连续 {poll_errors} 次无法查询视频状态：{res.error}。可重试查询原任务。")
            if time.monotonic() >= deadline:
                raise RuntimeError("等待视频生成超时，可重试查询原任务。")
            await asyncio.sleep(interval)
        with session_scope() as db:
            t = db.get(GenerationTask, task_id)
            out = STORAGE_DIR / "videos" / f"{t.shot_id}_v{t.version_no}.mp4"
        await provider.fetch(res.result_url, out)  # persist immediately; remote URLs expire
        if liquid_rule:
            await process_qc.verify_video(out, liquid_rule, retained_seconds)
        with session_scope() as db:
            t = db.get(GenerationTask, task_id)
            asset = register_asset(db, t.project_id, "video_clip", out, provider.name, provider.is_mock)
            t.status, t.result_asset_id, t.finished_at = "succeeded", asset.id, now()
            shot = db.get(Shot, t.shot_id)
            shot.active_video_task_id = t.id
            journal.log(db, t.project_id, 4, "video",
                        f"镜头 {shot.order_index + 1} 视频生成完成（v{t.version_no}，用时 {int((now() - (t.started_at or now()).replace(tzinfo=now().tzinfo)).total_seconds())} 秒）"
                        + (f"，按意见「{t.user_feedback_zh}」重拍" if t.user_feedback_zh else ""))
            proj = db.get(Project, t.project_id)
            if proj.stage in ("storyboard", "generating"):
                proj.stage = "editing"
            qc_ctx = None
            if not provider.is_mock:
                t.params = {**(t.params or {}), "qc_status": "running"}
                # Compare against the clip's own first frame: it was already checked against the merchant photo,
                # so QC only has to judge drift, not 480P softness vs. a sharp photo.
                ref = db.get(MediaAsset, t.input_keyframe_asset_id) if t.input_keyframe_asset_id else None
                qc_ctx = (
                    abs_path(ref) if ref else None,
                    Shot(title=shot.title, recipe=shot.recipe, camera_movement=shot.camera_movement,
                         primary_action=shot.primary_action, visual_description_zh=shot.visual_description_zh,
                         ref_mode=shot.ref_mode),
                    (proj.brief.visual_features or "") if proj.brief else "",
                    shot.order_index,
                )
        if qc_ctx:
            # run outside the video slot so the next clip is submitted right away
            job = asyncio.create_task(self._video_qc(task_id, out, *qc_ctx))
            self._bg.add(job)
            job.add_done_callback(self._bg.discard)

    async def _video_qc(self, task_id: str, video: Path, ref: Path | None, shot_snapshot: Shot, anchors: str, index: int):
        """Advisory AI check of the finished clip; failures here never fail the generation task."""
        qc = None
        try:
            qc = await video_qc.check_video(video, ref, shot_snapshot, anchors)
        except Exception:  # noqa: BLE001
            log.warning("video QC crashed", exc_info=True)
        with session_scope() as db:
            t = db.get(GenerationTask, task_id)
            t.params = {**(t.params or {}), "qc": qc, "qc_status": "done" if qc else "skipped"}
            if qc:
                journal.log(db, t.project_id, 4, "video_qc",
                            f"镜头 {index + 1} 视频质检 {qc['total']} 分"
                            + ("，可以直接用" if qc["passed"] else f"（建议重拍：{'；'.join(qc['issues'][:2]) or qc['summary'][:40]}）"))

    # ------------------------------------------------------------ render jobs
    async def _ensure_tts(self, project_id: str, shot_ids: list[str]):
        """Whole-script narration: one synthesis for all shots, cut per shot by word timestamps."""
        with session_scope() as db:
            project = db.get(Project, project_id)
            if project.sound_only:
                return
            provider = get_tts_provider(project.voice_key, project.voice_style, project.speech_rate)
            shots = [db.get(Shot, sid) for sid in shot_ids]
            texts = [(s.narration_text or "").strip() for s in shots]
            if cached_voice(db, shots, texts, voice_tag(provider, texts)) is not None:
                return
        clips = await synthesize_voice(project_id, provider, texts)
        with session_scope() as db:
            shots = [db.get(Shot, sid) for sid in shot_ids]
            project = db.get(Project, project_id)
            if project.sound_only:
                raise RuntimeError("项目已切换到纯音效版，请重新合成")
            current = get_tts_provider(project.voice_key, project.voice_style, project.speech_rate)
            if (current.cache_key != provider.cache_key or any(
                not shot or (shot.narration_text or "").strip() != text for shot, text in zip(shots, texts)
            )):
                raise RuntimeError("口播或配音设置已更新，请重新合成预览")
            save_voice(db, shots, texts, clips, provider)

    async def _run_job(self, job_id: str):
        try:
            from .ops import render_signature

            async with self.render_sem:
                with session_scope() as db:
                    job = db.get(ExportJob, job_id)
                    job.status = "rendering"
                    project = db.get(Project, job.project_id)
                    if render_signature(db, project) != job.signature:
                        raise RuntimeError("项目已更新，请重新合成")
                    shot_ids = [s.id for s in db.scalars(
                        select(Shot).where(Shot.concept_id == project.selected_concept_id).order_by(Shot.order_index)
                    )]
                await self._ensure_tts(job.project_id, shot_ids)
                with session_scope() as db:
                    job = db.get(ExportJob, job_id)
                    project = db.get(Project, job.project_id)
                    if render_signature(db, project) != job.signature:
                        raise RuntimeError("项目已更新，请重新合成")
                    segments = build_segments(db, project, job.kind)
                    saved = job.config_snapshot or {}
                    kind, bgm = job.kind, saved.get("bgm_id", project.bgm_id)
                    ratio = saved.get("aspect_ratio", project.aspect_ratio)
                    any_mock = any(s.is_mock for s in segments)
                    shop_card = saved.get("shop_card")
                    caption_version = None if project.sound_only else CAPTION_VERSION
                    caption_photo = None
                    if not project.sound_only and shot_recipes.pack_for(project.brief) == "drink":
                        caption_photo = _caption_reference(db, [db.get(Shot, sid) for sid in shot_ids])
                    stamp = time.strftime("%Y%m%d_%H%M%S")
                    if kind == "preview":
                        caption_suffix = f"_c{caption_version}" if caption_version else ""
                        out = STORAGE_DIR / "previews" / f"{project.id}_{job.signature or stamp}{caption_suffix}.mp4"
                    else:
                        out = STORAGE_DIR / "exports" / f"ShopFilm_{project.id[:6]}_{stamp}{'_MOCK' if any_mock else ''}.mp4"
                if shop_card:
                    card = await asyncio.to_thread(shop.draw_card, shop_card, any_mock, aspect_ratio=ratio)
                    segments.append(Segment("shop-card", shop.CARD_SECONDS, card, card.stem, True,
                                            overlay=None, tts=None, is_mock=any_mock, transition="none", fixed_still=True))
                result = await asyncio.to_thread(render, segments, bgm, kind, out, saved.get("subtitle_style") or "classic",
                                                 aspect_ratio=ratio, caption_photo=caption_photo)
                if kind == "export":
                    archive_media(
                        "exports",
                        result.path,
                        meta={
                            "project_id": job.project_id,
                            "export_job_id": job_id,
                            "duration_sec": result.duration,
                            "aspect_ratio": ratio,
                            "warnings": result.warnings,
                            "is_mock": result.is_mock,
                        },
                        tag=result.path.stem,
                    )
                with session_scope() as db:
                    job = db.get(ExportJob, job_id)
                    job.config_snapshot = {**(job.config_snapshot or {}), "caption_version": caption_version}
                    asset = register_asset(db, job.project_id, f"{kind}_mp4" if kind == "preview" else "export_mp4",
                                           result.path, "ffmpeg", result.is_mock, result.duration)
                    job.status, job.output_asset_id, job.duration_sec = "succeeded", asset.id, result.duration
                    job.warnings, job.finished_at = result.warnings, now()
                    if kind == "export":
                        project = db.get(Project, job.project_id)
                        audio_note = "卖点贴片、音效和背景音乐" if project.sound_only else "动态字幕和配音，背景音乐自动让位"
                        w, h = frame_size(ratio)
                        journal.log(db, job.project_id, 5, "export",
                                    f"导出 {result.duration:.1f} 秒 {w}×{h} 成片，包含{audio_note}，目标响度 -14 LUFS。")
                        project.stage = "exported"
        except Exception as e:  # noqa: BLE001
            log.exception("job %s failed", job_id)
            with session_scope() as db:
                job = db.get(ExportJob, job_id)
                if job:
                    job.status, job.error_message, job.finished_at = "failed", str(e)[:1500], now()
        finally:
            with self._running_lock:
                self._running.discard(job_id)


def active_video_asset(db, shot: Shot) -> MediaAsset | None:
    if not shot.active_video_task_id:
        return None
    t = db.get(GenerationTask, shot.active_video_task_id)
    if not t or t.status != "succeeded" or not t.result_asset_id:
        return None
    return db.get(MediaAsset, t.result_asset_id)


def video_too_short(db, shot: Shot) -> bool:
    video = active_video_asset(db, shot)
    return bool(shot.voice_duration_sec is not None and video and video.duration_sec
                and video.duration_sec + 1 / FPS < shot.timeline_duration)


DEFAULT_TRANSITION = {"process": "fade", "hero": "zoomin", "outro": "fade"}


def shot_keywords(shot: Shot, brief) -> list[str]:
    kws = [k for k in (shot.keywords or []) if isinstance(k, str)]
    num = director.price_number(brief.price_text) if brief else None
    if num:
        kws += [f"¥{num}", f"{num}元", f"{num}块", f"{num} 元"]
    if brief and brief.promo_text:
        kws.append(brief.promo_text)
    if brief and shot_recipes.pack_for(brief) == "drink":
        kws.extend(word for word in (brief.ingredients or [])[:3] if isinstance(word, str) and 2 <= len(word) <= 6)
    return [k for k in dict.fromkeys(kws) if k]


def _caption_reference(db, shots: list[Shot | None]) -> Path | None:
    for shot in sorted(filter(None, shots), key=lambda item: item.shot_type != "hero"):
        task = db.get(GenerationTask, shot.active_video_task_id) if shot.active_video_task_id else None
        frame_id = (task.input_keyframe_asset_id if task else None) or shot.keyframe_asset_id
        if frame_id:
            path = abs_path(db.get(MediaAsset, frame_id))
            if path and path.is_file():
                return path
    return None


def build_segments(db, project: Project, kind: str) -> list[Segment]:
    shots = db.scalars(select(Shot).where(Shot.concept_id == project.selected_concept_id).order_by(Shot.order_index)).all()
    brief = project.brief
    drink = shot_recipes.pack_for(brief) == "drink"
    segs = []
    for i, s in enumerate(shots):
        video = active_video_asset(db, s)
        kf = db.get(MediaAsset, s.keyframe_asset_id) if s.keyframe_asset_id else None
        if video_too_short(db, s):
            if kind == "export":
                raise ValueError(f"镜头 {i + 1} 的视频短于配音，请重新生成")
            video = None  # preview the new timing with the keyframe until the shot is regenerated
        if kind == "export" and not video:
            raise ValueError(f"镜头 {i + 1} 还没有可用视频")
        src_asset = video or kf
        tts = db.get(MediaAsset, s.tts_asset_id) if not project.sound_only and s.tts_asset_id and s.narration_text.strip() == s.tts_text else None
        is_last = i == len(shots) - 1
        if project.sound_only:
            badge = director.sound_only_badge(brief, i, s.overlay_badge_text) if not is_last else None
        else:
            # In voiced mode, keep shots clean without floating corner pills (subtitles + outro card carry the copy)
            badge = "" if not is_last else None
        recipe_sfx = shot_recipes.RECIPE_SFX.get(s.recipe) if drink else None
        native = False
        if recipe_sfx and project.use_native_audio and video and not video.is_mock:
            task = db.get(GenerationTask, s.active_video_task_id)
            native = bool((task.params or {}).get("audio_requested"))
        slow_factor = 1.22 if (s.recipe == "pour_layer" and video and (video.duration_sec or 0) >= 4.0) else 1.0
        has_overlay = bool(badge) or is_last or s.shot_type == "outro"
        segs.append(Segment(
            shot_id=s.id,
            duration=s.timeline_duration,
            source=abs_path(src_asset),
            source_key=src_asset.id if src_asset else f"blank-{s.id}",
            is_still=video is None,
            overlay=ensure_overlay(s, brief, is_last, with_subtitle=False, badge=badge, aspect_ratio=project.aspect_ratio) if has_overlay else None,
            tts=abs_path(tts),
            tts_duration=(tts.duration_sec or 0.0) if tts else 0.0,
            is_mock=bool(src_asset.is_mock or (tts and tts.is_mock)) if src_asset else True,
            subtitle="" if project.sound_only else ((s.narration_text if tts else s.subtitle_text) or ""),
            words=(s.tts_words or []) if tts else [],
            keywords=shot_keywords(s, brief),
            transition=s.transition_in or DEFAULT_TRANSITION.get(s.shot_type, "fade"),
            is_outro=is_last or s.shot_type == "outro",
            voice_aligned=s.voice_duration_sec is not None,
            recipe_sfx=recipe_sfx,
            use_native_audio=native,
            slow_factor=slow_factor,
        ))
    return segs


def new_seed() -> int:
    return random.randint(1, 2**31 - 1)


worker = Worker()
