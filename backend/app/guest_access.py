"""Public access with anonymous, browser-scoped projects."""

import re
import secrets
from contextvars import ContextVar

from fastapi import Request
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from .config import settings
from .db import SessionLocal
from .models import ExportJob, GenerationTask, MediaAsset, Project, Shot

COOKIE = "__Host-shopfilm-guest"
SESSION_PATTERN = re.compile(r"[A-Za-z0-9_-]{43}")
READ_METHODS = {"GET", "HEAD", "OPTIONS"}
OWNED_ROUTES = {"shots": Shot, "tasks": GenerationTask, "exports": ExportJob}
PUBLIC_AUDIO = re.compile(r"cache/voice_preview/[\w-]+\.(?:wav|mp3|m4a)")
SHOP_ART = re.compile(r"shop/(?:logo|qr)_[0-9a-f]{16}\.png")

guest_session: ContextVar[str | None] = ContextVar("guest_session", default=None)


def _guarded_project(db, parts: list[str], method: str):
    if len(parts) < 3:
        return None
    area, entry = parts[1:3]
    if area == "projects" and not (entry == "demo" and method == "POST"):
        return db.get(Project, entry)
    if model := OWNED_ROUTES.get(area):
        record = db.get(model, entry)
        return db.get(Project, record.project_id) if record else None
    if area == "quick" and entry == "projects" and len(parts) > 3:
        return db.get(Project, parts[3])
    return None


def _guarded_api(parts: list[str], method: str) -> bool:
    if len(parts) < 3:
        return False
    match parts[1:3]:
        case ["projects", "demo"] if method == "POST":
            return False
        case ["quick", "projects"]:
            return True
        case [area, _]:
            return area == "projects" or area in OWNED_ROUTES


def _allow_media(db, path: str, owner: str) -> bool:
    if PUBLIC_AUDIO.fullmatch(path) or SHOP_ART.fullmatch(path):
        return True
    query = select(Project.id).where(Project.guest_session == owner)
    if match := re.fullmatch(r"overlays/([0-9a-f]{16})_[\w-]+\.png", path):
        query = query.join(Shot).where(Shot.id == match[1])
    elif match := re.fullmatch(r"covers/pub_([0-9a-f]{16})_[\w-]+\.jpg", path):
        query = query.where(Project.id == match[1])
    else:
        query = query.join(MediaAsset).where(MediaAsset.local_path == path)
    return db.scalar(query.limit(1)) is not None


def _allow_owned_request(parts: list[str], method: str, owner: str) -> bool:
    with SessionLocal() as db:
        if parts[0] == "media":
            return _allow_media(db, "/".join(parts[1:]), owner)
        project = _guarded_project(db, parts, method)
        return project is not None and project.guest_session == owner


async def guard_guest_access(request: Request, call_next):
    base_url = settings.public_base_url
    if (base_url and base_url.scheme == "https" and request.url.hostname == base_url.host
            and request.headers.get("x-forwarded-proto") == "http"):
        location = str(base_url).rstrip("/") + request.url.path
        if request.url.query:
            location += "?" + request.url.query
        return RedirectResponse(location, status_code=308)

    parts = request.url.path.strip("/").split("/")
    method = request.method
    path = "/".join(parts)
    if path == "api/system/archive" or path.startswith("media/archive/"):
        return JSONResponse({"detail": "此记录由服务端管理"}, status_code=404)
    if method not in READ_METHODS:
        origin = request.headers.get("origin")
        if origin and origin != str(base_url).rstrip("/"):
            return JSONResponse({"detail": "请求来源无效"}, status_code=403)
        if (path.startswith("api/system/models/") or path == "api/system/voices"
                or path == "api/shop" or path.startswith("api/shop/")
                or (len(parts) == 4 and parts[1] == "projects" and parts[3] == "template")):
            return JSONResponse({"detail": "此设置由服务端管理"}, status_code=403)

    owner = request.cookies.get(COOKIE, "")
    new_session = not SESSION_PATTERN.fullmatch(owner)
    if new_session:
        owner = secrets.token_urlsafe(32)
    if parts[0] == "media" or _guarded_api(parts, method):
        if not await run_in_threadpool(_allow_owned_request, parts, method, owner):
            return JSONResponse({"detail": "找不到这项内容"}, status_code=404,
                                headers={"Cache-Control": "private, no-store"})

    reset = guest_session.set(owner)
    try:
        response = await call_next(request)
    finally:
        guest_session.reset(reset)
    if parts[0] in {"api", "media", "s", ""}:
        response.headers["Cache-Control"] = "private, no-store"
    if new_session and parts[0] in {"api", ""}:
        response.set_cookie(COOKIE, owner, secure=True, httponly=True, samesite="lax", max_age=30 * 86400)
    return response
