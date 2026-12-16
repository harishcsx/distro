"""Temperature scaling and per-class threshold selection."""

from __future__ import annotations

import numpy as np
from sklearn.metrics import roc_curve

from ml.labels import LABELS


def sigmoid(x: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-x))


def fit_temperature(logits: np.ndarray, y: np.ndarray) -> float:
    """Single global temperature minimising BCE on validation (grid + refine)."""

    def nll(t: float) -> float:
        p = np.clip(sigmoid(logits / t), 1e-6, 1 - 1e-6)
        return float(-(y * np.log(p) + (1 - y) * np.log(1 - p)).mean())

    grid = np.exp(np.linspace(np.log(0.25), np.log(8.0), 60))
    best = min(grid, key=nll)
    fine = np.linspace(best * 0.85, best * 1.15, 31)
    return float(min(fine, key=nll))


def choose_thresholds(
    y: np.ndarray, p: np.ndarray, method: str = "youden", target_sensitivity: float = 0.9
) -> list[float]:
    """Per-class thresholds via Youden's J or a target sensitivity.
    Classes with no positives on validation fall back to 0.5 (documented)."""
    out: list[float] = []
    for i in range(len(LABELS)):
        if len(np.unique(y[:, i])) < 2:
            out.append(0.5)
            continue
        fpr, tpr, thr = roc_curve(y[:, i], p[:, i])
        thr = np.clip(thr, 0, 1)
        if method == "sensitivity":
            ok = np.where(tpr >= target_sensitivity)[0]
            idx = ok[0] if len(ok) else int(np.argmax(tpr))
        else:
            idx = int(np.argmax(tpr - fpr))
        out.append(float(thr[idx]))
    return out
