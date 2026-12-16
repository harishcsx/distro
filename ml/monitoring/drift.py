"""Input, prediction and performance drift statistics."""

from __future__ import annotations

import numpy as np
from scipy import stats


def psi(reference: np.ndarray, current: np.ndarray, bins: int = 10) -> float:
    """Population Stability Index. <0.1 stable, 0.1-0.25 moderate, >0.25 major."""
    reference, current = np.asarray(reference, float), np.asarray(current, float)
    if len(reference) < 2 or len(current) < 2:
        return 0.0
    edges = np.unique(np.quantile(reference, np.linspace(0, 1, bins + 1)))
    if len(edges) < 3:
        return 0.0
    edges[0], edges[-1] = -np.inf, np.inf
    r = np.histogram(reference, edges)[0] / len(reference)
    c = np.histogram(current, edges)[0] / len(current)
    r, c = np.clip(r, 1e-4, None), np.clip(c, 1e-4, None)
    return float(np.sum((c - r) * np.log(c / r)))


def ks(reference: np.ndarray, current: np.ndarray) -> dict:
    if len(reference) < 2 or len(current) < 2:
        return {"statistic": 0.0, "p_value": 1.0}
    res = stats.ks_2samp(reference, current)
    return {"statistic": float(res.statistic), "p_value": float(res.pvalue)}


def image_stats(img: np.ndarray) -> dict:
    a = img.astype(np.float32) / 255.0
    return {
        "mean": float(a.mean()),
        "std": float(a.std()),
        "p05": float(np.percentile(a, 5)),
        "p95": float(np.percentile(a, 95)),
    }


def level(value: float, kind: str = "psi") -> str:
    if kind == "psi":
        return "major" if value > 0.25 else "moderate" if value > 0.1 else "stable"
    return "major" if value > 0.3 else "moderate" if value > 0.15 else "stable"


def prevalence_shift(ref_prev: np.ndarray, cur_prev: np.ndarray) -> float:
    """Max absolute change in predicted prevalence across findings."""
    if len(ref_prev) == 0 or len(cur_prev) == 0:
        return 0.0
    return float(np.max(np.abs(np.asarray(cur_prev) - np.asarray(ref_prev))))
