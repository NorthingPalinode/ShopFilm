"""Director's journal: a human-readable log of what the AI decided and why (shown live in the UI
and replayed in the demo). Entries: {"t": iso, "step": 1-5, "kind": str, "text": str, "image": url|None}."""
from __future__ import annotations

from sqlalchemy.orm import Session

from ..models import Project, iso, now

MAX_ENTRIES = 120


def log(db: Session, project_id: str, step: int, kind: str, text: str, image: str | None = None) -> None:
    p = db.get(Project, project_id)
    if not p:
        return
    entries = list(p.journal or [])
    entries.append({"t": iso(now()), "step": step, "kind": kind, "text": text, "image": image})
    p.journal = entries[-MAX_ENTRIES:]
