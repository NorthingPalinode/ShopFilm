"""Checks for the pure fidelity-window selection (no models, no database).

Run: backend/.venv/Scripts/python backend/scripts/check_fidelity_window.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.fidelity_window import select_window  # noqa: E402

STEP = 0.4


def fid(scores, duration=None, motion=None, glitches=(), defect="变形", where="杯身右侧"):
    samples = []
    for i, v in enumerate(scores):
        bad = v is not None and v < 7
        samples.append({"t": round(i * STEP, 2), "score": v, "raw": v,
                        "defect": defect if bad else "", "where": where if bad else ""})
    duration = duration if duration is not None else round(len(scores) * STEP, 2)
    if motion is None:
        motion = [[round(i * 0.1, 2), 2.0] for i in range(int(duration * 10))]
    return {"duration": duration, "samples": samples, "motion": motion, "glitches": list(glitches)}


failures = 0


def check(name, cond, detail=""):
    global failures
    print(("PASS " if cond else "FAIL ") + name + (f"  ({detail})" if detail and not cond else ""))
    failures += 0 if cond else 1


# 1. all good: keep the default window, untouched
w = select_window(fid([10] * 15, 6.0), 4.35)
check("clean clip keeps start 0", w.ok and w.start == 0 and w.slow == 1 and not w.moved, w)
check("clean clip default_ok", w.default_ok is True)

# 2. drift at the end (from 4.8 s on) inside a 6 s clip, need 4.35 -> start 0 still fine? covered up to 4.35+0.2
w = select_window(fid([10] * 12 + [3, 3, 3], 6.0), 4.35)
check("late drift outside default window: no move", w.ok and w.start == 0, w)

# 3. drift starting at 3.6 s, need 4.35, clip 6 s: no start fits before drift without slow, check failure/slow
w = select_window(fid([10] * 9 + [3] * 6, 6.0), 3.3)
check("drift after 3.6 s, need 3.3: default passes", w.ok and w.start == 0, w)
w = select_window(fid([10] * 9 + [3] * 6, 6.0), 3.6)
check("drift right after the window needs a slow-down", w.ok and w.slow > 1.0 and w.start == 0, w)
check("slow-down reason mentions 慢放", "慢放" in w.reason_zh, w.reason_zh)

# 4. shaky opening (0-0.8 s) avoided by moving the start
w = select_window(fid([3, 3, 10, 10, 10, 10, 10, 10, 10, 10, 10, 10, 10, 10, 10], 6.0), 4.35)
check("bad opening is skipped", w.ok and w.start >= 0.8 and w.slow == 1.0, w)
check("rescued flag", w.moved and w.default_ok is False)
check("reason names the avoided range", "第 0–0.4 秒" in w.reason_zh, w.reason_zh)

# 5. drift in the middle: cannot be avoided
w = select_window(fid([10] * 5 + [3, 3] + [10] * 8, 6.0), 4.35)
check("mid-clip drift fails", w.ok is False, w)
check("failure reason has seconds", "秒" in w.reason_zh and "建议重拍" in w.reason_zh, w.reason_zh)

# 6. splash hook: start must stay <= 0.2 s
w = select_window(fid([3, 3, 10, 10, 10, 10, 10, 10, 10, 10, 10, 10, 10, 10, 10], 6.0), 4.35, max_start=0.2)
check("splash hook cannot skip the opening", w.ok is False and w.start <= 0.2, w)

# 7. pinned end (last-frame chaining)
w = select_window(fid([10] * 15, 6.0), 4.35, pin_end=True)
check("pinned end uses the clip tail", abs(w.start + w.span - 6.0) < 1e-6 and w.ok, w)

# 8. manual override is respected and clamped
w = select_window(fid([10] * 15, 6.0), 4.35, override_start=5.0)
check("override clamped to fit", abs(w.start - (6.0 - 4.35)) < 1e-6, w)

# 9. product out of frame (None) is not penalised
w = select_window(fid([10, None, None, None, 10, 10, 10, 10, 10, 10, 10, 10, 10, 10, 10], 6.0), 4.35)
check("absent samples do not fail", w.ok and w.start == 0, w)

# 10. glitch inside the default window is avoided
w = select_window(fid([10] * 15, 6.0, glitches=[0.3]), 4.35)
check("glitch at 0.3 s skipped", w.ok and w.start > 0.3, w)

# 11. no data -> legacy behaviour
w = select_window(None, 4.35)
check("no data keeps legacy start 0", w.ok is None and w.start == 0 and w.slow == 1.0, w)
w = select_window(None, 4.35, base_slow=1.22)
check("no data keeps existing slow factor", w.slow == 1.22, w)

# 12. clip too short
w = select_window(fid([10] * 10, 4.0), 4.9)
check("too short clip fails", w.ok is False and "放不下" in w.reason_zh, w)

# 13. motion retention: two passing windows, prefer the one keeping the action
motion = [[round(i * 0.1, 2), (6.0 if i < 20 else 0.2)] for i in range(60)]
w = select_window(fid([3] + [10] * 14, 6.0, motion=motion), 4.35)
check("prefers keeping the early action", w.ok and w.start < 0.7, w)

# 14. existing slow factor (pour shot) is kept, no extra slow
w = select_window(fid([10] * 15, 6.0), 4.35, base_slow=1.22)
check("base slow kept", w.slow == 1.22 and abs(w.span - 4.35 / 1.22) < 1e-3, w)

# 15. clip a bit shorter than need: the transition overlap may hold the last frame (legacy behaviour)
w = select_window(fid([10] * 13, 5.04), 5.35, tail_pad=0.35)
check("tail pad keeps default, no slow-down", w.ok and w.start == 0 and w.slow == 1.0 and not w.moved, w)
w = select_window(fid([10] * 13, 5.04), 5.35)
check("without pad a short clip needs slow", w.ok and w.slow > 1.0, w)

print(f"\n{failures} failed" if failures else "\nall passed")
sys.exit(1 if failures else 0)
