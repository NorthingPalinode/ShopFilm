"""Score the fidelity evaluation against human labels (docs/FIDELITY-WINDOW.md §8).

Run:
  PYTHONIOENCODING=utf-8 backend/.venv/Scripts/python backend/scripts/score_fidelity.py labels.json [results.json]
results.json defaults to backend/storage/eval/fidelity/results.json.
"""
from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path

DEFAULT_RESULTS = Path(__file__).resolve().parents[1] / "storage" / "eval" / "fidelity" / "results.json"


def overlaps(a0: float, a1: float, b0: float, b1: float, margin: float = 0.0) -> bool:
    return a0 < b1 + margin and b0 - margin < a1


def first_bad(fid: dict, key: str = "raw") -> float | None:
    return next((s["t"] for s in fid["samples"] if s.get(key) is not None and s[key] < 7), None)


def main() -> None:
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    labels = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    results = json.loads(Path(sys.argv[2] if len(sys.argv) > 2 else DEFAULT_RESULTS).read_text(encoding="utf-8"))

    rows = [(r, labels[t]) for t, r in results.items() if t in labels and r.get("fidelity")]
    if not rows:
        sys.exit("没有同时有标注和测量结果的片段")

    agree = 0
    onset_err: list[float] = []
    rescued, false_rescue, false_alarm = [], [], []
    old_cm = {"tp": 0, "fp": 0, "fn": 0, "tn": 0}
    new_cm = {"tp": 0, "fp": 0, "fn": 0, "tn": 0}
    by_verdict = {"ok": 0, "partial": 0, "bad": 0}
    for r, lab in rows:
        fid, w = r["fidelity"], r["window"]
        v = lab["verdict"]
        by_verdict[v] = by_verdict.get(v, 0) + 1
        ai_problem = first_bad(fid) is not None
        human_problem = v != "ok"
        agree += ai_problem == human_problem
        if v == "partial" and ai_problem and lab.get("bad_start") is not None:
            onset_err.append(abs(first_bad(fid) - lab["bad_start"]))

        # Does the chosen window really avoid what the human saw?
        end = min(w["start"] + w["span"], fid["duration"])
        if v == "ok":
            window_clean = True
        elif v == "partial":
            window_clean = not overlaps(w["start"], end, lab["bad_start"], lab["bad_end"], margin=0.1)
        else:
            window_clean = False
        if w["ok"] and not window_clean:
            false_rescue.append(r["task_id"])
        if w["ok"] and window_clean and (r.get("old_passed") is False or w.get("default_ok") is False):
            rescued.append(r["task_id"])
        if not w["ok"] and v == "ok":
            false_alarm.append(r["task_id"])

        # Retake advice vs. the human: a retake is truly needed when nothing usable remains.
        human_retake = v == "bad" or (v == "partial" and not (w["ok"] and window_clean))
        for cm, advised in ((old_cm, r.get("old_passed") is False), (new_cm, not r.get("new_passed"))):
            if r.get("old_passed") is None and cm is old_cm:
                continue
            key = ("t" if advised == human_retake else "f") + ("p" if advised else "n")
            cm[key] += 1

    def pr(cm: dict) -> str:
        p = cm["tp"] / (cm["tp"] + cm["fp"]) if cm["tp"] + cm["fp"] else 0.0
        rc = cm["tp"] / (cm["tp"] + cm["fn"]) if cm["tp"] + cm["fn"] else 0.0
        return f"建议重拍 {cm['tp'] + cm['fp']} 段（真该重拍 {cm['tp']}，误报 {cm['fp']}，漏报 {cm['fn']}）· 准确率 {p:.0%} · 召回 {rc:.0%}"

    n = len(rows)
    print(f"已标注并测量：{n} 段（可用 {by_verdict['ok']} / 局部可用 {by_verdict['partial']} / 不可用 {by_verdict['bad']}）")
    print(f"曲线与人工「是否有问题」一致率：{agree}/{n} = {agree / n:.0%}")
    if onset_err:
        print(f"问题起点误差中位数：{statistics.median(onset_err):.2f} 秒（{len(onset_err)} 段）")
    print(f"窗口救回：{len(rescued)} 段  {rescued}")
    print(f"误救（窗口说能用、人工不认可）：{len(false_rescue)} 段  {false_rescue}")
    print(f"误报（人工判可用、AI 判重拍）：{len(false_alarm)} 段  {false_alarm}")
    print("旧规则：" + pr(old_cm))
    print("新规则：" + pr(new_cm))
    gate = len(false_rescue) == 0 and len(rescued) >= 3
    print(f"\n进入阶段 1 标准（误救 0 且救回 ≥3）：{'达到' if gate else '未达到'}")


if __name__ == "__main__":
    main()
