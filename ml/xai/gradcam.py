"""Grad-CAM / Grad-CAM++ for every finding from a single forward pass.

The target layer is the output of DenseNet's last dense block (features.norm5).
We run the backbone once, keep the activation map A, and take the gradient of
each class logit w.r.t. A (this only back-propagates through the small head),
which gives exact Grad-CAM for all 14 findings at the cost of one forward pass.
``tests/test_xai.py`` checks this matches the pytorch-grad-cam library.
"""

from __future__ import annotations

import numpy as np
import torch
import torch.nn.functional as F
from scipy import ndimage

from ml.labels import LABELS, display_name


def _head_from_activation(model, act: torch.Tensor) -> torch.Tensor:
    f = torch.relu(act)
    pooled = torch.flatten(F.adaptive_avg_pool2d(f, 1), 1)
    return model.classifier(pooled)  # dropout skipped (eval semantics)


def activation_and_grads(model, x: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
    """Return (A [K,h,w], grads [C,K,h,w], logits [C]) for a single image x [1,3,H,W]."""
    model.eval()
    with torch.no_grad():
        act = model.features(x)
    act = act.detach().requires_grad_(True)
    logits = _head_from_activation(model, act)[0]
    grads = []
    for c in range(logits.shape[0]):
        (g,) = torch.autograd.grad(logits[c], act, retain_graph=True)
        grads.append(g[0])
    return act[0].detach(), torch.stack(grads), logits.detach()


def cams_from(act: torch.Tensor, grads: torch.Tensor, method: str = "gradcam") -> np.ndarray:
    """Return [C,h,w] CAMs normalised to [0,1] per class."""
    if method == "gradcam++":
        g2, g3 = grads**2, grads**3
        denom = 2 * g2 + (act[None] * g3).sum((2, 3), keepdim=True)
        alpha = g2 / torch.where(denom != 0, denom, torch.ones_like(denom))
        weights = (alpha * torch.relu(grads)).sum((2, 3))
    else:
        weights = grads.mean((2, 3))
    cam = torch.relu((weights[:, :, None, None] * act[None]).sum(1))
    cam = cam.numpy()
    mx = cam.reshape(len(cam), -1).max(1)[:, None, None]
    return np.where(mx > 0, cam / np.maximum(mx, 1e-12), 0.0)


def upsample(cam: np.ndarray, size: int) -> np.ndarray:
    t = torch.from_numpy(cam[None, None].astype(np.float32))
    up = F.interpolate(t, size=(size, size), mode="bilinear", align_corners=False)[0, 0].numpy()
    mx = up.max()
    return up / mx if mx > 0 else up


def integrated_gradients(model, x: torch.Tensor, class_idx: int, steps: int = 16) -> np.ndarray:
    """Pixel attribution for the research view (slow: ``steps`` passes)."""
    model.eval()
    baseline = torch.zeros_like(x)
    total = torch.zeros_like(x)
    for a in np.linspace(0, 1, steps):
        xi = (baseline + a * (x - baseline)).requires_grad_(True)
        out = model(xi)[0, class_idx]
        (g,) = torch.autograd.grad(out, xi)
        total += g
    attr = ((x - baseline) * total / steps).abs().sum(1)[0].detach().numpy()
    return attr / max(attr.max(), 1e-12)


ZONES_V = ["upper", "middle", "lower"]


def top_region(cam: np.ndarray, rel_threshold: float = 0.6) -> dict | None:
    """Bounding box (normalised 0-1) of the connected region holding the peak."""
    mask = cam >= rel_threshold * cam.max() if cam.max() > 0 else np.zeros_like(cam, bool)
    if not mask.any():
        return None
    lab, _ = ndimage.label(mask)
    peak = np.unravel_index(np.argmax(cam), cam.shape)
    region = lab == lab[peak]
    ys, xs = np.where(region)
    h, w = cam.shape
    return {
        "x": xs.min() / w,
        "y": ys.min() / h,
        "w": (xs.max() - xs.min() + 1) / w,
        "h": (ys.max() - ys.min() + 1) / h,
        "peak_x": peak[1] / w,
        "peak_y": peak[0] / h,
    }


def zone_name(px: float, py: float) -> str:
    # Radiological convention: the patient's right is on the image's left.
    side = "right" if px < 0.5 else "left"
    if 0.42 < px < 0.58:
        side = "central"
    v = ZONES_V[min(2, int(py * 3))]
    return f"{side} {v} zone" if side != "central" else f"central {v} region"


def caption(label: str, prob: float, region: dict | None) -> str:
    if region is None:
        return f"No focal attention region for {display_name(label)}."
    return (
        f"Highest attention: {zone_name(region['peak_x'], region['peak_y'])}, "
        f"consistent with {display_name(label)} ({prob:.2f})."
    )


def explain_all(model, x: torch.Tensor, out_size: int = 64, method: str = "gradcam") -> dict:
    act, grads, logits = activation_and_grads(model, x)
    cams = cams_from(act, grads, method)
    out = {}
    for i, lab in enumerate(LABELS):
        up = upsample(cams[i], out_size)
        out[lab] = {"cam": up, "region": top_region(up)}
    return {"cams": out, "logits": logits.numpy()}
