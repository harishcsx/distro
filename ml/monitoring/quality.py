"""Image-type and quality checks (OOD guard, part 1).

Cheap heuristics that catch the common real-world failures before the model
is trusted: not a chest X-ray, lateral view, colour photo, over/under-exposed,
rotated. Combined with the embedding-distance OOD score in ml.inference.
"""

from __future__ import annotations

import numpy as np
from PIL import Image


def assess(img: Image.Image) -> dict:
    issues: list[str] = []
    rgb = np.asarray(img.convert("RGB"), dtype=np.float32)
    chroma = float(np.abs(rgb - rgb.mean(-1, keepdims=True)).mean())
    if chroma > 12:
        issues.append("colour image (not a radiograph)")
    g = np.asarray(img.convert("L").resize((128, 128)), dtype=np.float32) / 255.0
    mean = float(g.mean())
    if mean > 0.8:
        issues.append("overexposed")
    if mean < 0.12:
        issues.append("underexposed")
    w, h = img.size
    aspect = w / max(h, 1)
    if aspect > 1.6 or aspect < 0.6:
        issues.append("unusual aspect ratio")
    # Frontal chest films are roughly left-right symmetric in intensity mass;
    # lateral films and rotated films are not.
    left, right = g[:, :64].mean(), g[:, 64:].mean()
    asym = float(abs(left - right))
    if asym > 0.12:
        issues.append("possible lateral or rotated view")
    # Two darker lung fields either side of a brighter mediastinum.
    centre = g[20:100, 54:74].mean()
    lungs = (g[20:100, 15:50].mean() + g[20:100, 78:113].mean()) / 2
    if centre - lungs < 0.01:
        issues.append("no mediastinum/lung pattern detected")
    return {
        "issues": issues,
        "ok": not issues,
        "mean_intensity": mean,
        "asymmetry": asym,
        "chroma": chroma,
    }
