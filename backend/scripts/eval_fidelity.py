"""Phase 0 offline evaluation of the fidelity curve + window (docs/FIDELITY-WINDOW.md §8).

Reads the real database READ-ONLY, measures every real (non-mock) generated clip with the vision model,
selects a window, and writes results + a blind labelling page to backend/storage/eval/fidelity/.
No video or image generation is ever called. LLM archives go to an isolated scratch storage.

Run:
  PYTHONIOENCODING=utf-8 backend/.venv/Scripts/python backend/scripts/eval_fidelity.py [--limit N] [--html-only]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

BACKEND = Path(__file__).resolve().parents[1]
REAL = BACKEND / "storage"
OUT = REAL / "eval" / "fidelity"
ISO = Path(os.environ.get("FIDELITY_ISO_STORAGE") or (Path(tempfile.gettempdir()) / "shopfilm_fidelity_iso"))

# Isolate everything the app writes (LLM archives, caches) before importing it.
ISO.mkdir(parents=True, exist_ok=True)
shutil.copy2(REAL / "model_settings.json", ISO / "model_settings.json")
os.environ["SHOPFILM_STORAGE"] = str(ISO)
sys.path.insert(0, str(BACKEND))

from app.services import shot_recipes  # noqa: E402
from app.services.fidelity_window import select_window, shot_constraints  # noqa: E402
from app.services.video_qc import measure_fidelity  # noqa: E402

XFADE = 0.35
DEFAULT_TRANSITION = {"process": "fade", "hero": "zoomin", "outro": "fade"}
MIN_SHOT, MAX_SHOT = 3, 5


def rows() -> list[dict]:
    con = sqlite3.connect(f"file:{REAL / 'shopfilm.db'}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    q = """
    select t.id task_id, t.shot_id, t.project_id, t.version_no, t.provider, t.model_name, t.params,
           a.local_path video, k.local_path keyframe,
           s.recipe, s.ref_mode, s.title, s.camera_movement, s.primary_action, s.end_state, s.visual_description_zh,
           s.voice_duration_sec, s.duration_sec, s.concept_id, s.order_index, s.shot_type,
           pb.visual_features, pb.name product
    from generation_tasks t
    join shots s on s.id = t.shot_id
    join media_assets a on a.id = t.result_asset_id
    left join media_assets k on k.id = t.input_keyframe_asset_id
    left join product_briefs pb on pb.project_id = t.project_id
    where t.task_kind = 'video' and t.status = 'succeeded' and lower(t.provider) != 'mock' and a.is_mock = 0
    order by t.created_at
    """
    out = []
    for r in con.execute(q):
        d = dict(r)
        d["params"] = json.loads(d["params"] or "{}")
        nxt = con.execute("select transition_in, shot_type from shots where concept_id = ? and order_index = ?",
                          (d["concept_id"], d["order_index"] + 1)).fetchone()
        if d["voice_duration_sec"] is not None:
            dur = max(MIN_SHOT, d["voice_duration_sec"])
        else:
            dur = min(MAX_SHOT, max(MIN_SHOT, d["duration_sec"] or 5))
        xfade = bool(nxt) and ((nxt["transition_in"] or DEFAULT_TRANSITION.get(nxt["shot_type"], "fade")) != "none")
        d["shot_duration"] = round(dur, 3)
        d["need"] = round(dur + (XFADE if xfade else 0.0), 3)
        d["tail_pad"] = XFADE if xfade else 0.0
        out.append(d)
    return out


def window_for(r: dict, fid: dict, key: str = "score"):
    recipe = shot_recipes.get(r["recipe"])
    cons = shot_constraints(recipe, last_frame=bool(r["params"].get("last_frame_asset_id")))
    base_slow = 1.22 if r["recipe"] == "pour_layer" and fid["duration"] >= 4.0 else 1.0
    return select_window(fid, r["need"], clip_len=fid["duration"], base_slow=base_slow, tail_pad=r["tail_pad"],
                         key=key, **cons)


def new_passed(w, fid: dict) -> bool:
    return bool(w.ok) and fid["artifacts"] >= 6 and fid["action_match"] >= 5 and not fid["static"]


async def measure(r: dict, sem: asyncio.Semaphore) -> dict:
    shot = SimpleNamespace(recipe=r["recipe"], ref_mode=r["ref_mode"], title=r["title"],
                           camera_movement=r["camera_movement"], primary_action=r["primary_action"], end_state=r["end_state"] or "",
                           visual_description_zh=r["visual_description_zh"])
    video = REAL / r["video"]
    ref = REAL / r["keyframe"] if r["keyframe"] else None
    async with sem:
        fid = await measure_fidelity(video, ref if ref and ref.exists() else None, shot, r["visual_features"] or "",
                                     sheet_dir=OUT / "sheets", stem=r["task_id"])
    return fid


def build_result(r: dict, fid: dict | None, error: str = "") -> dict:
    qc = r["params"].get("qc")
    res = {
        "task_id": r["task_id"], "project_id": r["project_id"], "shot_id": r["shot_id"], "version": r["version_no"],
        "provider": r["provider"], "model": r["model_name"], "product": r["product"], "title": r["title"],
        "recipe": r["recipe"], "ref_mode": r["ref_mode"], "shot_type": r["shot_type"],
        "video": r["video"], "keyframe": r["keyframe"], "need": r["need"], "shot_duration": r["shot_duration"],
        "last_frame": bool(r["params"].get("last_frame_asset_id")),
        "old_qc": qc, "old_passed": (qc or {}).get("passed"),
        "fidelity": fid, "error": error,
    }
    if fid:
        w = window_for(r, fid)
        w_raw = window_for(r, fid, key="raw")
        res["window"] = w.as_dict()
        res["window_raw"] = w_raw.as_dict()
        res["new_passed"] = new_passed(w, fid)
        res["new_passed_raw"] = new_passed(w_raw, fid)
    return res


def recompute(results: dict, by_id: dict) -> None:
    """Re-run the (cheap) window selection on stored measurements, e.g. after tuning fidelity_window.py."""
    for tid, res in results.items():
        if res.get("fidelity") and tid in by_id:
            results[tid] = build_result(by_id[tid], res["fidelity"], res.get("error", ""))


def save(results: dict) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = OUT / "results.json.part"
    tmp.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(OUT / "results.json")


def summary(results: dict) -> dict:
    vals = list(results.values())
    measured = [v for v in vals if v.get("fidelity")]
    with_old = [v for v in measured if v["old_qc"]]
    return {
        "clips": len(vals),
        "measured": len(measured),
        "failed_measurements": [v["task_id"] for v in vals if not v.get("fidelity")],
        "missing_frame_verdicts": sum(v["fidelity"].get("missing", 0) for v in measured),
        "old_retake": sum(1 for v in with_old if not v["old_passed"]),
        "old_with_qc": len(with_old),
        "new_retake": sum(1 for v in measured if not v["new_passed"]),
        "new_retake_raw": sum(1 for v in measured if not v["new_passed_raw"]),
        "window_ok": sum(1 for v in measured if v["window"]["ok"]),
        "window_moved_ok": sum(1 for v in measured if v["window"]["ok"] and v["window"]["moved"]),
        "window_rescued": sum(1 for v in measured if v["window"]["ok"] and v["window"]["default_ok"] is False),
        "window_slowed": sum(1 for v in measured if v["window"]["ok"] and v["window"]["slow"] > 1.0
                             and v["recipe"] != "pour_layer"),
        "window_failed": sum(1 for v in measured if v["window"]["ok"] is False),
        "action_fail": sum(1 for v in measured if v["fidelity"]["action_match"] < 5),
        "artifact_fail": sum(1 for v in measured if v["fidelity"]["artifacts"] < 6),
        "static": sum(1 for v in measured if v["fidelity"]["static"]),
    }


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--html-only", action="store_true", help="rebuild windows + label.html from stored measurements")
    ap.add_argument("--retry-failed", action="store_true")
    ap.add_argument("--concurrency", type=int, default=3)
    args = ap.parse_args()

    OUT.mkdir(parents=True, exist_ok=True)
    data = rows()
    by_id = {r["task_id"]: r for r in data}
    path = OUT / "results.json"
    results: dict = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}

    if not args.html_only:
        todo = [r for r in data if r["task_id"] not in results
                or (args.retry_failed and not results[r["task_id"]].get("fidelity"))]
        if args.limit:
            todo = todo[:args.limit]
        print(f"{len(data)} real clips, {len(todo)} to measure")
        sem = asyncio.Semaphore(args.concurrency)

        async def one(r):
            fid, err = None, ""
            for attempt in range(3):  # the network drops now and then; a failed measurement is retried
                try:
                    fid = await measure(r, sem)
                    err = "" if fid else "测量失败（模型无返回或解析失败）"
                except Exception as e:  # noqa: BLE001
                    fid, err = None, f"{type(e).__name__}: {e}"[:300]
                if fid:
                    break
                await asyncio.sleep(20)
            results[r["task_id"]] = build_result(r, fid, err)
            save(results)
            w = results[r["task_id"]].get("window") or {}
            print(f"  {r['task_id'][:8]} {r['product'] or ''}/{r['title'] or ''}: "
                  f"{'ok' if w.get('ok') else ('FAIL' if w else 'ERR')} {w.get('reason_zh') or err}")

        await asyncio.gather(*(one(r) for r in todo))

    recompute(results, by_id)
    save(results)
    from label_page import write_label_page  # noqa: E402

    write_label_page(results, OUT)
    s = summary(results)
    (OUT / "summary.json").write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(s, ensure_ascii=False, indent=1))
    print(f"label page: {OUT / 'label.html'}")


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    asyncio.run(main())
