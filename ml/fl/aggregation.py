"""Aggregation rules over client weight lists.

All functions take ``updates``: a list of (params, num_examples) where params
is a list of ndarrays with identical shapes across clients.
"""

from __future__ import annotations

import numpy as np

Update = tuple[list[np.ndarray], int]


def fedavg(updates: list[Update]) -> list[np.ndarray]:
    total = sum(n for _, n in updates)
    return [
        np.sum([p[i].astype(np.float64) * n for p, n in updates], axis=0) / total
        for i in range(len(updates[0][0]))
    ]


def coordinate_median(updates: list[Update]) -> list[np.ndarray]:
    return [
        np.median(np.stack([p[i] for p, _ in updates]), axis=0)
        for i in range(len(updates[0][0]))
    ]


def trimmed_mean(updates: list[Update], beta: float = 0.2) -> list[np.ndarray]:
    k = len(updates)
    trim = int(np.floor(beta * k))
    if k - 2 * trim <= 0:
        trim = (k - 1) // 2
    out = []
    for i in range(len(updates[0][0])):
        stacked = np.sort(np.stack([p[i] for p, _ in updates]), axis=0)
        out.append(stacked[trim : k - trim].mean(axis=0))
    return out


def _flat(p: list[np.ndarray]) -> np.ndarray:
    return np.concatenate([np.asarray(a, dtype=np.float32).ravel() for a in p])


def krum_scores(updates: list[Update], f: int) -> np.ndarray:
    flats = np.stack([_flat(p) for p, _ in updates])
    d = ((flats[:, None, :] - flats[None, :, :]) ** 2).sum(-1)
    k = len(updates)
    m = max(1, k - f - 2)
    return np.array([np.sort(np.delete(d[i], i))[:m].sum() for i in range(k)])


def multi_krum(updates: list[Update], f: int = 1, m: int | None = None) -> tuple[list[np.ndarray], list[int]]:
    """Select the m most central updates (Krum when m=1) and average them."""
    scores = krum_scores(updates, f)
    m = m or max(1, len(updates) - f)
    chosen = list(np.argsort(scores)[:m])
    return fedavg([updates[i] for i in chosen]), [int(i) for i in chosen]


def aggregate(name: str, updates: list[Update], **kw) -> tuple[list[np.ndarray], list[int]]:
    """Dispatch by strategy name. Returns (weights, indices actually used)."""
    all_idx = list(range(len(updates)))
    if len(updates) == 1:
        return [np.asarray(a) for a in updates[0][0]], all_idx
    if name in ("fedavg", "fedprox", "fedbn"):
        return fedavg(updates), all_idx
    if name == "median":
        return coordinate_median(updates), all_idx
    if name == "trimmed_mean":
        return trimmed_mean(updates, kw.get("beta", 0.2)), all_idx
    if name == "krum":
        return multi_krum(updates, kw.get("f", 1), m=1)
    if name == "multikrum":
        return multi_krum(updates, kw.get("f", 1))
    raise ValueError(f"Unknown aggregation strategy: {name}")


STRATEGIES = ["fedavg", "fedprox", "fedbn", "median", "trimmed_mean", "krum", "multikrum"]
