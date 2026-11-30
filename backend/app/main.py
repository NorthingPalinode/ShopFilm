import asyncio
import logging
from contextlib import asynccontextmanager
from ipaddress import ip_address

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse
from fastapi.staticfiles import StaticFiles

from .config import ASSETS_DIR, BASE_DIR, STORAGE_DIR, ensure_dirs, settings
from .db import Base, engine, ensure_columns
from .routers.api import router
from .routers.quick import router as quick_router
from .routers.share import router as share_router
from .services.bootstrap_assets import ensure_builtin_assets
from .services.worker import worker

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    ensure_dirs()
    Base.metadata.create_all(engine)
    ensure_columns()
    await asyncio.to_thread(ensure_builtin_assets)
    worker.start(asyncio.get_running_loop())
    yield


app = FastAPI(title="ShopFilm AI · 小店导演", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(router)
app.include_router(quick_router)
app.include_router(share_router)


@app.middleware("http")
async def restrict_lan_to_shares(request: Request, call_next):
    if request.client and not request.url.path.startswith("/s/"):
        try:
            remote = not ip_address(request.client.host).is_loopback
        except ValueError:
            remote = False
        if remote:
            return PlainTextResponse("请通过作品二维码打开手机分享页。", status_code=404)
    return await call_next(request)


ensure_dirs()
app.mount("/media", StaticFiles(directory=STORAGE_DIR), name="media")
app.mount("/builtin", StaticFiles(directory=ASSETS_DIR), name="builtin")

# Serve the built frontend (frontend/dist) when present, for one-command demos.
_dist = BASE_DIR.parent / "frontend" / "dist"
if _dist.exists():
    app.mount("/", StaticFiles(directory=_dist, html=True), name="spa")
