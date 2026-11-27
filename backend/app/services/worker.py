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

from sqlalchemy import select

from ..config import STORAGE_DIR, settings
from ..db import session_scope
from ..models import CreativeBrief, ExportJob, GenerationTask, MediaAsset, Project, Shot, now
from . import director
from .archive import archive_media
from .media import abs_path, register_asset, short_hash
from .overlay import ensure_overlay
from .providers import get_image_provider, get_tts_provider, get_video_provider
from .render import Segment, render

log = logging.getLogger("shopfilm.worker")


def keyframe_hash(shot: Shot, style: dict) -> str:
    return short_hash(shot.keyframe_prompt, shot.visual_description_zh, shot.camera_scale, shot.ref_asset_id, style)


class Worker:
    def __init__(self):
        self.loop: asyncio.AbstractEventLoop | None = None
        self._running: set[str] = set()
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
        if task_id not in self._running:
            self.spawn(self._run_task(task_id))

    def submit_job(self, job_id: str):
        if job_id not in self._running:
            self.spawn(self._run_job(job_id))

    def recover(self):
        with session_scope() as db:
            tasks = db.scalars(select(GenerationTask).where(GenerationTask.status.in_(["pending", "running"]))).all()
            jobs = db.scalars(select(ExportJob).where(ExportJob.status.in_(["pending", "rendering"]))).all()
            projects = db.scalars(select(Project)).all()
            for p in projects:
                if p.autopilot and p.autopilot.get("running"):
                    p.autopilot = {**p.autopilot, "running": False, "error": "服务重启，一键导演已中断，可重新开始"}
            task_ids, job_ids = [t.id for t in tasks], [j.id for j in jobs]
        for tid in task_ids:
            log.info("recover task %s", tid)
            self.submit_task(tid)
        for jid in job_ids:
            self.submit_job(jid)

    # ------------------------------------------------------------ tasks
    async def _run_task(self, task_id: str):
        self._running.add(task_id)
        try:
            with session_scope() as db:
                kind = db.get(GenerationTask, task_id).task_kind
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
                    t.status, t.error_message, t.finished_at = "failed", str(e)[:1000], now()
        finally:
            self._running.discard(task_id)

    async def _keyframe(self, task_id: str):
        provider = get_image_provider()
        with session_scope() as db:
            t = db.get(GenerationTask, task_id)
            shot = db.get(Shot, t.shot_id)
            concept = db.get(CreativeBrief, shot.concept_id)
            style = concept.style_bible or {}
            refs = [abs_path(db.get(MediaAsset, a)) for a in (t.input_ref_asset_ids or [])]
            refs = [p for p in refs if p and p.exists()]
            ctx = {
                "palette": style.get("palette"), "shot_type": shot.shot_type, "index": shot.order_index,
                "title": shot.title, "description": shot.visual_description_zh,
            }
            prompt = t.prompt_used
            t.status, t.started_at, t.provider, t.model_name = "running", now(), provider.name, provider.model
            out = STORAGE_DIR / "keyframes" / f"{shot.id}_v{t.version_no}.png"
            source_hash = keyframe_hash(shot, style)
        await provider.generate(prompt, refs, out, ctx)
        with session_scope() as db:
            t = db.get(GenerationTask, task_id)
            shot = db.get(Shot, t.shot_id)
            asset = register_asset(db, t.project_id, "keyframe", out, provider.name, provider.is_mock)
            t.status, t.result_asset_id, t.finished_at = "succeeded", asset.id, now()
            shot.keyframe_asset_id = asset.id
            shot.keyframe_source_hash = source_hash
            shot.keyframe_approved = False

    async def _video(self, task_id: str):
        provider = get_video_provider()
        with session_scope() as db:
            t = db.get(GenerationTask, task_id)
            first = abs_path(db.get(MediaAsset, t.input_keyframe_asset_id))
            last_id = (t.params or {}).get("last_frame_asset_id")
            last = abs_path(db.get(MediaAsset, last_id)) if last_id else None
            ext_id = t.external_task_id
            gen_dur = (t.params or {}).get("gen_duration", 5)
            if t.status != "running":
                t.status, t.started_at = "running", now()
            t.provider, t.model_name = provider.name, provider.model
            prompt, seed = t.prompt_used, t.seed
        if not first or not first.exists():
            raise RuntimeError("首帧图不存在，请先生成首帧")
        if not ext_id:
            ext_id = await provider.submit(prompt, first, last, gen_dur, seed)
            with session_scope() as db:
                db.get(GenerationTask, task_id).external_task_id = ext_id
        interval = 1.0 if provider.is_mock else settings.video_poll_interval_sec
        deadline = time.time() + settings.video_timeout_sec
        while True:
            res = await provider.poll(ext_id)
            if res.status == "succeeded":
                break
            if res.status == "failed":
                raise RuntimeError(res.error or "视频生成失败")
            if time.time() > deadline:
                raise RuntimeError("视频生成超时")
            await asyncio.sleep(interval)
        with session_scope() as db:
            t = db.get(GenerationTask, task_id)
            out = STORAGE_DIR / "videos" / f"{t.shot_id}_v{t.version_no}.mp4"
        await provider.fetch(res.result_url, out)  # persist immediately; remote URLs expire
        with session_scope() as db:
            t = db.get(GenerationTask, task_id)
            asset = register_asset(db, t.project_id, "video_clip", out, provider.name, provider.is_mock)
            t.status, t.result_asset_id, t.finished_at = "succeeded", asset.id, now()
            shot = db.get(Shot, t.shot_id)
            shot.active_video_task_id = t.id
            proj = db.get(Project, t.project_id)
            if proj.stage in ("storyboard", "generating"):
                proj.stage = "editing"

    # ------------------------------------------------------------ render jobs
    async def _ensure_tts(self, project_id: str, shot_ids: list[str]):
        provider = get_tts_provider()
        for sid in shot_ids:
            with session_scope() as db:
                shot = db.get(Shot, sid)
                text = (shot.narration_text or "").strip()
                if not text:
                    shot.tts_asset_id, shot.tts_text = None, ""
                    continue
                existing_asset = db.get(MediaAsset, shot.tts_asset_id) if shot.tts_asset_id else None
                if (
                    existing_asset
                    and shot.tts_text == text
                    and existing_asset.source_provider == provider.cache_key
                    and abs_path(existing_asset).exists()
                ):
                    continue
            base = STORAGE_DIR / "audio" / f"{sid}_{short_hash(text, provider.cache_key)}"
            out = await provider.synth(text, base)
            with session_scope() as db:
                shot = db.get(Shot, sid)
                asset = register_asset(db, project_id, "tts_audio", out, provider.cache_key, provider.is_mock)
                shot.tts_asset_id, shot.tts_text = asset.id, text

    async def _run_job(self, job_id: str):
        self._running.add(job_id)
        try:
            async with self.render_sem:
                with session_scope() as db:
                    job = db.get(ExportJob, job_id)
                    job.status = "rendering"
                    project = db.get(Project, job.project_id)
                    shot_ids = [s.id for s in db.scalars(
                        select(Shot).where(Shot.concept_id == project.selected_concept_id).order_by(Shot.order_index)
                    )]
                await self._ensure_tts(job.project_id, shot_ids)
                with session_scope() as db:
                    job = db.get(ExportJob, job_id)
                    project = db.get(Project, job.project_id)
                    segments = build_segments(db, project, job.kind)
                    kind, bgm = job.kind, project.bgm_id
                    any_mock = any(s.is_mock for s in segments)
                    stamp = time.strftime("%Y%m%d_%H%M%S")
                    if kind == "preview":
                        out = STORAGE_DIR / "previews" / f"{project.id}_{job.signature or stamp}.mp4"
                    else:
                        out = STORAGE_DIR / "exports" / f"ShopFilm_{project.id[:6]}_{stamp}{'_MOCK' if any_mock else ''}.mp4"
                result = await asyncio.to_thread(render, segments, bgm, kind, out)
                if kind == "export":
                    archive_media(
                        "exports",
                        result.path,
                        meta={
                            "project_id": job.project_id,
                            "export_job_id": job_id,
                            "duration_sec": result.duration,
                            "warnings": result.warnings,
                            "is_mock": result.is_mock,
                        },
                        tag=result.path.stem,
                    )
                with session_scope() as db:
                    job = db.get(ExportJob, job_id)
                    asset = register_asset(db, job.project_id, f"{kind}_mp4" if kind == "preview" else "export_mp4",
                                           result.path, "ffmpeg", result.is_mock, result.duration)
                    job.status, job.output_asset_id, job.duration_sec = "succeeded", asset.id, result.duration
                    job.warnings, job.finished_at = result.warnings, now()
                    if kind == "export":
                        db.get(Project, job.project_id).stage = "exported"
        except Exception as e:  # noqa: BLE001
            log.exception("job %s failed", job_id)
            with session_scope() as db:
                job = db.get(ExportJob, job_id)
                if job:
                    job.status, job.error_message, job.finished_at = "failed", str(e)[:1500], now()
        finally:
            self._running.discard(job_id)


def active_video_asset(db, shot: Shot) -> MediaAsset | None:
    if not shot.active_video_task_id:
        return None
    t = db.get(GenerationTask, shot.active_video_task_id)
    if not t or t.status != "succeeded" or not t.result_asset_id:
        return None
    return db.get(MediaAsset, t.result_asset_id)


def build_segments(db, project: Project, kind: str) -> list[Segment]:
    shots = db.scalars(select(Shot).where(Shot.concept_id == project.selected_concept_id).order_by(Shot.order_index)).all()
    brief = project.brief
    segs = []
    for i, s in enumerate(shots):
        video = active_video_asset(db, s)
        kf = db.get(MediaAsset, s.keyframe_asset_id) if s.keyframe_asset_id else None
        if kind == "export" and not video:
            raise ValueError(f"镜头 {i + 1} 还没有可用视频")
        src_asset = video or kf
        tts = db.get(MediaAsset, s.tts_asset_id) if s.tts_asset_id else None
        segs.append(Segment(
            shot_id=s.id,
            duration=float(s.duration_sec),
            source=abs_path(src_asset),
            source_key=src_asset.id if src_asset else f"blank-{s.id}",
            is_still=video is None,
            overlay=ensure_overlay(s, brief, i == len(shots) - 1),
            tts=abs_path(tts),
            tts_duration=(tts.duration_sec or 0.0) if tts else 0.0,
            is_mock=bool(src_asset.is_mock) if src_asset else True,
        ))
    return segs


def new_seed() -> int:
    return random.randint(1, 2**31 - 1)


worker = Worker()
