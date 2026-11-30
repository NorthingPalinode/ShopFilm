"""Fidelity window: pick the most faithful stretch of one generated clip instead of re-taking it.

Video models often keep the product intact for most of a clip and drift only at the start (the model
"settling" from the still) or in the last second. `video_qc.measure_fidelity` scores every 0.4 s
sample against the approved keyframe; this module is the cheap, pure half: given those samples and
the length the timeline needs, choose the start offset (and an optional slight slow-down) whose
frames all stay faithful. No model calls, no database — it runs on every render with the shot's
current duration, so editing narration never needs a new measurement.

See docs/FIDELITY-WINDOW.md §3.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

THRESHOLD = 7            # smoothed product score every covered sample must reach
SLOWS = (1.0, 1.05, 1.10, 1.15)
STEP = 0.1               # start-offset search granularity (s)
COVER = 0.4              # conservative: a sample's verdict holds until the next sample (step 0.4 s)
MIN_MOTION_RATIO = 0.7   # keep at least 70 % of the default window's motion
HOOK_MAX_START = 0.5
SPLASH_MAX_START = 0.2

_DEFECT_PHRASE = {"变形": "变形", "颜色层次": "颜色层次变化", "部件增减": "部件增减", "文字": "出现文字",
                  "畸形手": "手部畸形", "闪烁": "闪烁"}


@dataclass(frozen=True)
class Window:
    start: float
    slow: float
    span: float              # seconds of source footage used (= need / slow)
    fmin: float | None       # lowest smoothed score inside the window (None: no data)
    motion_ratio: float
    ok: bool | None          # None: no measurement, behave exactly like before
    moved: bool              # differs from the default (start 0, no extra slow-down)
    default_ok: bool | None  # would the old default window [0, need] have passed?
    reason_zh: str
    best_frame_t: float

    def as_dict(self) -> dict:
        return asdict(self)


def _covered(samples: list[dict], a: float, b: float) -> list[dict]:
    # A bad sample at t can be bad anywhere between its neighbours, so it blocks (t - step, t + step).
    return [s for s in samples if s["t"] + COVER > a + 1e-6 and s["t"] - COVER < b - 1e-6]


def _fmin(samples: list[dict], a: float, b: float, key: str) -> float:
    vals = [s[key] for s in _covered(samples, a, b) if s.get(key) is not None]
    return min(vals) if vals else 10.0  # product out of frame the whole time: nothing to drift


def _energy(motion: list[list[float]], a: float, b: float) -> float:
    return sum(v for t, v in motion if a - 1e-6 <= t < b - 1e-6)


def _has_glitch(glitches: list[float], a: float, b: float) -> bool:
    return any(a - 1e-6 <= g < b - 1e-6 for g in glitches)


def _fmt(x: float) -> str:
    return f"{x:.1f}".rstrip("0").rstrip(".") if abs(x - round(x)) > 1e-6 else str(int(round(x)))


def bad_ranges(samples: list[dict], key: str = "score", threshold: float = THRESHOLD,
               clip_len: float | None = None) -> list[dict]:
    """Consecutive low-scoring samples merged into [start, end] ranges with their defect words."""
    out: list[dict] = []
    for s in samples:
        v = s.get(key)
        if v is None or v >= threshold:
            continue
        t = s["t"] if clip_len is None else min(clip_len, s["t"])
        if out and t - out[-1]["end"] <= COVER + 1e-6:
            out[-1]["end"] = t
            out[-1]["samples"].append(s)
        else:
            out.append({"start": t, "end": t, "samples": [s]})
    return out


def describe_range(r: dict) -> str:
    defects = [s.get("defect") for s in r["samples"] if s.get("defect")]
    where = next((s.get("where") for s in r["samples"] if s.get("where")), "")
    what = _DEFECT_PHRASE.get(defects[0], defects[0]) if defects else "商品外观变化"
    place = f"{where}" if where else ""
    when = f"第 {_fmt(r['start'])} 秒" if r["end"] - r["start"] < 1e-6 else f"第 {_fmt(r['start'])}–{_fmt(r['end'])} 秒"
    return f"{when}{place}{what}"


def _best_frame(samples: list[dict], a: float, b: float, key: str) -> float:
    covered = [s for s in samples if a - 1e-6 <= s["t"] <= b + 1e-6 and s.get(key) is not None]
    if not covered:
        return round(a + (b - a) / 2, 2)
    mid = a + (b - a) / 2
    best = max(covered, key=lambda s: (s[key], -abs(s["t"] - mid)))
    return best["t"]


def select_window(
    fidelity: dict | None,
    need: float,
    *,
    clip_len: float | None = None,
    max_start: float | None = None,
    pin_end: bool = False,
    override_start: float | None = None,
    base_slow: float = 1.0,
    tail_pad: float = 0.0,
    key: str = "score",
    threshold: float = THRESHOLD,
) -> Window:
    """Choose the source window for a shot that needs `need` seconds on the timeline.

    fidelity: the dict produced by video_qc.measure_fidelity (samples / motion / glitches / duration).
    max_start: hook recipes must keep their opening action (splash hooks 0.2 s, other hooks 0.5 s).
    pin_end: the clip was generated towards a last frame that the next shot continues from.
    override_start: the merchant dragged the window by hand.
    base_slow: an existing slow-motion factor (e.g. pour shots); the window then never adds its own.
    tail_pad: seconds the renderer may fill by holding the last frame (the transition overlap), as it does today.
    key: "score" (smoothed) or "raw".
    """
    clip_len = clip_len if clip_len is not None else (fidelity or {}).get("duration")
    samples = (fidelity or {}).get("samples") or []
    if not samples or not clip_len:
        return Window(0.0, base_slow, round(need / base_slow, 3), None, 1.0, None, False, None, "", round(need / 2, 2))
    motion = fidelity.get("motion") or []
    glitches = fidelity.get("glitches") or []
    slows = (base_slow,) if base_slow > 1.01 else SLOWS
    default_span = need / slows[0]
    usable = clip_len + max(0.0, tail_pad)
    base_energy = _energy(motion, 0.0, min(default_span, clip_len))

    def candidate(a: float, slow: float) -> tuple | None:
        span = need / slow
        if a < -1e-6 or a + span > usable + 1e-6:
            return None
        end = min(a + span, clip_len)  # anything past the clip is the held last frame
        fmin = _fmin(samples, a, end, key)
        glitch = _has_glitch(glitches, a, end)
        ratio = 1.0 if base_energy <= 1e-6 else _energy(motion, a, end) / base_energy
        good = fmin >= threshold and not glitch
        # Passing windows first; then no extra slow-down; then keep the action; then the cleanest; then earliest.
        rank = (good, -slow, ratio >= MIN_MOTION_RATIO, fmin, -a)
        return rank, a, slow, span, fmin, ratio, good

    default = candidate(0.0, slows[0])
    default_ok = default[6] if default else False

    cands = []
    if default_ok and override_start is None and not pin_end:
        cands = [default]  # the approved first frame already holds: never move a passing clip
    elif override_start is not None:
        for slow in slows:
            span = need / slow
            a = min(max(0.0, override_start), max(0.0, usable - span))
            c = candidate(round(a, 3), slow)
            if c:
                cands.append(c)
                break
    else:
        for slow in slows:
            span = need / slow
            last = usable - span
            if last < -1e-6:
                continue
            if pin_end:
                starts = [max(0.0, last)]
            else:
                hi = last if max_start is None else min(last, max_start)
                starts = [round(i * STEP, 3) for i in range(int(hi / STEP + 1e-6) + 1)] if hi >= 0 else []
                if hi > 0 and (not starts or starts[-1] < hi - 1e-6):
                    starts.append(round(hi, 3))
            cands += [c for a in starts if (c := candidate(a, slow))]

    if not cands:
        return Window(0.0, slows[0], round(default_span, 3), None, 1.0, False, False, default_ok,
                      f"视频只有 {_fmt(clip_len)} 秒，放不下这一镜需要的 {_fmt(need - tail_pad)} 秒，建议重拍",
                      round(min(clip_len, need) / 2, 2))
    rank, a, slow, span, fmin, ratio, good = max(cands, key=lambda c: c[0])
    moved = a > 1e-6 or slow > slows[0] + 1e-6
    ranges = bad_ranges(samples, key, threshold, clip_len)
    if good and not moved:
        reason = "逐帧核对通过，商品全程一致"
    elif good and pin_end and not ranges:
        reason = f"逐帧核对通过；为衔接下一镜，使用 {_fmt(a)}–{_fmt(min(a + span, clip_len))} 秒"
    elif good:
        avoided = [r for r in ranges if r["end"] + COVER <= a + 1e-6 or r["start"] - COVER >= a + span - 1e-6]
        end = min(a + span, clip_len)
        slow_note = f"并慢放 {slow:.2f} 倍" if slow > slows[0] + 1e-6 else ""
        if avoided:
            reason = f"已避开{'、'.join(describe_range(r) for r in avoided[:2])}，改用 {_fmt(a)}–{_fmt(end)} 秒{slow_note}，无需重拍"
        elif any(g < a or g >= a + span for g in glitches):
            reason = f"已避开闪帧，改用 {_fmt(a)}–{_fmt(end)} 秒{slow_note}，无需重拍"
        else:
            reason = f"改用 {_fmt(a)}–{_fmt(end)} 秒{slow_note}，保留完整动作"
    else:
        inside = _covered(samples, a, a + span)
        hit = [r for r in ranges if any(s in r["samples"] for s in inside)]
        if hit:
            reason = "、".join(describe_range(r) for r in hit[:2]) + "，任何一段都避不开，建议重拍"
        elif _has_glitch(glitches, a, a + span):
            reason = "画面有闪帧或跳帧，任何一段都避不开，建议重拍"
        else:
            reason = "保真片段不够长，建议重拍"
    return Window(round(a, 3), round(slow, 3), round(span, 3), round(fmin, 2), round(ratio, 3), good, moved,
                  default_ok, reason, _best_frame(samples, a, a + span, key))


def shot_constraints(recipe, *, last_frame: bool) -> dict:
    """Window constraints implied by the shot recipe and how the clip was generated."""
    from . import shot_recipes

    if last_frame:
        return {"pin_end": True}
    if recipe and recipe.id in shot_recipes.DRINK_HOOKS:
        return {"max_start": SPLASH_MAX_START}
    if recipe and recipe.hook:
        return {"max_start": HOOK_MAX_START}
    return {}
