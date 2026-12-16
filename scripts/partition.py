#!/usr/bin/env python
"""Patient-level split + non-IID partition into one data volume per node.

    python scripts/partition.py --raw data/raw --out data/nodes --alpha 0.5
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ml.data.adapters import ADAPTERS  # noqa: E402
from ml.data.partition import PartitionConfig, partition  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default="data/raw")
    ap.add_argument("--out", default="data/nodes")
    ap.add_argument("--adapter", default="nih", choices=list(ADAPTERS))
    ap.add_argument("--alpha", type=float, default=0.5)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()
    raw = Path(args.raw)
    root = raw / "nih" if (raw / "nih" / ".complete").exists() else raw / "synthetic"
    if not root.exists():
        root = raw
    df = ADAPTERS[args.adapter](root).load()
    print(f"Loaded {len(df)} images / {df['patient_id'].nunique()} patients from {root}")
    summary = partition(df, Path(args.out), PartitionConfig(alpha=args.alpha, seed=args.seed))
    for node, splits in summary["nodes"].items():
        print(node, {k: v["images"] for k, v in splits.items()})
    bbox = next(root.rglob("BBox_List_2017.csv"), None)
    if bbox is not None:  # bounding boxes go to the research node only (XAI sanity checks)
        dst = Path(args.out) / "research-institute" / "manifests" / "bbox.csv"
        dst.write_text(bbox.read_text())
    print(json.dumps({"out": args.out}))


if __name__ == "__main__":
    main()
