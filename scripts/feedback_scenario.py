#!/usr/bin/env python
"""Feedback loop check: doctor sign-offs become local labels for the next round.

A simulated doctor at one hospital reads every study on the worklist and signs
off the reference labels (they stand in for the radiologist's read; the
study-to-label lookup uses that hospital's own files, which only a doctor *at
that hospital* could see). Then one federated round runs and the hospital's
before/after local validation AUROC is printed from /api/admin/feedback-impact.

    python scripts/feedback_scenario.py --node hospital-c --port 8003
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import time
from pathlib import Path

import httpx
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--node", default="hospital-c")
    ap.add_argument("--port", type=int, default=8003)
    ap.add_argument("--agg", default="http://127.0.0.1:8000")
    ap.add_argument("--steps", type=int, default=10)
    ap.add_argument("--password", default="demo-pass")
    ap.add_argument("--admin-password", default="admin-demo-pass")
    args = ap.parse_args()
    letter = args.node[-1]
    node = httpx.Client(base_url=f"http://127.0.0.1:{args.port}", timeout=60)

    def login(c: httpx.Client, user: str, pw: str) -> None:
        tok = c.post("/api/auth/login", json={"username": user, "password": pw}).json()["access_token"]
        c.headers["Authorization"] = f"Bearer {tok}"

    from ml.labels import LABELS

    truth = pd.read_csv(ROOT / "data/nodes" / args.node / "manifests/incoming.csv")
    truth["key"] = truth["image_path"].map(lambda p: Path(p).name)
    truth = truth.set_index("key")
    db = sqlite3.connect(ROOT / "runs/local" / args.node / "node.db")
    paths = {sid: Path(p).name for sid, p in db.execute("select id, image_path from studies")}

    login(node, f"doctor.{letter}", args.password)
    studies = node.get("/api/studies?filter=unread").json()["studies"]
    signed = changed = 0
    for st in studies:
        key = paths.get(st["id"])
        if key not in truth.index:
            continue
        final = [lab for lab in LABELS if int(truth.loc[key, lab]) == 1]
        detail = node.get(f"/api/studies/{st['id']}").json()
        ai_pos = {f["label"] for f in (detail.get("ai") or {}).get("findings", []) if f.get("positive")}
        items = [{"label": lab, "verdict": "disagree" if (lab in ai_pos) != (lab in final) else "agree",
                  "ai_positive": lab in ai_pos} for lab in LABELS if lab in ai_pos or lab in final]
        items = [i if not (i["verdict"] == "disagree" and not i["ai_positive"]) else {**i, "verdict": "added"}
                 for i in items]
        changed += sum(i["verdict"] != "agree" for i in items)
        if items:
            node.post(f"/api/studies/{st['id']}/corrections", json={"items": items})
        r = node.post(f"/api/studies/{st['id']}/signoff",
                      json={"final_findings": final, "impression": ", ".join(final) or "No acute finding."})
        signed += r.status_code == 200
    print(f"doctor.{letter} signed {signed} studies, {changed} AI findings corrected")

    agg = httpx.Client(base_url=args.agg, timeout=60)
    login(agg, "admin", args.admin_password)
    # Start the feedback round from the newest version, so "before" (its last
    # evaluation at this site) and "after" share the same starting weights.
    latest = max(agg.get("/api/registry").json(), key=lambda v: v["created_at"])
    agg.post(f"/api/registry/{latest['id']}/promote")
    print("promoted", latest["id"], "as the starting model")
    sid = agg.post("/api/training/start", json={"strategy": "fedavg", "rounds": 1, "max_steps": args.steps,
                                                "min_clients": 4}).json()["session_id"]
    while agg.get("/api/training/status").json()["active"]:
        time.sleep(3)
    print("session", sid, "done")
    admin = httpx.Client(base_url=f"http://127.0.0.1:{args.port}", timeout=60)
    login(admin, f"admin.{letter}", args.password)
    impact = admin.get("/api/admin/feedback-impact").json()
    series = impact["series"]
    before = [s for s in series if s["session_id"] < sid]
    after = [s for s in series if s["session_id"] == sid]
    result = {
        "node": args.node, "signed": signed, "corrections": changed,
        "before": before[-1] if before else None, "after": after[-1] if after else None,
        "note": "after = one more federated round that included the doctor labels; the gain mixes "
                "the extra round and the new labels (no ablation at this sample size)",
    }
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
