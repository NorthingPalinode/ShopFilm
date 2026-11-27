import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from .config import ASSETS_DIR, BASE_DIR, STORAGE_DIR, ensure_dirs, settings
from .db import Base, engine
from .routers.api import router
from .services.bootstrap_assets import ensure_builtin_assets
from .services.worker import worker

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    ensure_dirs()
    Base.metadata.create_all(engine)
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
ensure_dirs()
app.mount("/media", StaticFiles(directory=STORAGE_DIR), name="media")
app.mount("/builtin", StaticFiles(directory=ASSETS_DIR), name="builtin")

# Serve the built frontend (frontend/dist) when present, for one-command demos.
_dist = BASE_DIR.parent / "frontend" / "dist"
if _dist.exists():
    app.mount("/", StaticFiles(directory=_dist, html=True), name="spa")
