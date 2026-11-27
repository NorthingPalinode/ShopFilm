"""End-to-end run against a running backend: demo product -> autopilot -> export MP4.

Usage (backend must be running on :8765):
    .venv/Scripts/python scripts/e2e_demo.py [--base http://127.0.0.1:8765]

With real providers configured in .env this produces the first real 20s film (design doc §11, 11/29 milestone).
"""
import argparse
import sys
import time

import httpx


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8765")
    ap.add_argument("--timeout", type=int, default=1800)
    args = ap.parse_args()
    c = httpx.Client(base_url=args.base, timeout=120)

    print("providers:", c.get("/api/system/providers").json())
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
