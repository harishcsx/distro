#!/usr/bin/env python
"""Fetch NIH ChestX-ray14 via the Kaggle API, or fall back to SYNTHETIC data.

Idempotent: re-running skips work already done. Checks free disk space before
downloading and verifies image counts afterwards.

    python scripts/download_data.py --out data/raw               # real data (needs Kaggle creds)
    python scripts/download_data.py --out data/raw --subset 2000 # keep N images
    python scripts/download_data.py --synthetic --subset 3000    # SYNTHETIC fallback
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ml.data.synthetic import generate  # noqa: E402
from scripts.envfile import load_env  # noqa: E402

NIH_SLUG = "nih-chest-xrays/data"
NIH_IMAGES = 112120
NEEDED_GB = 50


def have_kaggle_creds() -> bool:
    return bool(
        (os.environ.get("KAGGLE_USERNAME") and os.environ.get("KAGGLE_KEY"))
        or (Path.home() / ".kaggle" / "kaggle.json").exists()
    )


def free_gb(path: Path) -> float:
    path.mkdir(parents=True, exist_ok=True)
    return shutil.disk_usage(path).free / 1e9


def download_nih(out: Path, subset: int | None) -> Path:
    nih = out / "nih"
    marker = nih / ".complete"
    if marker.exists():
        print(f"NIH already present at {nih}")
        return nih
    if free_gb(out) < NEEDED_GB:
        raise SystemExit(f"Need ~{NEEDED_GB} GB free at {out}, have {free_gb(out):.1f} GB")
    nih.mkdir(parents=True, exist_ok=True)
    zip_path = nih / "data.zip"
    if not zip_path.exists():
        subprocess.run(
            ["kaggle", "datasets", "download", "-d", NIH_SLUG, "-p", str(nih)], check=True
        )
    with zipfile.ZipFile(zip_path) as zf:
        names = zf.namelist()
        csvs = [n for n in names if n.endswith(".csv")]
        pngs = sorted(n for n in names if n.endswith(".png"))
        if subset:
            pngs = pngs[:subset]
        for n in csvs + pngs:
            target = nih / n
            if not target.exists():
                zf.extract(n, nih)
    count = sum(1 for _ in nih.rglob("*.png"))
    expected = subset or NIH_IMAGES
    if count < expected:
        raise SystemExit(f"Verification failed: {count} images, expected {expected}")
    marker.write_text(json.dumps({"images": count}))
    print(f"NIH ready: {count} images")
    return nih


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/raw")
    ap.add_argument("--subset", type=int, default=None)
    ap.add_argument("--synthetic", action="store_true", help="force SYNTHETIC data")
    ap.add_argument("--size", type=int, default=256)
    args = ap.parse_args()
    load_env()  # KAGGLE_USERNAME / KAGGLE_KEY from .env, if present
    out = Path(args.out)
    if not args.synthetic and have_kaggle_creds():
        try:
            download_nih(out, args.subset)
            return
        except Exception as exc:  # noqa: BLE001
            print(f"Kaggle download failed ({exc}); falling back to SYNTHETIC data")
    else:
        print("No Kaggle credentials found: generating SYNTHETIC data (not medical images)")
    path = generate(out / "synthetic", n_images=args.subset or 3000, size=args.size)
    print(f"SYNTHETIC dataset ready at {path}")


if __name__ == "__main__":
    main()
