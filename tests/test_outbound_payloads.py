"""Acceptance: no image, DICOM or patient identifier leaves a hospital.

Runs a real local training round through the Flower client used in
production and inspects every outbound payload it produces.
"""

import re
from pathlib import Path

import numpy as np
import pandas as pd

from ml.data.partition import load_manifest
from ml.fl.client import RadioFedClient
from ml.fl.params import expected_shapes, get_parameters
from ml.models.densenet import build_model


class FakeCtx:
    def __init__(self, nodes: Path, node="hospital-a"):
        self.node_id = node
        self.node_dir = nodes / node
        self.image_size = 64
        self.is_research = False
        self.eval_max = 40
        self.sent: list[tuple] = []
        self.rounds = 0
        self.state = None

    def train_manifest(self):
        return load_manifest(self.node_dir, "train"), 0

    def val_manifest(self):
        return load_manifest(self.node_dir, "val")

    def participation_approved(self):
        return True

    def dp_rounds_released(self):
        return self.rounds

    def record_dp_release(self):
        self.rounds += 1

    def log_outbound(self, kind, nbytes, sha256, server_round, status, note=""):
        self.sent.append((kind, nbytes, sha256, status, note))

    def record_round(self, *a):
        pass

    def save_local_state(self, s):
        self.state = s

    def load_local_state(self):
        return self.state


def _patient_ids(nodes: Path) -> set[str]:
    ids = set()
    for p in nodes.rglob("*.csv"):
        df = pd.read_csv(p)
        if "patient_id" in df:
            ids |= set(df["patient_id"].astype(str))
        if "Image Index" in df:
            ids |= set(df["Image Index"].astype(str))
    return ids


def _assert_clean(params, metrics, model, fedbn, ids):
    shapes = expected_shapes(model, fedbn)
    assert [tuple(np.asarray(p).shape) for p in params] == shapes
    assert all(np.asarray(p).dtype.kind == "f" for p in params)
    for k, v in metrics.items():
        assert isinstance(v, (int, float, bool, str)), k
        if isinstance(v, str):
            assert v not in ids and not re.search(r"\.(png|jpe?g|dcm)$", v), f"identifier leaked in {k}"
            assert not v.startswith("SYNTHETIC-")


def test_fit_and_evaluate_send_only_weights_and_scalars(tiny_data):
    ids = _patient_ids(tiny_data["nodes"])
    model = build_model(pretrained=False)
    ctx = FakeCtx(tiny_data["nodes"])
    client = RadioFedClient(ctx)
    params = get_parameters(model)
    cfg = {"round": 1, "max_steps": 2, "batch_size": 8, "lr": 1e-4, "dp_enabled": True,
           "dp_noise_multiplier": 1.0, "dp_clip": 1.0, "dp_budget": 100.0}
    out, n, metrics = client.fit(params, cfg)
    assert n > 0
    _assert_clean(out, metrics, model, False, ids)
    assert metrics["eps_spent"] > 0
    loss, n_eval, emetrics = client.evaluate(out, {"round": 1})
    for k, v in emetrics.items():
        assert isinstance(v, (int, float, bool, str))
    kinds = {s[0] for s in ctx.sent}
    assert kinds <= {"model_update", "evaluation_metrics"}
    assert all(s[3] == "sent" for s in ctx.sent)


def test_fedbn_keeps_batchnorm_local(tiny_data):
    model = build_model(pretrained=False)
    client = RadioFedClient(FakeCtx(tiny_data["nodes"], "hospital-b"))
    params = get_parameters(model, fedbn=True)
    out, _, _ = client.fit(params, {"round": 1, "max_steps": 1, "batch_size": 8, "fedbn": True})
    assert len(out) == len(params) < len(get_parameters(model))


def test_dp_budget_stops_release(tiny_data):
    ctx = FakeCtx(tiny_data["nodes"], "hospital-c")
    ctx.rounds = 50
    client = RadioFedClient(ctx)
    params = get_parameters(build_model(pretrained=False))
    _, n, metrics = client.fit(params, {"round": 2, "dp_enabled": True, "dp_noise_multiplier": 1.0, "dp_budget": 5.0})
    assert n == 0 and metrics["skipped"] == "dp_budget_exhausted"


def test_held_node_does_not_train(tiny_data):
    ctx = FakeCtx(tiny_data["nodes"], "hospital-c")
    ctx.participation_approved = lambda: False
    _, n, metrics = RadioFedClient(ctx).fit(get_parameters(build_model(pretrained=False)), {"round": 1})
    assert n == 0 and metrics["skipped"] == "held_by_hospital_admin"
