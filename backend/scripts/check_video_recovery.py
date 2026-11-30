"""Offline checks for video polling, retry, restart recovery, and generation deduplication."""
import asyncio
import json
import logging
import os
import sys
import tempfile
from importlib import import_module
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


async def check_poll_adapters():
    from app.services.model_registry import ModelProfile
    from app.services.providers import video

    client = httpx.AsyncClient

    async def simulate(adapter, content):
        profile = ModelProfile("fixture", "video", "fixture", "video", "fixture", "fixture",
                               base_url="https://fixture.invalid", api_key="fake")
        sent = []

        def respond(request):
            sent.append(request.method)
            if len(sent) == 1:
                raise httpx.ReadTimeout("timeout", request=request)
            if len(sent) == 2:
                raise httpx.ConnectError("offline", request=request)
            return httpx.Response(200, json={"status": "succeeded", "content": content})

        transport = httpx.MockTransport(respond)
        with patch.object(video.httpx, "AsyncClient", side_effect=lambda **kw: client(transport=transport, **kw)):
            provider = adapter(profile)
            for reason in ("ReadTimeout", "ConnectError"):
                result = await provider.poll("remote-id")
                assert result.status == "running" and reason in result.error
            assert (await provider.poll("remote-id")).status == "succeeded"
        assert sent == ["GET"] * 3

    url = "https://fixture.invalid/clip.mp4"
    await simulate(video.ArkSeedanceVideo, {"video_url": url})
    await simulate(video.MiniMaxVideo, {"url": url})
    print("Seedance / MiniMax: 模拟读取超时、断网均保持 running，下一次查询成功")


async def check_worker():
    from app.db import Base, engine, session_scope
    from app.main import app
    from app.models import CreativeBrief, GenerationTask, Shot
    from app.services import media, ops
    from app.services.providers.video import PollResult
    from sqlalchemy import func, select

    module = import_module("app.services.worker")
    worker = module.worker
    running = PollResult("running")
    ready = PollResult("succeeded", "https://fixture.invalid/clip.mp4")
    error = PollResult("running", error="暂时断网")
    planned = {
        "resumable": iter([httpx.ReadTimeout("timeout")] + [error] * 8 + [running] + [error] * 9 + [ready]),
        "retry": iter([error] * 10 + [ready]),
        "no-url": iter([PollResult("succeeded", " ")]),
        "auto": iter([ready]),
    }
    polled = []
    retry_can_finish = asyncio.Event()

    async def poll(remote_id):
        polled.append(remote_id)
        result = next(planned[remote_id])
        if isinstance(result, Exception):
            raise result
        if remote_id == "retry" and result == ready:
            await retry_can_finish.wait()
        return result

    async def fetch(url, out):
        assert url == ready.result_url
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"fixture")

    async def drain():
        while worker._bg:
            await asyncio.gather(*worker._bg)

    provider = SimpleNamespace(name="fixture", model="fixture", is_mock=False, poll=poll, fetch=AsyncMock(side_effect=fetch),
                               submit=AsyncMock(side_effect=AssertionError("never submit a new video in this check")))
    try:
        Base.metadata.create_all(engine)
        with session_scope() as db:
            project = ops.create_project(db, "fixture")
            pid = project.id
            creative = CreativeBrief(project_id=pid, title="fixture")
            db.add(creative)
            db.flush()
            project.selected_concept_id = creative.id
            tasks = {}
            shots = {}
            for index, (key, status, remote) in enumerate([
                ("resume", "running", "resumable"),
                ("retry", "running", "retry"),
                ("url", "running", "no-url"),
                ("uncertain", "running", None),
                ("qc", "succeeded", None),
                ("auto", "failed", "auto"),
            ]):
                shot = Shot(project_id=pid, concept_id=creative.id, order_index=index)
                db.add(shot)
                db.flush()
                t = GenerationTask(project_id=pid, shot_id=shot.id, task_kind="video", status=status,
                                   external_task_id=remote, params={"qc_status": "running"} if key == "qc" else {})
                db.add(t)
                db.flush()
                tasks[key], shots[key] = t.id, shot.id
            auto = GenerationTask(project_id=pid, shot_id=shots["auto"], task_kind="video", version_no=2)
            db.add(auto)
            db.flush()
            tasks["auto_new"] = auto.id

        with (
            patch.object(module, "get_video_provider", return_value=provider),
            patch.object(module.settings, "video_poll_interval_sec", 0),
            patch.object(media, "probe", return_value={"duration": 5}),
            patch.object(worker, "_video_qc", new_callable=AsyncMock),
        ):
            worker.start(asyncio.get_running_loop())
            worker.submit_task(tasks["resume"])
            worker.submit_task(tasks["resume"])
            await drain()
            with session_scope() as db:
                assert db.get(GenerationTask, tasks["resume"]).status == "succeeded"
                assert db.get(GenerationTask, tasks["auto_new"]).external_task_id == "auto"
                assert db.get(GenerationTask, tasks["auto_new"]).status == "succeeded"
                fail = db.get(GenerationTask, tasks["retry"])
                assert fail.status == "failed" and "连续 10 次" in fail.error_message
                no_url = db.get(GenerationTask, tasks["url"])
                assert no_url.status == "failed" and "未返回可下载的视频地址" in no_url.error_message
                uncertain = db.get(GenerationTask, tasks["uncertain"])
                assert uncertain.status == "failed" and "人工确认" in uncertain.error_message
                assert uncertain.params["submission_needs_confirmation"]
                assert db.get(GenerationTask, tasks["qc"]).params["qc_status"] == "skipped"
            assert provider.fetch.await_count == 2
            assert polled.count("resumable") == 20 and polled.count("retry") == 10
            assert polled.count("no-url") == 1 and polled.count("auto") == 1
            print("Worker: 连续 9 次查询错误后恢复并清零，连续 10 次才失败，空 URL 不下载")

            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app, client=("127.0.0.1", 9100)),
                                         base_url="http://test") as client:
                retry_url = f"/api/shots/{shots['retry']}/video/generate"
                try:
                    responses = await asyncio.gather(client.post(retry_url), client.post(retry_url))
                    assert all(r.status_code == 200 and r.json()["task_id"] == tasks["retry"] for r in responses)
                finally:
                    retry_can_finish.set()
                ambiguous = await client.post(f"/api/shots/{shots['uncertain']}/video/generate")
                assert ambiguous.status_code == 409 and "人工确认" in ambiguous.json()["detail"]
                await drain()
                with session_scope() as db:
                    assert db.get(GenerationTask, tasks["retry"]).status == "succeeded"
                with patch.object(worker, "submit_task"):
                    url = f"/api/projects/{pid}/keyframes/generate-all"
                    responses = await asyncio.gather(client.post(url), client.post(url))
                assert all(r.status_code == 200 for r in responses)
                with session_scope() as db:
                    count = db.scalar(select(func.count()).select_from(GenerationTask).where(
                        GenerationTask.task_kind == "keyframe", GenerationTask.project_id == pid,
                    ))
                    assert count == len(shots), count
            assert provider.submit.await_count == 0 and polled.count("retry") == 11
        print("恢复与重试: 原远端任务号续查，状态不明需人工确认，重启质检跳过，重复调度与首帧双击无重复生成")
    finally:
        engine.dispose()


async def main():
    await check_poll_adapters()
    await check_worker()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="shopfilm-video-check-") as directory:
        os.environ["SHOPFILM_STORAGE"] = directory
        active = {slot: f"preset_mock_{slot}" for slot in ("llm", "image", "video", "tts")}
        Path(directory, "model_settings.json").write_text(
            json.dumps({"active": active, "custom": [], "preset_overrides": {}}), encoding="utf-8",
        )
        logging.disable(logging.CRITICAL)
        asyncio.run(main())
