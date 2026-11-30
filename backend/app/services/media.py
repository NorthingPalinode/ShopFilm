"""Storage paths, asset registration and FFmpeg helpers."""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
from pathlib import Path

import imageio_ffmpeg
from PIL import Image
from sqlalchemy.orm import Session

from ..config import STORAGE_DIR
from ..models import MediaAsset

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()


class FFmpegError(RuntimeError):
    pass


def rel(path: Path) -> str:
    return path.resolve().relative_to(STORAGE_DIR.resolve()).as_posix()


def abs_path(asset: MediaAsset | None) -> Path | None:
    if not asset:
        return None
    return STORAGE_DIR / asset.local_path


def url_for(asset: MediaAsset | None) -> str | None:
    if not asset:
        return None
    return f"/media/{asset.local_path}"


def url_for_path(path: Path | None) -> str | None:
    if not path:
        return None
    return f"/media/{rel(path)}"


def short_hash(*parts) -> str:
    raw = json.dumps(parts, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def register_asset(
    db: Session,
    project_id: str,
    asset_type: str,
    path: Path,
    provider: str = "",
    is_mock: bool = False,
    duration: float | None = None,
) -> MediaAsset:
    width = height = None
    if path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
        with Image.open(path) as im:
            width, height = im.size
    elif path.suffix.lower() in {".mp4", ".mp3", ".m4a", ".wav"}:
        info = probe(path)
        duration = duration if duration is not None else info.get("duration")
        width, height = info.get("width"), info.get("height")
    asset = MediaAsset(
        project_id=project_id,
        asset_type=asset_type,
        local_path=rel(path),
        width=width,
        height=height,
        duration_sec=duration,
        source_provider=provider,
        is_mock=is_mock,
    )
    db.add(asset)
    db.flush()
    return asset


def run_ffmpeg(args: list[str], timeout: int = 600, cwd: Path | None = None) -> str:
    cmd = [FFMPEG, "-hide_banner", "-loglevel", "error", "-y", *args]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                          cwd=str(cwd) if cwd else None)
    if proc.returncode != 0:
        raise FFmpegError(proc.stderr.strip()[-2000:] or f"ffmpeg exited {proc.returncode}")
    return proc.stderr


_DUR_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")
_RES_RE = re.compile(r"Video:.*?(\d{2,5})x(\d{2,5})")


def probe(path: Path) -> dict:
    """Probe duration/resolution without ffprobe (parses `ffmpeg -i` output)."""
    try:
        proc = subprocess.run(
            [FFMPEG, "-hide_banner", "-i", str(path)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15,
        )
    except subprocess.TimeoutExpired as exc:
        raise FFmpegError("读取媒体时长和分辨率超时，请检查文件后重试。") from exc
    out = proc.stderr
    info: dict = {}
    m = _DUR_RE.search(out)
    if m:
        h, mi, s = m.groups()
        info["duration"] = int(h) * 3600 + int(mi) * 60 + float(s)
    m = _RES_RE.search(out)
    if m:
        info["width"], info["height"] = int(m.group(1)), int(m.group(2))
    return info


def fit_cover(img: Image.Image, size: tuple[int, int]) -> Image.Image:
    """Scale + center-crop an image to exactly `size`."""
    tw, th = size
    w, h = img.size
    scale = max(tw / w, th / h)
    nw, nh = max(tw, round(w * scale)), max(th, round(h * scale))
    img = img.resize((nw, nh), Image.LANCZOS)
    left, top = (nw - tw) // 2, (nh - th) // 2
    return img.crop((left, top, left + tw, top + th))
