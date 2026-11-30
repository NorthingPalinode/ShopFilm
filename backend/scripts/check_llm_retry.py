"""Offline HTTP retry and API error checks. Run with backend/.venv/Scripts/python."""
import asyncio
import json
import logging
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


async def check():
    from app.db import Base, engine, session_scope
    from app.main import app
    from app.services import ops
    from app.services.model_registry import ModelProfile
    from app.services.providers import llm

    profile = ModelProfile("fixture", "llm", "fixture", "openai_compatible", "fixture", "fixture",
                           base_url="https://fixture.volces.com", api_key="fake")
    real_client = httpx.AsyncClient

    async def run(sequence, expected_delays, error=None):
        sent = []

        def respond(request):
            sent.append(json.loads(request.content))
            item = sequence[len(sent) - 1]
            if isinstance(item, Exception):
                raise item
            if item == "success":
                return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})
            status, reason = item
            return httpx.Response(status, text=reason)

        def client(**kwargs):
            return real_client(transport=httpx.MockTransport(respond), **kwargs)

        with patch.object(llm.httpx, "AsyncClient", client), patch.object(llm.asyncio, "sleep", new_callable=AsyncMock) as sleep:
            try:
                result = await llm.llm_chat("system", "user", profile=profile)
            except RuntimeError as exc:
                assert error and error in str(exc), exc
            else:
                assert error is None and result[0] == "ok"
        assert len(sent) == len(sequence)
        assert [call.args[0] for call in sleep.await_args_list] == expected_delays
        return sent

    try:
        await run([(429, "busy"), (503, "down"), "success"], [1, 2])
        sent = await run([(400, "thinking"), httpx.ReadTimeout("timeout"),
                          (400, "response_format"), "success"], [1])
        assert "thinking" in sent[0] and "thinking" not in sent[1] and "response_format" not in sent[-1]
        await run([(503, "down")] * 3, [1, 2], error="503")
        await run([(401, "unauthorized")], [], error="401")
        print("LLM: 429 + 503 恢复，网络错误恢复，退避 1s/2s，失败最多请求三次，401 不重试")

        Base.metadata.create_all(engine)
        with session_scope() as db:
            pid = ops.create_project(db).id
        async with real_client(transport=httpx.ASGITransport(app=app, client=("127.0.0.1", 9100)),
                               base_url="http://test") as client:
            paths = [
                ("analyze", "analyze", "商品识别失败"),
                ("concepts/generate", "generate_concepts", "创意生成失败"),
                ("storyboard/generate", "generate_storyboard", "分镜生成失败"),
            ]
            for path, name, message in paths:
                url = f"/api/projects/{pid}/{path}"
                assert (await client.post(url, json={})).status_code == 400
                with patch.object(ops, name, side_effect=httpx.ReadTimeout("private upstream detail")):
                    response = await client.post(url, json={})
                assert response.status_code == 502, response.text
                assert message in response.json()["detail"] and "private" not in response.text
        print("API: 识图、创意、分镜的上游错误均返回中文 502，校验错误均保留 400")
    finally:
        engine.dispose()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="shopfilm-llm-check-") as directory:
        os.environ["SHOPFILM_STORAGE"] = directory
        active = {slot: f"preset_mock_{slot}" for slot in ("llm", "image", "video", "tts")}
        Path(directory, "model_settings.json").write_text(
            json.dumps({"active": active, "custom": [], "preset_overrides": {}}), encoding="utf-8",
        )
        logging.disable(logging.CRITICAL)
        asyncio.run(check())
