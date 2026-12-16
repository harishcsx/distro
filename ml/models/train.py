"""Local training and prediction loops shared by baseline, FL clients and tests."""

from __future__ import annotations

import time
from dataclasses import dataclass

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.utils.data import DataLoader

from ml.labels import NUM_CLASSES


@dataclass
class TrainConfig:
    epochs: int = 1
    lr: float = 1e-4
    batch_size: int = 16
    loss: str = "bce"  # "bce" (weighted) or "focal"
    focal_gamma: float = 2.0
    fedprox_mu: float = 0.0
    max_seconds: float = 20 * 60  # hard wall-time cap per run (overnight safety rail)
    max_steps: int | None = None
    weight_decay: float = 1e-5


def pos_weights(labels: np.ndarray, cap: float = 20.0) -> torch.Tensor:
    pos = labels.sum(0)
    neg = len(labels) - pos
    w = np.where(pos > 0, neg / np.maximum(pos, 1), 1.0)
    return torch.tensor(np.clip(w, 1.0, cap), dtype=torch.float32)


def focal_loss(logits, targets, gamma: float, pos_weight=None):
    bce = F.binary_cross_entropy_with_logits(
        logits, targets, reduction="none", pos_weight=pos_weight
    )
    p = torch.sigmoid(logits)
    pt = torch.where(targets == 1, p, 1 - p)
    return ((1 - pt) ** gamma * bce).mean()


def train_local(
    model: nn.Module,
    loader: DataLoader,
    cfg: TrainConfig,
    pos_weight: torch.Tensor | None = None,
    global_params: list[torch.Tensor] | None = None,
    label_transform=None,
) -> dict:
    """Train in place. ``global_params`` enables the FedProx proximal term.
    ``label_transform`` lets the (simulated) attack flip labels on the client."""
    model.train()
    opt = torch.optim.AdamW(model.parameters(), lr=cfg.lr, weight_decay=cfg.weight_decay)
    start = time.time()
    steps, total_loss, seen = 0, 0.0, 0
    stopped_early = False
    for _ in range(cfg.epochs):
        for x, y in loader:
            y = y.float()
            if label_transform is not None:
                y = label_transform(y)
            logits = model(x)
            if cfg.loss == "focal":
                loss = focal_loss(logits, y, cfg.focal_gamma, pos_weight)
            else:
                loss = F.binary_cross_entropy_with_logits(logits, y, pos_weight=pos_weight)
            if cfg.fedprox_mu > 0 and global_params is not None:
                prox = sum(
                    ((p - g) ** 2).sum()
                    for p, g in zip(model.parameters(), global_params)
                )
                loss = loss + cfg.fedprox_mu / 2 * prox
            opt.zero_grad()
            loss.backward()
            opt.step()
            steps += 1
            total_loss += loss.item() * len(x)
            seen += len(x)
            if (cfg.max_steps and steps >= cfg.max_steps) or time.time() - start > cfg.max_seconds:
                stopped_early = True
                break
        if stopped_early:
            break
    return {
        "train_loss": total_loss / max(seen, 1),
        "steps": steps,
        "samples": seen,
        "seconds": time.time() - start,
        "stopped_early": stopped_early,
    }


@torch.no_grad()
def predict(
    model: nn.Module, loader: DataLoader, with_embeddings: bool = False, max_batches: int | None = None
) -> dict[str, np.ndarray]:
    model.eval()
    logits, ys, embs = [], [], []
    for i, (x, y) in enumerate(loader):
        if max_batches is not None and i >= max_batches:
            break
        e = model.embed(x)
        logits.append(model.classifier(e).numpy())
        ys.append(y.numpy())
        if with_embeddings:
            embs.append(e.numpy())
    out = {
        "logits": np.concatenate(logits) if logits else np.zeros((0, NUM_CLASSES)),
        "y": np.concatenate(ys) if ys else np.zeros((0, NUM_CLASSES)),
    }
    if with_embeddings:
        out["emb"] = np.concatenate(embs) if embs else np.zeros((0, 1024))
    return out
