"""Append-only generation archive: every model call output is persisted and never overwritten or lost."""
from __future__ import annotations

import json
import shutil
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..config import STORAGE_DIR

ARCHIVE_DIR = STORAGE_DIR / "archive"


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:6]


def _ensure(category: str) -> Path:
    d = ARCHIVE_DIR / category
    d.mkdir(parents=True, exist_ok=True)
    return d


def _safe_json(obj: Any) -> Any:
    if isinstance(obj, Path):
        return str(obj)
    if isinstance(obj, dict):
        return {str(k): _safe_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_safe_json(v) for v in obj]
    return obj


def archive_llm(
    purpose: str,
    provider: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    raw_response: str,
    parsed: Any = None,
    images: list[Path] | None = None,
    extra: dict | None = None,
) -> Path:
    """Persist every LLM/VLM request + response as a timestamped JSON record."""
    d = _ensure("llm")
    safe_purpose = "".join(c if c.isalnum() or c in "-_" else "_" for c in (purpose or "chat"))[:40]
    out = d / f"{_stamp()}_{safe_purpose}.json"
    record = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "category": "llm",
        "purpose": purpose,
        "provider": provider,
        "model": model,
        "system_prompt": system_prompt,
        "user_prompt": user_prompt,
        "images": [str(p) for p in (images or [])],
        "raw_response": raw_response,
        "parsed": _safe_json(parsed),
        "extra": _safe_json(extra or {}),
    }
    out.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def archive_media(
    category: str,
    src_file: Path,
    meta: dict,
    tag: str = "",
) -> Path | None:
    """Copy a generated image/video/audio/export file into the permanent archive with sidecar JSON metadata."""
    if not src_file or not src_file.exists():
        return None
    d = _ensure(category)
    safe_tag = "".join(c if c.isalnum() or c in "-_" else "_" for c in tag)[:36]
    stem = f"{_stamp()}_{safe_tag}" if safe_tag else _stamp()
    ext = src_file.suffix or ".bin"
    dst = d / f"{stem}{ext}"
    shutil.copy2(src_file, dst)
    sidecar = d / f"{stem}.meta.json"
    record = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "category": category,
        "archived_file": dst.name,
        "original_path": str(src_file),
        "size_bytes": dst.stat().st_size,
        **_safe_json(meta),
    }
    sidecar.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    return dst


def archive_video_submission(meta: dict, tag: str = "") -> Path:
    """Record a video task submission immediately so external_task_id is never lost even on crash."""
    d = _ensure("video_tasks")
    safe_tag = "".join(c if c.isalnum() or c in "-_" else "_" for c in tag)[:36]
    stem = f"{_stamp()}_{safe_tag}" if safe_tag else _stamp()
    out = d / f"{stem}.submit.json"
    record = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "created_epoch": time.time(),
        **_safe_json(meta),
    }
    out.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def archive_summary() -> dict:
    """Return counts and total disk usage of archived artifacts across categories."""
    out: dict[str, dict] = {}
    total_files = 0
    total_bytes = 0
    for cat in ("llm", "images", "videos", "audio", "exports"):
        d = ARCHIVE_DIR / cat
        if not d.exists():
            out[cat] = {"count": 0, "bytes": 0}
            continue
        files = [f for f in d.iterdir() if f.is_file() and not f.name.endswith(".meta.json")]
        b = sum(f.stat().st_size for f in files)
        out[cat] = {"count": len(files), "bytes": b}
        total_files += len(files)
        total_bytes += b
    return {
        "archive_dir": str(ARCHIVE_DIR),
        "total_files": total_files,
        "total_bytes": total_bytes,
        "categories": out,
    }
