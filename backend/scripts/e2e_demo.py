"""End-to-end run against a running backend: demo product -> autopilot -> export MP4.

Usage (backend must be running on :8765):
    .venv/Scripts/python scripts/e2e_demo.py [--base http://127.0.0.1:8765]

All providers must be mocked unless --allow-paid is passed explicitly.
"""
import argparse
import sys
import time

import httpx


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8765")
    ap.add_argument("--timeout", type=int, default=1800)
    ap.add_argument("--allow-paid", action="store_true", help="允许脚本调用真实模型，可能产生费用")
    args = ap.parse_args()
    c = httpx.Client(base_url=args.base, timeout=120)

    providers = c.get("/api/system/providers").raise_for_status().json()
    if not args.allow_paid and any(
        providers.get(slot, {}).get("is_mock") is not True for slot in ("video", "llm", "image", "tts")
    ):
        sys.exit("检测到真实模型，已在创建项目之前退出。请将模型全部切换为 Mock，或明确传入 --allow-paid。")
    print("providers:", providers)
    pid = c.post("/api/projects/demo").json()["id"]
    print("project:", pid)
    c.post(f"/api/projects/{pid}/autopilot").raise_for_status()

    t0, last = time.time(), None
    while True:
        d = c.get(f"/api/projects/{pid}").json()
        ap_state = d["project"]["autopilot"] or {}
        msg = (ap_state.get("step"), ap_state.get("message"), ap_state.get("error"))
        if msg != last:
            print(f"[{time.time() - t0:6.1f}s] step {msg[0]}: {msg[2] or msg[1]}")
            last = msg
        if not ap_state.get("running"):
            break
        if time.time() - t0 > args.timeout:
            sys.exit("timeout")
        time.sleep(2)
    if ap_state.get("error"):
        sys.exit(f"autopilot failed: {ap_state['error']}")

    checklist = c.get(f"/api/projects/{pid}/checklist").json()
    for it in checklist["items"]:
        print(("  OK " if it["ok"] else "  -- ") + it["label"], it["detail"])
    r = c.post(f"/api/projects/{pid}/export", json={"confirmations": {"appearance": True}})
    if r.status_code >= 400:
        sys.exit(f"export refused: {r.text}")
    jid = r.json()["job_id"]
    while True:
        e = c.get(f"/api/exports/{jid}").json()
        if e["status"] in ("succeeded", "failed"):
            break
        time.sleep(2)
    print("export:", e)
    print("stats:", c.get(f"/api/projects/{pid}").json()["stats"])
    if e["status"] != "succeeded":
        sys.exit(1)
    print(f"download: {args.base}/api/exports/{jid}/download")


if __name__ == "__main__":
    main()
