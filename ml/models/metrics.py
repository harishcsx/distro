"""Multi-label metrics: AUROC, AUPRC, sensitivity/specificity, ECE."""

from __future__ import annotations

import numpy as np
from sklearn.metrics import average_precision_score, roc_auc_score

from ml.labels import LABELS


def _safe(fn, y, p) -> float | None:
    if len(np.unique(y)) < 2:
        return None  # undefined with a single class present: report honestly as n/a
    return float(fn(y, p))


def expected_calibration_error(y: np.ndarray, p: np.ndarray, bins: int = 10) -> float:
    y, p = y.ravel(), p.ravel()
    edges = np.linspace(0, 1, bins + 1)
    ece = 0.0
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (p > lo) & (p <= hi) if lo > 0 else (p >= lo) & (p <= hi)
        if m.any():
            ece += m.mean() * abs(y[m].mean() - p[m].mean())
    return float(ece)


def compute_metrics(
    y: np.ndarray, p: np.ndarray, thresholds: list[float] | None = None
) -> dict:
    thresholds = thresholds or [0.5] * len(LABELS)
    p = np.nan_to_num(np.asarray(p, dtype=np.float64), nan=0.5)  # a diverged model must not crash reporting
    per_class: dict[str, dict] = {}
    for i, lab in enumerate(LABELS):
        pred = p[:, i] >= thresholds[i]
        pos, neg = y[:, i] == 1, y[:, i] == 0
        per_class[lab] = {
            "auroc": _safe(roc_auc_score, y[:, i], p[:, i]),
            "auprc": _safe(average_precision_score, y[:, i], p[:, i]),
            "sensitivity": float(pred[pos].mean()) if pos.any() else None,
            "specificity": float((~pred[neg]).mean()) if neg.any() else None,
            "positives": int(pos.sum()),
            "threshold": float(thresholds[i]),
        }
    aurocs = [v["auroc"] for v in per_class.values() if v["auroc"] is not None]
    auprcs = [v["auprc"] for v in per_class.values() if v["auprc"] is not None]
    return {
        "mean_auroc": float(np.mean(aurocs)) if aurocs else None,
        "mean_auprc": float(np.mean(auprcs)) if auprcs else None,
        "ece": expected_calibration_error(y, p),
        "n": int(len(y)),
        "classes_evaluated": len(aurocs),
        "per_class": per_class,
    }
