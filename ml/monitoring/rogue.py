"""Per-round anomaly scoring of client updates (poisoning / rogue node detection).

Signals per client, computed on the update delta (client weights - global):
* L2 norm of the update, and its robust z-score across clients (median/MAD)
* cosine similarity to the coordinate-wise median update
* distance from the robust (median) aggregate
A client is flagged when it is an outlier on norm or direction. Flags are
evidence for an admin; quarantine (exclusion from aggregation) is a separate,
explicit action, logged in the audit trail.
"""

from __future__ import annotations

import numpy as np


def _robust_z(x: np.ndarray) -> np.ndarray:
    med = np.median(x)
    mad = np.median(np.abs(x - med)) * 1.4826
    if mad < 1e-12:
        mad = max(abs(med) * 0.1, 1e-12)
    return (x - med) / mad


def score_updates(
    deltas: list[np.ndarray],
    node_ids: list[str],
    z_threshold: float = 3.5,
    cos_threshold: float = 0.2,
) -> list[dict]:
    if not deltas:
        return []
    stack = np.stack(deltas).astype(np.float32, copy=False)
    norms = np.linalg.norm(stack, axis=1).astype(np.float64)
    median_update = np.median(stack, axis=0)
    mnorm = np.linalg.norm(median_update) + 1e-12
    cos = (stack @ median_update).astype(np.float64) / (norms * mnorm + 1e-12)
    dist = np.array([np.linalg.norm(row - median_update) for row in stack], dtype=np.float64)
    z_norm = _robust_z(norms) if len(deltas) >= 3 else np.zeros(len(deltas))
    z_dist = _robust_z(dist) if len(deltas) >= 3 else np.zeros(len(deltas))
    out = []
    for i, nid in enumerate(node_ids):
        reasons = []
        if abs(z_norm[i]) > z_threshold:
            reasons.append(f"update norm outlier (z={z_norm[i]:.1f})")
        if z_dist[i] > z_threshold:
            reasons.append(f"far from robust aggregate (z={z_dist[i]:.1f})")
        if len(deltas) >= 3 and cos[i] < cos_threshold:
            reasons.append(f"direction disagrees with median (cos={cos[i]:.2f})")
        score = float(max(abs(z_norm[i]), z_dist[i], (1 - cos[i]) * 5 if len(deltas) >= 3 else 0))
        out.append(
            {
                "node_id": nid,
                "update_norm": float(norms[i]),
                "norm_z": float(z_norm[i]),
                "cosine_to_median": float(cos[i]),
                "distance_to_robust": float(dist[i]),
                "distance_z": float(z_dist[i]),
                "anomaly_score": score,
                "flagged": bool(reasons),
                "reasons": reasons,
            }
        )
    return out
