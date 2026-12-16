"""Grad-CAM parity, captions, uncertainty/OOD output, template impression."""

import numpy as np
import pytest
import torch
from PIL import Image

from ml.impression import draft
from ml.labels import LABELS
from ml.models.densenet import build_model
from ml.xai.gradcam import caption, explain_all, top_region, zone_name


@pytest.fixture(scope="module")
def model():
    torch.manual_seed(0)
    return build_model(pretrained=False).eval()


def test_gradcam_matches_library(model):
    gc = pytest.importorskip("pytorch_grad_cam")
    from pytorch_grad_cam.utils.model_targets import ClassifierOutputTarget

    x = torch.randn(1, 3, 96, 96)
    mine = explain_all(model, x, out_size=96)["cams"]
    lib = gc.GradCAM(model=model, target_layers=[model.features.norm5])
    for idx in (2, 7):
        ref = lib(input_tensor=x, targets=[ClassifierOutputTarget(idx)])[0]
        a = mine[LABELS[idx]]["cam"]
        if ref.max() > 0 and a.max() > 0:
            assert np.corrcoef(a.ravel(), ref.ravel())[0, 1] > 0.99


def test_heatmap_for_every_finding(model):
    out = explain_all(model, torch.randn(1, 3, 64, 64), out_size=32)
    assert set(out["cams"]) == set(LABELS)
    for v in out["cams"].values():
        assert v["cam"].shape == (32, 32) and 0 <= v["cam"].min() and v["cam"].max() <= 1


def test_region_and_caption_use_radiological_convention():
    cam = np.zeros((30, 30))
    cam[22:27, 2:7] = 1.0  # image-left, lower => patient's right lower zone
    r = top_region(cam)
    assert r is not None
    assert zone_name(r["peak_x"], r["peak_y"]) == "right lower zone"
    assert caption("Effusion", 0.87, r) == "Highest attention: right lower zone, consistent with Effusion (0.87)."


def test_impression_only_mentions_positive_findings():
    findings = [
        {"label": "Pneumothorax", "probability": 0.91, "threshold": 0.4, "positive": True, "zone": "left upper zone"},
        {"label": "Mass", "probability": 0.10, "threshold": 0.5, "positive": False},
    ]
    text = draft(findings)
    assert "pneumothorax" in text.lower() and "mass" not in text.lower()
    assert "Critical finding" in text and "AI draft" in text
    assert "No finding" in draft([{**findings[1]}])


def test_predictor_outputs(model):
    from ml.inference import Predictor

    pred = Predictor(image_size=64, mc_samples=5)
    pred.model = model
    rng = np.random.default_rng(0)
    imgs = [Image.fromarray((rng.random((64, 64)) * 255).astype(np.uint8)) for _ in range(5)]
    pred.fit_ood(imgs)
    res = pred.predict(imgs[0], cam_size=16)
    assert len(res["findings"]) == len(LABELS)
    f = res["findings"][0]
    assert {"probability", "uncertainty", "needs_review", "heatmap", "caption", "severity"} <= set(f)
    assert len(f["heatmap"]) > 0
    assert "not proof of disease" in res["notice"]
    probs = [x["probability"] for x in res["findings"] if x["positive"]]
    assert probs == sorted(probs, reverse=True)


def test_quality_flags_colour_photo():
    from ml.monitoring.quality import assess

    rgb = np.zeros((64, 64, 3), np.uint8)
    rgb[..., 0] = 200
    assert "colour image (not a radiograph)" in assess(Image.fromarray(rgb))["issues"]


def test_calibration_and_thresholds():
    from ml.models.calibration import choose_thresholds, fit_temperature

    rng = np.random.default_rng(0)
    y = (rng.random((400, len(LABELS))) < 0.3).astype(float)
    logits = 6 * ((y * 2 - 1) * 0.5 + rng.normal(0, 1, y.shape))  # noisy but over-confident
    assert fit_temperature(logits, y) > 1.0
    thr = choose_thresholds(y, 1 / (1 + np.exp(-logits)))
    assert len(thr) == len(LABELS) and all(0 <= t <= 1 for t in thr)


def test_metrics_report_undefined_as_none():
    from ml.models.metrics import compute_metrics

    y = np.zeros((10, len(LABELS)))
    y[:5, 0] = 1
    m = compute_metrics(y, np.random.default_rng(0).random(y.shape))
    assert m["per_class"][LABELS[0]]["auroc"] is not None
    assert m["per_class"][LABELS[1]]["auroc"] is None
