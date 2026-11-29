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
from ..models import CreativeBrief, ExportJob, GenerationTask, MediaAsset, Project, Shot, new_id, now
from . import director, journal, shop, shot_recipes, video_qc
from .archive import archive_media
from .media import abs_path, register_asset, short_hash
from .overlay import ensure_overlay, overlay_has_content
from .providers import get_image_provider, get_tts_provider, get_video_provider
from .providers.tts import ScriptClip, TTSProvider, synth_script
from .critic import critique_keyframes
from .render import FPS, Segment, render

log = logging.getLogger("shopfilm.worker")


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
            n = max(1, int((t.params or {}).get("candidates", settings.keyframe_candidates)))
            outs = [STORAGE_DIR / "keyframes" / f"{shot.id}_v{t.version_no}_c{k}.png" for k in range(n)]
            source_hash = keyframe_hash(shot, style)
            shot_snapshot = Shot(title=shot.title, recipe=shot.recipe, visual_description_zh=shot.visual_description_zh)
            proj = db.get(Project, t.project_id)
            anchors = (proj.brief.visual_features or "") if proj and proj.brief else ""
        # best-of-N: candidates in parallel, then the vision critic picks one against the product photo
        results = await asyncio.gather(
            *[provider.generate(prompt, refs, o, {**ctx, "variant": k}) for k, o in enumerate(outs)],
            return_exceptions=True,
        )
        ok = [o for o, r in zip(outs, results) if not isinstance(r, Exception) and o.exists()]
        if not ok:
            raise next(r for r in results if isinstance(r, Exception))
        critic = None
        if len(ok) > 1 or refs:
            critic = await critique_keyframes(refs[0] if refs else None, ok, shot_snapshot, anchors)
        best = critic["best"] if critic else 0
        with session_scope() as db:
            t = db.get(GenerationTask, task_id)
            shot = db.get(Shot, t.shot_id)
            assets = [register_asset(db, t.project_id, "keyframe", o, provider.name, provider.is_mock) for o in ok]
            t.params = {**(t.params or {}), "candidates": [a.id for a in assets], "critic": critic}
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
            params = t.params or {}
            provider = get_video_provider(params.get("profile_id"), params.get("resolution"))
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
            ext_id = await provider.submit(prompt, first, last, gen_dur, seed, generate_audio=bool(params.get("audio_requested")))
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
        from .ops import render_signature

        self._running.add(job_id)
        try:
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
                    any_mock = any(s.is_mock for s in segments)
                    shop_card = saved.get("shop_card")
                    stamp = time.strftime("%Y%m%d_%H%M%S")
                    if kind == "preview":
                        out = STORAGE_DIR / "previews" / f"{project.id}_{job.signature or stamp}.mp4"
                    else:
                        out = STORAGE_DIR / "exports" / f"ShopFilm_{project.id[:6]}_{stamp}{'_MOCK' if any_mock else ''}.mp4"
                if shop_card:
                    card = await asyncio.to_thread(shop.draw_card, shop_card, any_mock)
                    segments.append(Segment("shop-card", shop.CARD_SECONDS, card, card.stem, True,
                                            overlay=None, tts=None, is_mock=any_mock, transition="none", fixed_still=True))
                result = await asyncio.to_thread(render, segments, bgm, kind, out, saved.get("subtitle_style") or "classic")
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
                        project = db.get(Project, job.project_id)
                        audio_note = "卖点贴片、音效和背景音乐" if project.sound_only else "动态字幕和配音，背景音乐自动让位"
                        journal.log(db, job.project_id, 5, "export",
                                    f"导出 {result.duration:.1f} 秒 1080×1920 成片，包含{audio_note}，目标响度 -14 LUFS。")
                        project.stage = "exported"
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
    return [k for k in dict.fromkeys(kws) if k]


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
            overlay=ensure_overlay(s, brief, is_last, with_subtitle=False, badge=badge) if has_overlay else None,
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
