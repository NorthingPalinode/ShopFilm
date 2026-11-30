"""OpenAI-compatible chat completions (SiliconFlow / Ark / Custom) with JSON retry & full archiving."""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from ..archive import archive_llm
from ..model_registry import ModelProfile, get_active_profile, resolve_api_key
from .common import image_data_url, parse_json_loose

T = TypeVar("T", bound=BaseModel)


def _auth_headers(profile: ModelProfile) -> dict:
    key = resolve_api_key(profile)
    if not key:
        raise RuntimeError(f"模型「{profile.label}」未配置 API Key，请在右上角「模型配置」中补充或切换模型")
    return {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}


async def _post_chat(client: httpx.AsyncClient, url: str, headers: dict, body: dict) -> httpx.Response:
    for delay in (1, 2, None):
        try:
            response = await client.post(url, headers=headers, json=body)
        except httpx.TransportError:
            if delay is None:
                raise
        else:
            status = response.status_code
            if delay is None or (status != 429 and not 500 <= status < 600):
                return response
        await asyncio.sleep(delay)
    raise AssertionError("request attempts exhausted")


async def llm_chat(
    system: str,
    user: str,
    images: list[Path] | None = None,
    temperature: float = 0.7,
    purpose: str = "chat",
    profile: ModelProfile | None = None,
) -> tuple[str, str, ModelProfile, str]:
    p = profile or get_active_profile("llm")
    if p.is_mock or p.provider_type == "mock":
        raise RuntimeError("当前文本模型为 Mock 模式")
    model = (p.vlm_model or p.model) if images else p.model
    if not model:
        raise RuntimeError(f"模型「{p.label}」未配置 Model ID")
    base = p.base_url.rstrip("/")
    if not base:
        raise RuntimeError(f"模型「{p.label}」未配置 Base URL")

    if images:
        content: list | str = [{"type": "image_url", "image_url": {"url": image_data_url(img)}} for img in images]
        content.append({"type": "text", "text": user})
    else:
        content = user

    body: dict = {
        "model": model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": content}],
        "temperature": temperature,
        "response_format": {"type": "json_object"},
    }
    # Interactive steps: skip long chain-of-thought (Ark reasoning models spend 30k+ chars thinking on a
    # storyboard, i.e. ~100s of waiting). Rules are enforced in code anyway. Opt out with extra.thinking=true.
    if "volces.com" in base and not (p.extra or {}).get("thinking"):
        body["thinking"] = {"type": "disabled"}
    url, headers = f"{base}/chat/completions", _auth_headers(p)
    async with httpx.AsyncClient(timeout=180) as client:
        r = await _post_chat(client, url, headers, body)
        if r.status_code == 400 and "thinking" in r.text:
            body.pop("thinking", None)
            r = await _post_chat(client, url, headers, body)
        if r.status_code == 400 and "response_format" in r.text:
            body.pop("response_format", None)
            r = await _post_chat(client, url, headers, body)
        if r.status_code >= 400:
            raise RuntimeError(f"{p.provider_label} ({model}) 调用失败 {r.status_code}: {r.text[:400]}")
        msg = r.json()["choices"][0]["message"]
        text = msg.get("content") or ""
        reasoning = msg.get("reasoning_content") or ""
    return text, reasoning, p, model


async def llm_json(
    schema: type[T],
    system: str,
    user: str,
    images: list[Path] | None = None,
    retries: int = 2,
    purpose: str = "structured",
) -> T:
    last_err: Exception | None = None
    prompt = user
    for attempt in range(retries + 1):
        text, reasoning, profile, model = await llm_chat(system, prompt, images, purpose=purpose)
        try:
            parsed = schema.model_validate(parse_json_loose(text))
            archive_llm(
                purpose=purpose,
                provider=profile.provider_label,
                model=model,
                system_prompt=system,
                user_prompt=prompt,
                raw_response=text,
                parsed=parsed.model_dump(),
                images=images,
                extra={"attempt": attempt + 1, "profile_id": profile.id, "reasoning_content": reasoning},
            )
            return parsed
        except (ValueError, ValidationError) as e:
            last_err = e
            archive_llm(
                purpose=f"{purpose}_retry{attempt + 1}",
                provider=profile.provider_label,
                model=model,
                system_prompt=system,
                user_prompt=prompt,
                raw_response=text,
                parsed=None,
                images=images,
                extra={"error": str(e)[:400], "profile_id": profile.id, "reasoning_content": reasoning},
            )
            prompt = f"{user}\n\n上一次输出无法通过校验（{str(e)[:300]}），请严格只输出符合要求的 JSON。"
    raise RuntimeError(f"LLM 结构化输出失败：{last_err}")


# Backward-compatible aliases
ark_chat = llm_chat
ark_json = llm_json
