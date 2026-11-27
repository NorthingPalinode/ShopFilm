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


async def download(url: str, out: Path, timeout: float = 120) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
        async with client.stream("GET", url) as r:
            r.raise_for_status()
            with open(out, "wb") as f:
                async for chunk in r.aiter_bytes():
                    f.write(chunk)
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
