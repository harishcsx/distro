#!/usr/bin/env python
"""Write a .env with fresh random secrets for docker compose (never committed).

Keeps any Kaggle credentials already in .env. Usage: python scripts/gen_env.py [--force]
"""

from __future__ import annotations

import argparse
import os
import secrets
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SECRET_KEYS = [
    "POSTGRES_PASSWORD", "ADMIN_PASSWORD", "AGGREGATOR_JWT_SECRET",
    "HOSPITAL_A_JWT_SECRET", "HOSPITAL_B_JWT_SECRET", "HOSPITAL_C_JWT_SECRET", "RESEARCH_JWT_SECRET",
]
API_KEYS = ["HOSPITAL_A_KEY", "HOSPITAL_B_KEY", "HOSPITAL_C_KEY", "RESEARCH_KEY"]


def parse(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if path.exists():
        for line in path.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                out[k.strip()] = v.split("#", 1)[0].strip()
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="rotate secrets that are already set")
    args = ap.parse_args()
    env_path = ROOT / ".env"
    values = {**parse(ROOT / ".env.example"), **parse(env_path)}
    for k in SECRET_KEYS:
        if args.force or not values.get(k):
            values[k] = secrets.token_urlsafe(32)
    for k in API_KEYS:
        if args.force or not values.get(k):
            values[k] = "rfk_" + secrets.token_urlsafe(24)
    env_path.write_text("".join(f"{k}={v}\n" for k, v in values.items()))
    os.chmod(env_path, 0o600)
    print(f"wrote {env_path} ({len(values)} keys). Admin password is in that file; it is not printed.")


if __name__ == "__main__":
    main()
