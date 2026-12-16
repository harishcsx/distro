#!/usr/bin/env python
"""Centralised baseline: DenseNet-121 trained on the POOLED training sets.

For comparison only (it is exactly what federated learning avoids doing). It
reads every node's train manifest, fits temperature + thresholds on the
research validation slice, reports on the global test set and writes
artifacts/baseline/{model.pt,metrics.json}; the aggregator imports it into the
registry as version `baseline` at startup.

    python scripts/train_baseline.py --max-minutes 10 --image-size 128
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402
import torch  # noqa: E402
from torch.utils.data import ConcatDataset, DataLoader  # noqa: E402

from ml.data.dataset import ChestXrayDataset  # noqa: E402
from ml.data.partition import CLIENT_NODES, RESEARCH, load_manifest  # noqa: E402
from ml.labels import LABELS  # noqa: E402
from ml.models.calibration import choose_thresholds, fit_temperature, sigmoid  # noqa: E402
from ml.models.densenet import build_model  # noqa: E402
from ml.models.metrics import compute_metrics  # noqa: E402
from ml.models.train import TrainConfig, pos_weights, predict, train_local  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--nodes", default="data/nodes")
    ap.add_argument("--out", default="artifacts/baseline")
    ap.add_argument("--image-size", type=int, default=224)
    ap.add_argument("--epochs", type=int, default=1)
    ap.add_argument("--max-steps", type=int, default=0)
    ap.add_argument("--max-minutes", type=float, default=20)
    ap.add_argument("--batch-size", type=int, default=16)
    ap.add_argument("--lr", type=float, default=1e-4)
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--loss", default="bce", choices=["bce", "focal"])
    args = ap.parse_args()
    torch.set_num_threads(args.threads)
    torch.manual_seed(0)
    nodes = ROOT / args.nodes

    parts = []
    for node in CLIENT_NODES:
        df = load_manifest(nodes / node, "train")
        parts.append(ChestXrayDataset.for_node(nodes / node, df, image_size=args.image_size, augment=True))
    pooled = ConcatDataset(parts)
    labels = pd.concat([p.df[LABELS] for p in parts]).values
    print(f"Pooled training images: {len(pooled)}")
    model = build_model(pretrained=True)
    cfg = TrainConfig(epochs=args.epochs, lr=args.lr, batch_size=args.batch_size, loss=args.loss,
                      max_steps=args.max_steps or None, max_seconds=args.max_minutes * 60)
    t0 = time.time()
    stats = train_local(model, DataLoader(pooled, batch_size=args.batch_size, shuffle=True), cfg, pos_weights(labels))
    print("train:", stats)

    rdir = nodes / RESEARCH
    val = ChestXrayDataset.for_node(rdir, load_manifest(rdir, "val"), image_size=args.image_size)
    v = predict(model, DataLoader(val, batch_size=32))
    temp = fit_temperature(v["logits"], v["y"])
    thr = choose_thresholds(v["y"], sigmoid(v["logits"] / temp))
    test = ChestXrayDataset(load_manifest(rdir, "global_test"), image_size=args.image_size)
    t = predict(model, DataLoader(test, batch_size=32))
    test_metrics = compute_metrics(t["y"], sigmoid(t["logits"] / temp), thr)
    val_metrics = compute_metrics(v["y"], sigmoid(v["logits"] / temp), thr)
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)
    torch.save(model.state_dict(), out / "model.pt")
    meta = {
        "metrics": {
            "mean_auroc": val_metrics["mean_auroc"],
            "research_val_auroc": val_metrics["mean_auroc"],
            "per_class_auroc": {k: v["auroc"] for k, v in val_metrics["per_class"].items()},
            "global_test": {"n": test_metrics["n"], "mean_auroc": test_metrics["mean_auroc"],
                            "mean_auprc": test_metrics["mean_auprc"], "ece": test_metrics["ece"],
                            "per_class_auroc": {k: v["auroc"] for k, v in test_metrics["per_class"].items()}},
        },
        "calibration": {"temperature": temp, "thresholds": thr, "source": "research-institute validation slice"},
        "train": {**stats, "images": len(pooled), "image_size": args.image_size, "wall_seconds": time.time() - t0},
        "warning": "Centralised pooling is for comparison only.",
    }
    (out / "metrics.json").write_text(json.dumps(meta, indent=2))
    print(f"Baseline: research-val mean AUROC {val_metrics['mean_auroc']:.3f}, "
          f"global-test mean AUROC {test_metrics['mean_auroc']:.3f}, ECE {test_metrics['ece']:.3f}, T={temp:.2f}")


if __name__ == "__main__":
    main()
