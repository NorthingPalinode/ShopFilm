"""Read-only phone share routes scoped to a project's unguessable link."""
from __future__ import annotations

import secrets
import socket
from html import escape
from ipaddress import IPv4Address, ip_address
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import STORAGE_DIR, settings
from ..db import get_db
from ..framing import LANDSCAPE
from ..models import ExportJob, MediaAsset, Project
from ..services.media import abs_path
from ..services.ops import asset_url, get_project, publish_signature, render_signature
from ..services.publish import PLATFORMS

router = APIRouter()
HEADERS = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff"}


def lan_ip() -> str | None:
    addresses = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("1.1.1.1", 9))
            addresses.append(sock.getsockname()[0])
    except OSError:
        pass
    try:
        addresses.extend(socket.gethostbyname_ex(socket.gethostname())[2])
    except OSError:
        pass
    for address in addresses:
        ip = ip_address(address)
        if isinstance(ip, IPv4Address) and ip.is_private and not ip.is_loopback and not ip.is_link_local:
            return address
    return None


def _ready_video(db: Session, p: Project, export_only: bool = False) -> tuple[Path | None, bool]:
    signature = render_signature(db, p)
    kinds = ("export",) if export_only else ("export", "preview")
    job = db.scalar(select(ExportJob).where(
        ExportJob.project_id == p.id, ExportJob.status == "succeeded", ExportJob.signature == signature,
        ExportJob.kind.in_(kinds),
    ).order_by((ExportJob.kind == "export").desc(), ExportJob.created_at.desc()).limit(1))
    path = abs_path(db.get(MediaAsset, job.output_asset_id)) if job and job.output_asset_id else None
    return path, bool(job and job.kind == "export")


def _shared_project(db: Session, token: str) -> Project:
    p = db.scalar(select(Project).where(Project.share_token == token))
    if not p or not p.publish_pack or not all(key in p.publish_pack for key in PLATFORMS):
        raise HTTPException(404, "分享链接无效")
    return p


@router.get("/api/projects/{pid}/finished-preview")
def finished_preview(pid: str, db: Session = Depends(get_db)):
    project = get_project(db, pid)
    jobs = db.scalars(select(ExportJob).where(
        ExportJob.project_id == pid, ExportJob.kind == "preview",
        ExportJob.status == "succeeded", ExportJob.output_asset_id.is_not(None),
    ).order_by(ExportJob.created_at.desc()))
    for job in jobs:
        asset = db.get(MediaAsset, job.output_asset_id)
        if not asset or not abs_path(asset).is_file():
            continue
        snapshot = job.config_snapshot or {}
        return {
            "preview": {"id": job.id, "status": job.status, "url": asset_url(db, job.output_asset_id),
                        "duration_sec": job.duration_sec, "warnings": job.warnings,
                        "aspect_ratio": snapshot.get("aspect_ratio", project.aspect_ratio),
                        "error": job.error_message, "signature": job.signature},
            "includes_end_card": bool(snapshot["shop_card"]) if "shop_card" in snapshot else None,
            "shots": [{"id": shot["id"], "duration": shot["duration"], "video_task": shot.get("video_task")}
                      for shot in snapshot.get("shots", []) if "id" in shot and "duration" in shot],
        }
    return None


@router.post("/api/projects/{pid}/share")
def make_link(pid: str, request: Request, db: Session = Depends(get_db)):
    p = get_project(db, pid)
    video, _ = _ready_video(db, p)
    if not video or not video.is_file() or not p.publish_pack or not all(key in p.publish_pack for key in PLATFORMS):
        raise HTTPException(409, "成片和双平台文案就绪后才可分享")
    if p.publish_pack.get("signature") != publish_signature(db, p):
        raise HTTPException(409, "作品已变更，请先更新发布文案")
    if settings.public_base_url:
        origin = str(settings.public_base_url).rstrip("/")
    else:
        host = lan_ip()
        if not host:
            raise HTTPException(503, "电脑还没有可用的同网地址。请让电脑和手机连上同一个 Wi-Fi，再试一次。")
        port = request.scope["server"][1]
        try:
            with socket.create_connection((host, port), timeout=0.35):
                pass
        except OSError:
            raise HTTPException(503, "当前小店导演只能在这台电脑上打开。可以先下载成片，再发送到手机。") from None
        origin = f"http://{host}:{port}"
    if not p.share_token:
        p.share_token = secrets.token_urlsafe(24)
        db.commit()
    return {"url": f"{origin}/s/{p.share_token}"}


@router.get("/s/{token}", response_class=HTMLResponse)
def share_page(token: str, db: Session = Depends(get_db)):
    p = _shared_project(db, token)
    path, has_export = _ready_video(db, p)
    if not path:
        raise HTTPException(409, "作品已变更，请刷新成片预览")
    sections = []
    for platform, (name, ratio) in PLATFORMS.items():
        pack = p.publish_pack[platform]
        title = pack["titles"][0] if pack["titles"] else p.title
        tags = " ".join("#" + tag for tag in pack["hashtags"])
        body = f'{pack["body"]}\n\n{tags}'
        copy = escape(f'{title}\n\n{body}')
        alternates = "".join(f'<option value="{escape(alt)}">{escape(alt)}</option>' for alt in pack["titles"])
        cover = f'<a href="{token}/cover/{platform}" download>下载封面 · {ratio}</a>' if pack.get("cover_url") else ""
        if pack.get("landscape_cover_url"):
            cover += f'<a href="{token}/cover/{platform}?landscape=true" download>下载横版封面 · 16:9</a>'
        sections.append(f'<section data-body="{escape(body)}"><h2>{name}</h2><label>标题 <select>{alternates}</select></label>'
                        f'<textarea readonly aria-label="{name}发布文案">{copy}</textarea>'
                        f'<div><button type="button">复制文案</button>{cover}</div></section>')
    download = f'<a href="{token}/video?download=true" download>下载 1080P 成片</a>' if has_export else '<p>电脑端导出后，可以在这里下载 1080P 成片。</p>'
    landscape = p.aspect_ratio == LANDSCAPE
    video_width, video_ratio = ("100%", "16/9") if landscape else ("min(100%,300px)", "9/16")
    page = f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(p.title)} · 小店导演</title><style>
:root{{--canvas:#f8f1e6;--paper:#fdfaf4;--ink:#3c291e;--muted:#6a5d50;--border:#e8d9c7;
--coffee:#8f4431;--coffee-hover:#753525;--on-coffee:#fff9ee;--accent:#f2e2d8;
--serif:"Songti SC","Noto Serif CJK SC","STSong","SimSun",serif;
--surface:linear-gradient(150deg,#fffdf9,var(--paper));--shadow:0 6px 17px rgba(97,59,40,.08)}}
*{{box-sizing:border-box}}body{{margin:0;color:var(--ink);font:15px/1.6 "Microsoft YaHei UI","PingFang SC",system-ui,sans-serif;
background:radial-gradient(ellipse at 53% 0%,var(--paper),transparent 66%),var(--canvas)}}
main{{max-width:580px;margin:auto;padding:16px}}header, section,.film{{border:1px solid var(--border);
border-radius:16px;padding:16px;margin:0 0 14px;background:var(--surface);box-shadow:var(--shadow)}}
header{{background:radial-gradient(ellipse at 94% 0%,var(--accent),transparent 68%),var(--surface)}}
header p{{margin:0 0 6px;color:var(--coffee);font-weight:700}}
h1,h2{{font-family:var(--serif);line-height:1.2;overflow-wrap:anywhere}}
h1{{margin:0;font-size:clamp(27px,6vw,38px)}}h2{{margin:0 0 8px;font-size:22px}}
.film{{text-align:center}}.film p{{margin:10px 0 0;color:var(--muted)}}
video{{display:block;width:{video_width};aspect-ratio:{video_ratio};margin:auto;background:var(--ink);border-radius:12px;object-fit:contain}}
textarea,select{{border:1px solid var(--border);border-radius:10px;padding:8px 10px;font:inherit;color:inherit;background:var(--paper)}}
textarea{{display:block;width:100%;min-height:150px;resize:vertical}}select{{max-width:100%;margin-bottom:10px}}label{{display:block}}
button,a{{display:inline-flex;align-items:center;min-height:40px;margin:8px 8px 0 0;padding:7px 12px;
border:1px solid var(--border);border-radius:12px;color:var(--coffee-hover);background:var(--paper);font:inherit;text-decoration:none}}
button,.film a{{background:linear-gradient(170deg,var(--coffee),var(--coffee-hover));color:var(--on-coffee);border-color:var(--coffee)}}
button{{cursor:pointer}}a:hover,button:hover{{border-color:var(--coffee-hover)}}:focus-visible{{outline:2px solid var(--coffee);outline-offset:2px}}
</style></head><body><main>
<header><p>小店导演 · ShopFilm AI</p><h1>{escape(p.title)}</h1></header>
<div class="film"><video src="{token}/video" controls playsinline preload="metadata"></video>{download}</div>
{''.join(sections)}
</main><script>
document.querySelectorAll("section select").forEach(select => select.addEventListener("change", () => {{
  const section = select.closest("section");
  section.querySelector("textarea").value = select.value + "\\n\\n" + section.dataset.body;
}}));
document.querySelectorAll("button").forEach(button => button.addEventListener("click", async () => {{
  const text = button.closest("section").querySelector("textarea");
  let copied = false;
  try {{
    if (navigator.clipboard) {{ await navigator.clipboard.writeText(text.value); copied = true; }}
    else {{ text.focus(); text.select(); copied = document.execCommand("copy"); }}
  }} catch {{}}
  button.textContent = copied ? "已复制" : "请长按文案复制";
}}));
</script></body></html>"""
    return HTMLResponse(page, headers=HEADERS)


@router.get("/s/{token}/video")
def share_video(token: str, download: bool = False, db: Session = Depends(get_db)):
    path, _ = _ready_video(db, _shared_project(db, token), export_only=download)
    if not path or not path.is_file():
        raise HTTPException(404, "成片不存在")
    return FileResponse(path, media_type="video/mp4", filename=path.name if download else None, headers=HEADERS)


@router.get("/s/{token}/cover/{platform}")
def share_cover(token: str, platform: str, landscape: bool = False, db: Session = Depends(get_db)):
    p = _shared_project(db, token)
    pack = p.publish_pack.get(platform) if platform in PLATFORMS else None
    cover_url = (pack or {}).get("landscape_cover_url" if landscape else "cover_url")
    if not cover_url:
        raise HTTPException(404, "封面不存在")
    path = STORAGE_DIR / "covers" / Path(cover_url).name
    if not path.is_file():
        raise HTTPException(404, "封面不存在")
    return FileResponse(path, media_type="image/jpeg", filename=path.name, headers=HEADERS)
