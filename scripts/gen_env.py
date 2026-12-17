#!/usr/bin/env python
"""Create or update .env from .env.example, filling every secret with a random value.

    python scripts/gen_env.py           # fill blanks, keep everything already set
    python scripts/gen_env.py --force   # also rotate secrets that are already set

The values you supply (Kaggle username/key, database URLs) are never generated
or changed. Secrets are not printed; read them in .env (file mode 600).
"""

from __future__ import annotations

import argparse
import os
import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from envfile import ROOT, read_env  # noqa: E402

PASSWORDS = ["ADMIN_PASSWORD", "POSTGRES_PASSWORD"]
JWT_SECRETS = ["AGGREGATOR_JWT_SECRET", "HOSPITAL_A_JWT_SECRET", "HOSPITAL_B_JWT_SECRET",
               "HOSPITAL_C_JWT_SECRET", "RESEARCH_JWT_SECRET"]
API_KEYS = ["HOSPITAL_A_KEY", "HOSPITAL_B_KEY", "HOSPITAL_C_KEY", "RESEARCH_KEY"]
USER_SUPPLIED = ["KAGGLE_USERNAME", "KAGGLE_KEY", "AGGREGATOR_DATABASE_URL"]


def generated(key: str) -> str:
    if key in API_KEYS:
        return "rfk_" + secrets.token_urlsafe(24)
    if key in PASSWORDS:
        return secrets.token_urlsafe(18)  # URL-safe, so it also works inside a Postgres URL
    return secrets.token_urlsafe(32)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="rotate secrets that are already set")
    args = ap.parse_args()
    template = ROOT / ".env.example"
    env_path = ROOT / ".env"
    current = read_env(env_path)
    defaults = read_env(template)

    out_lines: list[str] = []
    seen: set[str] = set()
    for line in template.read_text().splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            out_lines.append(line)
            continue
        key = stripped.split("=", 1)[0].strip()
        seen.add(key)
        value = current.get(key, "")
        if key in PASSWORDS + JWT_SECRETS + API_KEYS:
            if args.force or not value:
                value = generated(key)
        elif not value and key not in current:
            value = defaults.get(key, "")
        out_lines.append(f"{key}={value}")
    extra = {k: v for k, v in current.items() if k not in seen}
    if extra:
        out_lines += ["", "# ---------------------------------------------------------------- other"]
        out_lines += [f"{k}={v}" for k, v in extra.items()]

    env_path.write_text("\n".join(out_lines) + "\n")
    os.chmod(env_path, 0o600)
    final = read_env(env_path)
    print(f"wrote {env_path}: secrets filled (not printed; see the file).")
    missing = [k for k in USER_SUPPLIED if not final.get(k)]
    if missing:
        print("still blank (fill these in yourself, or leave blank for the defaults):")
        for k in missing:
            print(f"  {k}")


if __name__ == "__main__":
    main()
