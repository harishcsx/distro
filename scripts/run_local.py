#!/usr/bin/env python
"""Run the whole RadioFed network as local processes (no Docker needed).

Each node gets its own data directory, state directory, database, JWT secret,
API key and port, exactly like the containers in infra/docker-compose.yml.

    python scripts/run_local.py            # aggregator :8000, nodes :8001-8004
    python scripts/run_local.py --image-size 128 --threads 1
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NODES = [
    ("hospital-a", "hospital", "Hospital A", 8001),
    ("hospital-b", "hospital", "Hospital B", 8002),
    ("hospital-c", "hospital", "Hospital C", 8003),
    ("research-institute", "research", "Research Institute", 8004),
]


def secrets_file(path: Path) -> dict:
    if path.exists():
        return json.loads(path.read_text())
    data = {"aggregator_jwt": secrets.token_urlsafe(32)}
    for nid, *_ in NODES:
        data[f"{nid}_key"] = "rfk_" + secrets.token_urlsafe(24)
        data[f"{nid}_jwt"] = secrets.token_urlsafe(32)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2))
    os.chmod(path, 0o600)
    return data


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", default="runs/local")
    ap.add_argument("--data", default="data/nodes")
    ap.add_argument("--image-size", type=int, default=224)
    ap.add_argument("--threads", type=int, default=1)
    ap.add_argument("--worklist", type=int, default=30)
    args = ap.parse_args()
    runs = ROOT / args.runs
    sec = secrets_file(runs / "secrets.json")
    py = sys.executable
    common = {**os.environ, "PYTHONPATH": str(ROOT), "PYTHONUNBUFFERED": "1"}
    procs = []
    agg_env = {
        **common,
        "RADIOFED_DATA_DIR": str(runs / "aggregator"),
        "RADIOFED_JWT_SECRET": sec["aggregator_jwt"],
        "RADIOFED_NODE_KEYS": ",".join(f"{n}={sec[f'{n}_key']}" for n, *_ in NODES),
        "RADIOFED_FL_ADDRESS": "0.0.0.0:8080",
        "RADIOFED_FL_PUBLIC_ADDRESS": "127.0.0.1:8080",
        "RADIOFED_ARTIFACTS_DIR": str(ROOT / "artifacts"),
    }
    (runs / "logs").mkdir(parents=True, exist_ok=True)
    procs.append(subprocess.Popen(
        [py, "-m", "uvicorn", "services.aggregator.app.main:app", "--port", "8000", "--host", "127.0.0.1"],
        env=agg_env, cwd=ROOT, stdout=open(runs / "logs" / "aggregator.log", "a"), stderr=subprocess.STDOUT))
    time.sleep(4)
    for nid, kind, name, port in NODES:
        env = {
            **common,
            "RADIOFED_NODE_ID": nid,
            "RADIOFED_NODE_KIND": kind,
            "RADIOFED_DISPLAY_NAME": name,
            "RADIOFED_DATA_DIR": str(ROOT / args.data / nid),
            "RADIOFED_STATE_DIR": str(runs / nid),
            "RADIOFED_JWT_SECRET": sec[f"{nid}_jwt"],
            "RADIOFED_NODE_API_KEY": sec[f"{nid}_key"],
            "RADIOFED_AGGREGATOR_URL": "http://127.0.0.1:8000",
            "RADIOFED_IMAGE_SIZE": str(args.image_size),
            "RADIOFED_TORCH_THREADS": str(args.threads),
            "RADIOFED_WORKLIST_SIZE": str(args.worklist),
        }
        procs.append(subprocess.Popen(
            [py, "-m", "uvicorn", "services.node.app.main:app", "--port", str(port), "--host", "127.0.0.1"],
            env=env, cwd=ROOT, stdout=open(runs / "logs" / f"{nid}.log", "a"), stderr=subprocess.STDOUT))
    print("RadioFed running: aggregator http://127.0.0.1:8000, nodes :8001-8004. Logs in", runs / "logs")

    def shutdown(*_):
        for p in procs:
            p.terminate()
        sys.exit(0)

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    while True:
        for p in procs:
            if p.poll() is not None:
                print("process exited:", p.args, "code", p.returncode)
                shutdown()
        time.sleep(2)


if __name__ == "__main__":
    main()
