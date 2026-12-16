"""Node-side inference: calibrated findings, uncertainty, OOD guard, Grad-CAM.

Runs inside the hospital's own container: images never leave the site, even
for inference.
"""

from __future__ import annotations

import base64
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import torch
from PIL import Image

from ml.data.dataset import preprocess
from ml.impression import draft
from ml.labels import LABELS, SEVERITY, SEVERITY_RANK, display_name
from ml.models.calibration import sigmoid
from ml.models.densenet import build_model
from ml.monitoring.quality import assess
from ml.xai.gradcam import caption, explain_all, zone_name


@dataclass
class ModelBundle:
    version: str = "untrained"
    temperature: float = 1.0
    thresholds: list[float] = field(default_factory=lambda: [0.5] * len(LABELS))
    ood_mean: np.ndarray | None = None
    ood_std: np.ndarray | None = None
    ood_cutoff: float | None = None


def encode_cam(cam: np.ndarray) -> str:
    return base64.b64encode((np.clip(cam, 0, 1) * 255).astype(np.uint8).tobytes()).decode()


class Predictor:
    def __init__(self, image_size: int = 224, mc_samples: int = 20, uncertainty_std: float = 0.08):
        self.image_size = image_size
        self.mc_samples = mc_samples
        self.uncertainty_std = uncertainty_std
        self.model = build_model(pretrained=False)
        self.model.eval()
        self.bundle = ModelBundle()

    def load_state(self, state: dict, bundle: ModelBundle) -> None:
        self.model.load_state_dict(state, strict=False)
        self.model.eval()
        self.bundle = bundle

    def load_file(self, path: Path, bundle: ModelBundle) -> None:
        self.load_state(torch.load(path, map_location="cpu", weights_only=True), bundle)

    @torch.no_grad()
    def embed(self, x: torch.Tensor) -> torch.Tensor:
        return self.model.embed(x)

    def fit_ood(self, images: list[Image.Image]) -> None:
        if not images:
            return
        embs = torch.cat([self.embed(preprocess(im, self.image_size)[None]) for im in images]).numpy()
        mean, std = embs.mean(0), embs.std(0) + 1e-3
        scores = (((embs - mean) / std) ** 2).mean(1)
        self.bundle.ood_mean, self.bundle.ood_std = mean, std
        self.bundle.ood_cutoff = float(np.percentile(scores, 99) * 1.5)

    def ood_score(self, emb: np.ndarray) -> float | None:
        if self.bundle.ood_mean is None:
            return None
        return float((((emb - self.bundle.ood_mean) / self.bundle.ood_std) ** 2).mean())

    def predict(self, img: Image.Image, with_cams: bool = True, cam_size: int = 64) -> dict:
        t0 = time.time()
        quality = assess(img)
        x = preprocess(img, self.image_size)[None]
        with torch.no_grad():
            emb = self.model.embed(x)
            logits = self.model.classifier(emb)[0].numpy()
            # MC-dropout over the head: cheap because dropout sits before the classifier.
            self.model.dropout.train()
            mc = torch.stack(
                [torch.sigmoid(self.model.classifier(self.model.dropout(emb))[0] / self.bundle.temperature)
                 for _ in range(self.mc_samples)]
            ).numpy()
            self.model.dropout.eval()
        probs = sigmoid(logits / self.bundle.temperature)
        std = mc.std(0)
        ood = self.ood_score(emb[0].numpy())
        ood_flag = bool(self.bundle.ood_cutoff is not None and ood is not None and ood > self.bundle.ood_cutoff)
        cams = explain_all(self.model, x, out_size=cam_size)["cams"] if with_cams else {}
        findings = []
        for i, lab in enumerate(LABELS):
            thr = float(self.bundle.thresholds[i])
            p = float(probs[i])
            region = cams.get(lab, {}).get("region") if cams else None
            needs_review = bool(std[i] > self.uncertainty_std or abs(p - thr) < 0.05)
            findings.append(
                {
                    "label": lab,
                    "display": display_name(lab),
                    "probability": p,
                    "threshold": thr,
                    "positive": p >= thr,
                    "uncertainty": float(std[i]),
                    "needs_review": needs_review,
                    "severity": SEVERITY[lab],
                    "zone": zone_name(region["peak_x"], region["peak_y"]) if region else None,
                    "region": region,
                    "caption": caption(lab, p, region) if region else None,
                    "heatmap": encode_cam(cams[lab]["cam"]) if cams else None,
                }
            )
        findings.sort(key=lambda f: (-int(f["positive"]), -f["probability"]))
        positives = [f for f in findings if f["positive"]]
        urgency = max((SEVERITY_RANK[f["severity"]] for f in positives), default=0)
        review = ood_flag or not quality["ok"] or any(f["needs_review"] for f in positives)
        return {
            "model_version": self.bundle.version,
            "findings": findings,
            "impression": draft(findings),
            "urgency": urgency,
            "needs_review": review,
            "quality": quality,
            "ood": {"score": ood, "cutoff": self.bundle.ood_cutoff, "flagged": ood_flag},
            "heatmap_size": cam_size,
            "latency_ms": int((time.time() - t0) * 1000),
            "notice": "Heatmap shows where the model looked, not proof of disease.",
        }
