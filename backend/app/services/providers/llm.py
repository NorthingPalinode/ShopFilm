"""Volcengine Ark chat completions (OpenAI-compatible) with JSON output + validation retry."""
from __future__ import annotations

from pathlib import Path
from typing import TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from ...config import settings
from .common import ark_headers, image_data_url, parse_json_loose

T = TypeVar("T", bound=BaseModel)


async def ark_chat(system: str, user: str, images: list[Path] | None = None, temperature: float = 0.7) -> str:
    model = (settings.ark_vlm_model or settings.ark_llm_model) if images else settings.ark_llm_model
    if not model:
        raise RuntimeError("未配置 ARK_LLM_MODEL")
    if images:
        content: list | str = [{"type": "image_url", "image_url": {"url": image_data_url(p)}} for p in images]
        content.append({"type": "text", "text": user})
    else:
        content = user
    body = {
        "model": model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": content}],
        "temperature": temperature,
        "response_format": {"type": "json_object"},
    }
    async with httpx.AsyncClient(timeout=120) as client:
        r = await client.post(f"{settings.ark_base_url}/chat/completions", headers=ark_headers(), json=body)
        if r.status_code == 400 and "response_format" in r.text:
            body.pop("response_format")
            r = await client.post(f"{settings.ark_base_url}/chat/completions", headers=ark_headers(), json=body)
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"]


async def ark_json(schema: type[T], system: str, user: str, images: list[Path] | None = None, retries: int = 2) -> T:
    last_err: Exception | None = None
    prompt = user
    for _ in range(retries + 1):
        text = await ark_chat(system, prompt, images)
        try:
            return schema.model_validate(parse_json_loose(text))
        except (ValueError, ValidationError) as e:
            last_err = e
            prompt = f"{user}\n\n上一次输出无法通过校验（{str(e)[:300]}），请严格只输出符合要求的 JSON。"
    raise RuntimeError(f"LLM 结构化输出失败：{last_err}")
