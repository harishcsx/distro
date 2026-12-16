#!/usr/bin/env python
"""Federated vs centralised baseline, per class and per site, on a live network.

Every number is computed inside the node that owns the data (research node:
global test set; each hospital: its own validation set) by node jobs, and only
scalar metrics come back. Writes docs/results/RESULTS.md and results.json.

    python scripts/report_results.py [--federated s5-r4]
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
SITES = [("hospital-a", 8001, "admin.a"), ("hospital-b", 8002, "admin.b"), ("hospital-c", 8003, "admin.c"),
         ("research-institute", 8004, "researcher")]


def client(port: int, user: str, pw: str) -> httpx.Client:
    c = httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=120)
    c.headers["Authorization"] = "Bearer " + c.post("/api/auth/login", json={"username": user, "password": pw}).json()["access_token"]
    return c


def run_job(c: httpx.Client, kind: str, version: str, timeout_s: int = 900) -> dict:
    r = c.post("/api/jobs", json={"kind": kind, "version": version})
    r.raise_for_status()
    jid = r.json()["job_id"]
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        j = c.get(f"/api/jobs/{jid}").json()
        if j["status"] in ("done", "failed"):
            if j["status"] == "failed":
                raise RuntimeError(f"{kind} {version} failed: {j['error']}")
            return j["result"]
        time.sleep(3)
    raise TimeoutError(f"{kind} {version}")


def fmt(v) -> str:
    return "n/a" if v is None else f"{v:.3f}"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--baseline", default="baseline")
    ap.add_argument("--federated", default=None, help="registry version; default = production")
    ap.add_argument("--image-size", type=int, default=128, help="the nodes' RADIOFED_IMAGE_SIZE, for the report")
    ap.add_argument("--password", default="demo-pass")
    ap.add_argument("--admin-password", default="admin-demo-pass")
    args = ap.parse_args()
    agg = client(8000, "admin", args.admin_password)
    reg = agg.get("/api/registry").json()
    fed = args.federated or next(v["id"] for v in reg if v["status"] == "production")
    fed_meta = next(v for v in reg if v["id"] == fed)
    versions = [args.baseline, fed]
    print("comparing", versions)

    research = client(8004, "researcher", args.password)
    global_test = {v: run_job(research, "global_test", v) for v in versions}
    per_site: dict[str, dict] = {}
    for node, port, user in SITES:
        c = client(port, user, args.password)
        per_site[node] = {v: run_job(c, "local_eval", v) for v in versions}
        print(node, {v: round(per_site[node][v]["mean_auroc"] or 0, 3) for v in versions})

    synthetic = (ROOT / "data/raw/synthetic/SYNTHETIC_DATASET.json").exists() and not (ROOT / "data/raw/nih/.complete").exists()
    out = {"baseline": args.baseline, "federated": fed, "federated_meta": {k: fed_meta.get(k) for k in
           ("strategy", "participants", "excluded", "session_id", "round")},
           "synthetic_data": synthetic, "global_test": global_test, "per_site": per_site}
    res_dir = ROOT / "docs/results"
    res_dir.mkdir(parents=True, exist_ok=True)
    (res_dir / "results.json").write_text(json.dumps(out, indent=2))

    b, f = global_test[args.baseline], global_test[fed]
    lines = ["# Results: federated vs centralised baseline", ""]
    if synthetic:
        lines += ["> **SYNTHETIC DATA.** These numbers come from the generated stand-in dataset, whose findings are "
                  "painted-on patterns that are far easier than real radiographs. They prove the pipeline works end to "
                  "end; they say nothing about clinical accuracy. Re-run `scripts/report_results.py` after loading NIH "
                  "ChestX-ray14.", ""]
    lines += [f"Federated model: `{fed}` (strategy {fed_meta.get('strategy')}, excluded nodes: "
              f"{', '.join(fed_meta.get('excluded') or []) or 'none'}). Baseline: `{args.baseline}`, trained centrally on "
              "the pooled hospital training sets (comparison only; pooling is what federated learning avoids). "
              f"All evaluations at {args.image_size} px on CPU.", "",
              "## Global held-out test set (research node, patients never used in training)", "",
              f"n = {f['n']} images. Calibrated with each version's own temperature; thresholds from validation.", "",
              "| Metric | Centralised baseline | Federated |", "|---|---|---|",
              f"| Mean AUROC | {fmt(b['mean_auroc'])} | {fmt(f['mean_auroc'])} |",
              f"| Mean AUPRC | {fmt(b['mean_auprc'])} | {fmt(f['mean_auprc'])} |",
              f"| ECE | {fmt(b['ece'])} | {fmt(f['ece'])} |", "",
              "### Per class (AUROC)", "", "| Finding | Baseline | Federated | Δ |", "|---|---|---|---|"]
    for lab, bv in b["per_class_auroc"].items():
        fv = f["per_class_auroc"].get(lab)
        d = "n/a" if bv is None or fv is None else f"{fv - bv:+.3f}"
        lines.append(f"| {lab} | {fmt(bv)} | {fmt(fv)} | {d} |")
    lines += ["", "## Per site (each node's own validation data and scanner effects)", "",
              "| Site | n | Baseline mean AUROC | Federated mean AUROC |", "|---|---|---|---|"]
    for node, r in per_site.items():
        lines.append(f"| {node} | {r[fed]['n']} | {fmt(r[args.baseline]['mean_auroc'])} | {fmt(r[fed]['mean_auroc'])} |")
    lines += ["", "Classes with no positives in a split show n/a. Small sites have few positives per class, so their "
              "per-class numbers are noisy; see `results.json` for the full breakdown.", ""]
    (res_dir / "RESULTS.md").write_text("\n".join(lines))
    print("\n".join(lines))


if __name__ == "__main__":
    main()
