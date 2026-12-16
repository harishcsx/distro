"""Background jobs on a node: membership inference, label-error scan, and the
research node's evaluations (global test, fairness, XAI sanity, external)."""

from __future__ import annotations

import json
import logging
import threading
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from PIL import Image
from torch.utils.data import DataLoader

from ml.data.dataset import ChestXrayDataset, preprocess
from ml.data.partition import load_manifest
from ml.labels import LABELS
from ml.memory import release
from ml.models.calibration import sigmoid
from ml.models.densenet import build_model
from ml.models.metrics import compute_metrics
from ml.models.train import predict
from ml.monitoring.mia import membership_inference_auc
from ml.xai.gradcam import explain_all
from ml.xai.sanity import localisation, randomisation_test
from services.common.db import utcnow
from services.node.app.models import Job

log = logging.getLogger("node.jobs")
_lock = threading.Lock()  # one heavy job at a time per node


def submit(rt, kind: str, params: dict, user: str) -> int:
    with rt.db.SessionLocal() as db:
        job = Job(kind=kind, params_json=json.dumps(params), requested_by=user)
        db.add(job)
        db.commit()
        jid = job.id

    def run():
        with _lock:
            try:
                result = JOBS[kind](rt, **params)
                status, err = "done", ""
            except Exception as exc:  # noqa: BLE001
                log.exception("job %s failed", kind)
                result, status, err = {}, "failed", str(exc)
        from ml.memory import release

        release()
        with rt.db.SessionLocal() as db:
            job = db.get(Job, jid)
            job.status, job.result_json, job.error = status, json.dumps(result, default=float), err
            db.commit()
        if status == "done":
            rt.kv_set(f"latest_{kind}", {"job_id": jid, "ts": utcnow().isoformat() + "Z", **result})

    threading.Thread(target=run, daemon=True, name=f"job-{kind}").start()
    return jid


def job_dict(j: Job) -> dict:
    return {"id": j.id, "ts": j.ts.isoformat() + "Z", "kind": j.kind, "status": j.status,
            "params": json.loads(j.params_json), "result": json.loads(j.result_json or "{}"),
            "error": j.error, "requested_by": j.requested_by}


def _loader(rt, df: pd.DataFrame, n: int, seed: int = 0) -> DataLoader:
    if len(df) > n:
        df = df.sample(n, random_state=seed)
    ds = ChestXrayDataset.for_node(rt.node_dir, df, image_size=rt.image_size)
    return DataLoader(ds, batch_size=32)


def _model_for(rt, version: str | None):
    """Return (model, temperature, thresholds) for a registry version (or current)."""
    if not version or version == rt.model_version:
        with rt.model_lock:
            b = rt.predictor.bundle
            m = build_model(pretrained=False)
            m.load_state_dict(rt.predictor.model.state_dict())
            return m.eval(), b.temperature, list(b.thresholds), rt.model_version
    meta = rt.agg_get(f"/api/node/models/{version}").json()
    path = rt.state_dir / "models" / f"{version}.pt"
    if not path.exists():
        path.write_bytes(rt.agg_get(f"/api/node/models/{version}/weights").content)
    m = build_model(pretrained=False)
    m.load_state_dict(torch.load(path, map_location="cpu", weights_only=True), strict=False)
    cal = meta.get("calibration") or {}
    return m.eval(), float(cal.get("temperature", 1.0)), list(cal.get("thresholds", [0.5] * len(LABELS))), version


# ---------------------------------------------------------------- hospital jobs
def run_mia(rt, n: int = 120) -> dict:
    model = build_model(pretrained=False)
    local = rt.load_local_state()
    source = "local model after last training round"
    if local:
        model.load_state_dict(local, strict=False)
    else:
        with rt.model_lock:
            model.load_state_dict(rt.predictor.model.state_dict())
        source = "current global model (no local training yet)"
    model.eval()
    mem = predict(model, _loader(rt, rt._manifest("train"), n))
    non = predict(model, _loader(rt, rt._manifest("val"), n))
    res = membership_inference_auc(mem["logits"], mem["y"], non["logits"], non["y"])
    res["model"] = source
    res["explanation"] = (
        "An attacker guesses that images with low loss were in this hospital's training set. "
        "AUC 0.5 means the guess is no better than a coin flip (good privacy); "
        "AUC near 1.0 means the model reveals which images it was trained on."
    )
    return res


def run_label_errors(rt, n: int = 200, hi: float = 0.9, lo: float = 0.05) -> dict:
    """Confident-learning style scan: training labels the model strongly disputes."""
    model, temp, _, version = _model_for(rt, None)
    df = rt._manifest("train")
    if len(df) > n:
        df = df.sample(n, random_state=3)
    ds = ChestXrayDataset.for_node(rt.node_dir, df, image_size=rt.image_size)
    out = predict(model, DataLoader(ds, batch_size=32))
    p = sigmoid(out["logits"] / temp)
    y = out["y"]
    suspects = []
    for i in range(len(df)):
        for j, lab in enumerate(LABELS):
            if y[i, j] == 0 and p[i, j] > hi or y[i, j] == 1 and p[i, j] < lo:
                suspects.append({"image": Path(df.iloc[i]["image_path"]).name, "label": lab,
                                 "given": int(y[i, j]), "model_probability": float(p[i, j])})
    suspects.sort(key=lambda s: -abs(s["model_probability"] - s["given"]))
    return {"model_version": version, "scanned": int(len(df)), "suspects": suspects[:50],
            "note": "Candidates for re-review only. NIH labels are NLP-mined and noisy; a disputed label is not proof of an error."}


# ---------------------------------------------------------------- research jobs
def _age_group(a) -> str:
    if pd.isna(a):
        return "unknown"
    a = float(a)
    return "<40" if a < 40 else "40-59" if a < 60 else "60+"


def run_global_test(rt, version: str | None = None, n: int = 1000) -> dict:
    """Final reporting on the held-out global test set (never used in training)."""
    model, temp, thr, version = _model_for(rt, version)
    df = rt._manifest("global_test")
    if len(df) > n:
        df = df.sample(n, random_state=0)
    ds = ChestXrayDataset(df.reset_index(drop=True), image_size=rt.image_size)  # no site effect: neutral scanner
    out = predict(model, DataLoader(ds, batch_size=32))
    p = sigmoid(out["logits"] / temp)
    res = compute_metrics(out["y"], p, thr)
    df = df.reset_index(drop=True)
    fairness = {}
    for col, fn in (("sex", lambda v: str(v)), ("age", _age_group)):
        groups = df[col].map(fn)
        for g in sorted(groups.unique()):
            idx = np.where(groups == g)[0]
            if len(idx) < 20:
                continue
            sub = compute_metrics(out["y"][idx], p[idx], thr)
            fairness[f"{col}:{g}"] = {"n": int(len(idx)), "mean_auroc": sub["mean_auroc"], "ece": sub["ece"]}
    report = {"n": res["n"], "mean_auroc": res["mean_auroc"], "mean_auprc": res["mean_auprc"], "ece": res["ece"],
              "per_class_auroc": {k: v["auroc"] for k, v in res["per_class"].items()},
              "per_class_sensitivity": {k: v["sensitivity"] for k, v in res["per_class"].items()},
              "per_class_specificity": {k: v["specificity"] for k, v in res["per_class"].items()},
              "fairness": fairness}
    try:
        rt.agg_post_json("/api/node/report", {"version": version, "kind": "global_test", "metrics": report}, kind="evaluation_metrics")
        report["reported_to_aggregator"] = True
    except Exception as exc:  # noqa: BLE001
        report["reported_to_aggregator"] = False
        log.warning("could not report: %s", exc)
    return {"version": version, **report}


def _bboxes(rt) -> pd.DataFrame:
    p = rt.node_dir / "manifests" / "bbox.csv"
    return pd.read_csv(p) if p.exists() else pd.DataFrame()


def run_xai_sanity(rt, version: str | None = None, n: int = 30) -> dict:
    model, _, _, version = _model_for(rt, version)
    val = pd.concat([rt._manifest("val"), rt._manifest("global_test")], ignore_index=True)
    val["name"] = val["image_path"].map(lambda p: Path(p).name)
    boxes = _bboxes(rt)
    loc = []
    if len(boxes):
        merged = boxes.merge(val[["name", "image_path"]], left_on="Image Index", right_on="name")
        merged = merged[merged["Finding Label"].isin(LABELS)].head(n)
        for _, r in merged.iterrows():
            img = Image.open(r["image_path"]).convert("L")
            w, h = img.size
            cams = explain_all(model, preprocess(img, rt.image_size)[None], out_size=64)["cams"]
            box = {"x": r["x"] / w, "y": r["y"] / h, "w": r["w"] / w, "h": r["h"] / h}
            loc.append({"label": r["Finding Label"], **localisation(cams[r["Finding Label"]]["cam"], box)})
    per_label: dict[str, dict] = {}
    for item in loc:
        d = per_label.setdefault(item["label"], {"n": 0, "hits": 0, "iou_sum": 0.0})
        d["n"] += 1
        d["hits"] += int(item["pointing_hit"])
        d["iou_sum"] += item["iou"]
    per_label_out = {k: {"n": v["n"], "pointing_game": v["hits"] / v["n"], "mean_iou": v["iou_sum"] / v["n"]}
                     for k, v in per_label.items()}
    pos = val[val[LABELS].sum(1) > 0].head(6)
    imgs = [preprocess(Image.open(p).convert("L"), rt.image_size)[None] for p in pos["image_path"]]
    idx = [int(np.argmax(r[LABELS].values)) for _, r in pos.iterrows()]
    rand = randomisation_test(model, imgs, idx) if imgs else {"mean_spearman": None, "n": 0, "passed": False}
    report = {
        "pointing_game": float(np.mean([x["pointing_hit"] for x in loc])) if loc else None,
        "mean_iou": float(np.mean([x["iou"] for x in loc])) if loc else None,
        "boxes_evaluated": len(loc),
        "per_label": per_label_out,
        "randomisation_spearman": rand["mean_spearman"],
        "randomisation_passed": rand["passed"],
        "randomisation_note": rand.get("interpretation", ""),
    }
    try:
        rt.agg_post_json("/api/node/report", {"version": version, "kind": "xai_sanity", "metrics": report}, kind="evaluation_metrics")
    except Exception as exc:  # noqa: BLE001
        log.warning("could not report: %s", exc)
    return {"version": version, **report}


def run_external(rt, version: str | None = None, n: int = 300) -> dict:
    """External validation. Uses CheXpert if mounted at <state>/external/chexpert;
    otherwise a SYNTHETIC shifted set (different generator seed + scanner)."""
    from ml.data.adapters import CheXpertAdapter, NIHAdapter
    from ml.data.synthetic import generate

    model, temp, thr, version = _model_for(rt, version)
    chexpert = rt.state_dir / "external" / "chexpert"
    if (chexpert / "valid.csv").exists():
        df, source = CheXpertAdapter(chexpert).load(), "CheXpert (validation split)"
    else:
        root = generate(rt.state_dir / "external" / "synthetic_shifted", n_images=n, seed=999)
        df, source = NIHAdapter(root).load(), "SYNTHETIC shifted set (no real external data mounted)"
    if len(df) > n:
        df = df.sample(n, random_state=0)
    effect = {"contrast": 0.8, "brightness": 0.06, "noise": 0.03, "blur": 0.6}
    ds = ChestXrayDataset(df.reset_index(drop=True), image_size=rt.image_size,
                          site_effect=effect if "SYNTHETIC" in source else None)
    out = predict(model, DataLoader(ds, batch_size=32))
    res = compute_metrics(out["y"], sigmoid(out["logits"] / temp), thr)
    report = {"source": source, "n": res["n"], "mean_auroc": res["mean_auroc"], "ece": res["ece"],
              "per_class_auroc": {k: v["auroc"] for k, v in res["per_class"].items()}}
    try:
        rt.agg_post_json("/api/node/report", {"version": version, "kind": "external_validation", "metrics": report}, kind="evaluation_metrics")
    except Exception as exc:  # noqa: BLE001
        log.warning("could not report: %s", exc)
    return {"version": version, **report}


def run_local_eval(rt, version: str | None = None, n: int = 600) -> dict:
    """Score a registry version on this node's own validation data (its own scanner).

    Gives per-site numbers for any version, the centralised baseline included.
    Only the scalar metrics are returned; nothing is sent to the aggregator.
    """
    model, _temp, _thr, version = _model_for(rt, version)
    df = rt.val_manifest()
    if len(df) > n:
        df = df.sample(n, random_state=0)
    ds = ChestXrayDataset.for_node(rt.node_dir, df.reset_index(drop=True), image_size=rt.image_size)
    out = predict(model, DataLoader(ds, batch_size=32))
    res = compute_metrics(out["y"], sigmoid(out["logits"]))
    release()
    return {"version": version, "node_id": rt.node_id, "n": res["n"], "mean_auroc": res["mean_auroc"],
            "mean_auprc": res["mean_auprc"], "per_class_auroc": {k: v["auroc"] for k, v in res["per_class"].items()}}


JOBS = {
    "local_eval": run_local_eval,
    "mia": run_mia,
    "label_errors": run_label_errors,
    "global_test": run_global_test,
    "xai_sanity": run_xai_sanity,
    "external": run_external,
}
HOSPITAL_JOBS = {"mia", "label_errors", "local_eval"}
RESEARCH_JOBS = {"global_test", "xai_sanity", "external", "mia", "local_eval"}


def load_manifest_safe(node_dir: Path, split: str) -> pd.DataFrame:
    try:
        return load_manifest(node_dir, split)
    except FileNotFoundError:
        return pd.DataFrame()
