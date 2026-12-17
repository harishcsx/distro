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

from envfile import load_env  # noqa: E402  (scripts/ is on sys.path when run directly)

ROOT = Path(__file__).resolve().parents[1]
NODES = [
    ("hospital-a", "hospital", "Hospital A", 8001),
    ("hospital-b", "hospital", "Hospital B", 8002),
    ("hospital-c", "hospital", "Hospital C", 8003),
    ("research-institute", "research", "Research Institute", 8004),
]
# Optional per-service database URL in .env (e.g. Neon); empty = SQLite file per service.
DB_VARS = {"aggregator": "AGGREGATOR_DATABASE_URL", "hospital-a": "HOSPITAL_A_DATABASE_URL",
           "hospital-b": "HOSPITAL_B_DATABASE_URL", "hospital-c": "HOSPITAL_C_DATABASE_URL",
           "research-institute": "RESEARCH_DATABASE_URL"}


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
    load_env()
    runs = ROOT / args.runs
    sec = secrets_file(runs / "secrets.json")
    py = sys.executable
    common = {**os.environ, "PYTHONPATH": str(ROOT), "PYTHONUNBUFFERED": "1", "MALLOC_ARENA_MAX": "2",
              "FLWR_TELEMETRY_ENABLED": "0"}
    common.pop("RADIOFED_DATABASE_URL", None)  # never let one URL leak into every service
    procs: list[subprocess.Popen] = []
    specs: list[tuple[list[str], dict, Path]] = []
    agg_env = {
        **common,
        "RADIOFED_DATA_DIR": str(runs / "aggregator"),
        "RADIOFED_JWT_SECRET": sec["aggregator_jwt"],
        "RADIOFED_NODE_KEYS": ",".join(f"{n}={sec[f'{n}_key']}" for n, *_ in NODES),
        "RADIOFED_FL_ADDRESS": "0.0.0.0:8080",
        "RADIOFED_FL_PUBLIC_ADDRESS": "127.0.0.1:8080",
        "RADIOFED_ARTIFACTS_DIR": str(ROOT / "artifacts"),
        "RADIOFED_DATABASE_URL": os.environ.get(DB_VARS["aggregator"], ""),
    }
    if os.environ.get("ADMIN_PASSWORD"):
        agg_env["RADIOFED_ADMIN_PASSWORD"] = os.environ["ADMIN_PASSWORD"]
    (runs / "logs").mkdir(parents=True, exist_ok=True)
    def spawn(cmd, env, log):
        return subprocess.Popen(cmd, env=env, cwd=ROOT, stdout=open(log, "a"), stderr=subprocess.STDOUT)

    specs.append(([py, "-m", "uvicorn", "services.aggregator.app.main:app", "--port", "8000", "--host", "127.0.0.1"],
                  agg_env, runs / "logs" / "aggregator.log"))
    procs.append(spawn(*specs[-1]))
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
            "RADIOFED_DATABASE_URL": os.environ.get(DB_VARS[nid], ""),
        }
        specs.append(([py, "-m", "uvicorn", "services.node.app.main:app", "--port", str(port), "--host", "127.0.0.1"],
                      env, runs / "logs" / f"{nid}.log"))
        procs.append(spawn(*specs[-1]))
    print("RadioFed running: aggregator http://127.0.0.1:8000, nodes :8001-8004. Logs in", runs / "logs")

    def shutdown(*_):
        for p in procs:
            p.terminate()
        sys.exit(0)

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    while True:  # restart policy: like docker's "unless-stopped"
        for i, p in enumerate(procs):
            if p.poll() is not None:
                print("process exited, restarting:", p.args[3], "code", p.returncode, flush=True)
                procs[i] = spawn(*specs[i])
        time.sleep(2)


if __name__ == "__main__":
    main()
