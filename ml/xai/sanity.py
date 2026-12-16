"""XAI sanity checks run at the research node.

* Model-randomisation test (Adebayo et al. 2018): if heatmaps barely change
  when the trained weights are replaced by random ones, the method is not
  explaining the model. We report the Spearman rank correlation (lower = good).
* Localisation vs NIH bounding boxes: pointing game (does the CAM peak fall in
  the annotated box?) and IoU of the thresholded CAM with the box.
"""

from __future__ import annotations

import copy

import numpy as np
import torch
from scipy.stats import spearmanr

from ml.labels import LABELS
from ml.xai.gradcam import explain_all


def randomise_head_and_last_block(model):
    m = copy.deepcopy(model)
    torch.manual_seed(1234)
    for name, p in m.named_parameters():
        if name.startswith("classifier") or "denseblock4" in name or "norm5" in name:
            torch.nn.init.normal_(p, 0, 0.05)
    return m


def randomisation_test(model, images: list[torch.Tensor], label_idx: list[int]) -> dict:
    rand = randomise_head_and_last_block(model)
    corrs = []
    for x, c in zip(images, label_idx):
        a = explain_all(model, x)["cams"][LABELS[c]]["cam"].ravel()
        b = explain_all(rand, x)["cams"][LABELS[c]]["cam"].ravel()
        r = spearmanr(a, b).statistic
        corrs.append(0.0 if np.isnan(r) else float(r))
    mean = float(np.mean(corrs)) if corrs else None
    return {
        "mean_spearman": mean,
        "n": len(corrs),
        "passed": mean is not None and mean < 0.5,
        "interpretation": "Heatmaps change when weights are randomised (good)"
        if mean is not None and mean < 0.5
        else "Heatmaps insensitive to model weights: treat with caution",
    }


def localisation(cam: np.ndarray, box: dict, threshold: float = 0.5) -> dict:
    """``box`` normalised (x, y, w, h in 0-1); ``cam`` normalised [0,1]."""
    h, w = cam.shape
    py, px = np.unravel_index(np.argmax(cam), cam.shape)
    x0, y0 = int(box["x"] * w), int(box["y"] * h)
    x1, y1 = int(np.ceil((box["x"] + box["w"]) * w)), int(np.ceil((box["y"] + box["h"]) * h))
    hit = x0 <= px < max(x1, x0 + 1) and y0 <= py < max(y1, y0 + 1)
    gt = np.zeros_like(cam, bool)
    gt[y0:y1, x0:x1] = True
    pred = cam >= threshold
    union = (gt | pred).sum()
    return {"pointing_hit": bool(hit), "iou": float((gt & pred).sum() / union) if union else 0.0}
