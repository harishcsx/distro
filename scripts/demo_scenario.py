#!/usr/bin/env python
"""Scripted end-to-end scenario against a running network (local or Docker).

1. Clean federated training (FedAvg) and promote the result.
2. Poisoning attack on one hospital: watch it get flagged, quarantine it,
   and check the global metric recovers.

    python scripts/demo_scenario.py --base http://127.0.0.1:8000
"""

from __future__ import annotations

import argparse
import json
import time

import httpx


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--password", default="admin-demo-pass")
    ap.add_argument("--steps", type=int, default=10)
    ap.add_argument("--target", default="hospital-c")
    args = ap.parse_args()
    c = httpx.Client(base_url=args.base, timeout=60)
    tok = c.post("/api/auth/login", json={"username": "admin", "password": args.password}).json()["access_token"]
    c.headers["Authorization"] = f"Bearer {tok}"

    def wait_done(sid: int, on_round=None) -> None:
        seen = set()
        while True:
            st = c.get("/api/training/status").json()
            s = st["session"]
            rows = c.get(f"/api/training/rounds?session_id={sid}").json()
            for r in rows:
                key = (r["round"], r["node_id"])
                if r["eval"] and key not in seen:
                    seen.add(key)
                    if on_round:
                        on_round(r, rows)
            if not st["active"]:
                print("session", sid, s["status"], s["error"])
                return
            time.sleep(3)

    def version_metric(sid: int) -> list[tuple[str, float | None, list[str]]]:
        out = []
        for v in sorted(c.get("/api/registry").json(), key=lambda v: v["created_at"]):
            if v["session_id"] == sid:
                out.append((v["id"], v["metrics"].get("mean_auroc"), v["excluded"]))
        return out

    print("== 1. clean training")
    sid = c.post("/api/training/start", json={"strategy": "fedavg", "rounds": 3, "max_steps": args.steps, "min_clients": 4}).json()["session_id"]
    wait_done(sid)
    clean = version_metric(sid)
    for v in clean:
        print("  ", v)
    best = clean[-1][0]
    c.post(f"/api/registry/{best}/promote")
    print("promoted", best)

    print(f"== 2. label-flip attack on {args.target}")
    for n in c.get("/api/nodes").json():
        if n["quarantined"]:
            c.post(f"/api/nodes/{n['id']}/release")
    sid2 = c.post("/api/training/start", json={"strategy": "fedavg", "rounds": 4, "max_steps": args.steps, "min_clients": 4,
                                               "attack_target": args.target, "attack_type": "label_flip"}).json()["session_id"]
    state = {"quarantined": False}

    def on_round(r, rows):
        if r["node_id"] == args.target:
            print(f"  round {r['round']} {args.target}: flagged={r['flagged']} score={r['anomaly'].get('anomaly_score'):.1f} "
                  f"reasons={r['anomaly'].get('reasons')}")
            if r["flagged"] and not state["quarantined"]:
                c.post(f"/api/nodes/{args.target}/quarantine", json={"reason": "scripted demo: flagged by anomaly scoring"})
                state["quarantined"] = True
                print(f"  -> quarantined {args.target}")

    wait_done(sid2, on_round)
    attacked = version_metric(sid2)
    for v in attacked:
        print("  ", v)
    result = {
        "clean_final_auroc": clean[-1][1],
        "attack_round1_auroc": attacked[0][1] if attacked else None,
        "attack_final_auroc": attacked[-1][1] if attacked else None,
        "quarantined": state["quarantined"],
    }
    print(json.dumps(result, indent=2))
    c.post(f"/api/nodes/{args.target}/release")


if __name__ == "__main__":
    main()
