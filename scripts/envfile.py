"""Load the repo's .env into os.environ for the local (non-Docker) scripts.

Docker Compose reads .env itself; scripts run on the host need this. Values
already set in the environment win, so `KAGGLE_KEY=... python ...` still works.
"""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read_env(path: Path = ROOT / ".env") -> dict[str, str]:
    out: dict[str, str] = {}
    if not path.exists():
        return out
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if value[:1] in "\"'" and value[-1:] == value[:1]:
            value = value[1:-1]
        elif " #" in value:
            value = value.split(" #", 1)[0].strip()
        out[key.strip()] = value
    return out


def load_env(path: Path = ROOT / ".env") -> None:
    for key, value in read_env(path).items():
        if value and not os.environ.get(key):
            os.environ[key] = value
