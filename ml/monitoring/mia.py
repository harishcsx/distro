"""Loss-threshold membership-inference test.

An attacker who sees the model guesses that low-loss examples were in the
training set. We score members (local training images) and non-members
(local held-out images) by per-example loss; the AUC of that score is the
attack's success. 0.5 = no better than a coin flip (good privacy); 1.0 = the
model leaks membership perfectly.
"""

from __future__ import annotations

import numpy as np
from sklearn.metrics import roc_auc_score


def per_example_bce(logits: np.ndarray, y: np.ndarray) -> np.ndarray:
    p = np.clip(1 / (1 + np.exp(-logits)), 1e-6, 1 - 1e-6)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p)).mean(1)


def membership_inference_auc(
    member_logits: np.ndarray, member_y: np.ndarray, nonmember_logits: np.ndarray, nonmember_y: np.ndarray
) -> dict:
    lm = per_example_bce(member_logits, member_y)
    ln = per_example_bce(nonmember_logits, nonmember_y)
    if len(lm) == 0 or len(ln) == 0:
        return {"attack_auc": None, "members": len(lm), "non_members": len(ln)}
    labels = np.r_[np.ones(len(lm)), np.zeros(len(ln))]
    scores = -np.r_[lm, ln]  # lower loss => more likely member
    auc = float(roc_auc_score(labels, scores))
    verdict = "low risk" if auc < 0.6 else "moderate risk" if auc < 0.7 else "high risk"
    return {
        "attack_auc": auc,
        "members": int(len(lm)),
        "non_members": int(len(ln)),
        "mean_member_loss": float(lm.mean()),
        "mean_nonmember_loss": float(ln.mean()),
        "verdict": verdict,
    }
