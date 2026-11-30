"""Pre-project product analysis and updates to the home form's reused draft."""

import logging
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from PIL import Image, ImageOps
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from ..db import get_db
from ..services import director, ops
from .api import BriefBody

router = APIRouter(prefix="/api/quick")
log = logging.getLogger(__name__)


def prepare_image(upload: UploadFile, output: Path) -> None:
    try:
        with Image.open(upload.file) as source:
            image = ImageOps.exif_transpose(source).convert("RGB")
        image.thumbnail((2048, 2048))
        image.save(output, quality=92)
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise HTTPException(400, "照片无法读取，请换一张照片。") from exc


@router.post("/analyze")
async def analyze_product(
    raw_prompt: Annotated[str, Form(min_length=1, max_length=2000)],
    files: Annotated[list[UploadFile], File()],
):
    prompt = raw_prompt.strip()
    if not prompt or not 1 <= len(files) <= 3:
        raise HTTPException(400, "请添加 1–3 张商品照片，并写一句宣传需求。")
    with TemporaryDirectory(prefix="shopfilm-quick-") as directory:
        images = []
        for index, upload in enumerate(files):
            path = Path(directory) / f"product-{index}.jpg"
            await run_in_threadpool(prepare_image, upload, path)
            images.append(path)
        try:
            fields, _ = await director.analyze(prompt, images)
        except Exception as exc:
            log.exception("Quick product analysis failed")
            raise HTTPException(502, "暂时没能识别商品，请手动填写。") from exc
    return fields


class QuickBriefBody(BriefBody):
    raw_prompt: str


@router.put("/projects/{pid}/product-brief")
def update_reused_brief(pid: str, body: QuickBriefBody, db: Session = Depends(get_db)):
    project = ops.get_project(db, pid)
    project.brief.raw_prompt = body.raw_prompt
    ops.update_brief(db, project, body.model_dump(exclude={"lock", "raw_prompt"}), body.lock)
    db.commit()
    return {"ok": True}
