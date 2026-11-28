import asyncio
import base64
import json
import re
from pathlib import Path

import httpx
from PIL import Image
from io import BytesIO

from ...config import settings


def image_data_url(path: Path, max_side: int = 1536) -> str:
    """Encode an image as a JPEG data URL (downscaled to keep payloads small)."""
    with Image.open(path) as im:
        im = im.convert("RGB")
        im.thumbnail((max_side, max_side))
        buf = BytesIO()
        im.save(buf, format="JPEG", quality=90)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def ark_headers() -> dict:
    if not settings.ark_api_key:
        raise RuntimeError("未配置 ARK_API_KEY")
    return {"Authorization": f"Bearer {settings.ark_api_key}", "Content-Type": "application/json"}


async def download(url: str, out: Path, timeout: float = 120, attempts: int = 4) -> Path:
    """Stream a (paid) generation result to disk. Retries transient network failures: losing a finished
    image or video to one dropped connection would otherwise fail the task and cost a re-generation."""
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".part")
    for i in range(attempts):
        try:
            async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
                async with client.stream("GET", url) as r:
                    r.raise_for_status()
                    with open(tmp, "wb") as f:
                        async for chunk in r.aiter_bytes():
                            f.write(chunk)
            tmp.replace(out)
            return out
        except (httpx.TransportError, httpx.RemoteProtocolError) as e:
            tmp.unlink(missing_ok=True)
            if i == attempts - 1:
                raise RuntimeError(f"下载生成结果失败（已重试 {attempts} 次）：{e}") from e
            await asyncio.sleep(2 * (i + 1))
    return out


def parse_json_loose(text: str):
    """Parse JSON from model output, tolerating ```json fences and surrounding prose."""
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    for open_c, close_c in (("{", "}"), ("[", "]")):
        s, e = text.find(open_c), text.rfind(close_c)
        if s != -1 and e > s:
            try:
                return json.loads(text[s : e + 1])
            except json.JSONDecodeError:
                continue
    raise ValueError("模型输出不是合法 JSON")


async def post_retry_connect(client: httpx.AsyncClient, url: str, attempts: int = 3, **kw) -> httpx.Response:
    """POST that retries only when the connection could not be established (the request never reached the
    server, so retrying cannot create a duplicate paid task)."""
    for i in range(attempts):
        try:
            return await client.post(url, **kw)
        except (httpx.ConnectError, httpx.ConnectTimeout):
            if i == attempts - 1:
                raise
            await asyncio.sleep(2 * (i + 1))
    raise RuntimeError("unreachable")
