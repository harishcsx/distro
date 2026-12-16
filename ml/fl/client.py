"""RadioFed Flower client: runs inside a hospital / research node container.

Only model weights and scalar metrics are returned to the server, and every
outbound payload passes ``ml.fl.guard.check_outbound`` first (fail closed).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import numpy as np
import pandas as pd
import torch
from flwr.client import NumPyClient
from torch.utils.data import DataLoader

from ml.data.dataset import ChestXrayDataset
from ml.fl.dp import clip_and_noise, epsilon
from ml.fl.guard import check_outbound
from ml.fl.params import expected_shapes, get_parameters, set_parameters, shared_keys
from ml.labels import LABELS
from ml.memory import release
from ml.models.calibration import choose_thresholds, fit_temperature, sigmoid
from ml.models.densenet import build_model
from ml.models.metrics import compute_metrics
from ml.models.train import TrainConfig, pos_weights, predict, train_local

log = logging.getLogger(__name__)


class NodeContext(Protocol):
    node_id: str
    node_dir: Path
    image_size: int
    is_research: bool
    eval_max: int

    def train_manifest(self) -> tuple[pd.DataFrame, int]: ...
    def val_manifest(self) -> pd.DataFrame: ...
    def participation_approved(self) -> bool: ...
    def dp_rounds_released(self) -> int: ...
    def record_dp_release(self) -> None: ...
    def log_outbound(self, kind: str, nbytes: int, sha256: str, server_round: int, status: str, note: str = "") -> None: ...
    def record_round(self, server_round: int, phase: str, metrics: dict) -> None: ...
    def save_local_state(self, state: dict) -> None: ...
    def load_local_state(self) -> dict | None: ...


@dataclass
class Attack:
    kind: str

    def labels(self, y: torch.Tensor) -> torch.Tensor:
        if self.kind == "label_flip":
            return 1.0 - y
        return y

    def poison_update(self, delta: list[np.ndarray], rng: np.random.Generator) -> list[np.ndarray]:
        if self.kind == "noise":
            return [d + rng.normal(0, 0.05, d.shape).astype(d.dtype) for d in delta]
        if self.kind == "label_flip":
            return [d * 5.0 for d in delta]  # boosted, as a real attacker would
        return delta


class RadioFedClient(NumPyClient):
    def __init__(self, ctx: NodeContext):
        self.ctx = ctx
        self.model = build_model(pretrained=False)
        local = ctx.load_local_state()
        if local:
            self.model.load_state_dict(local, strict=False)
        self.rng = np.random.default_rng()

    def get_properties(self, config):
        return {"node_id": self.ctx.node_id}

    def _send(self, kind: str, params: list[np.ndarray] | None, metrics: dict, server_round: int, fedbn: bool):
        shapes = expected_shapes(self.model, fedbn) if params is not None else None
        try:
            sha = check_outbound(kind, params, metrics, shapes)
        except Exception as exc:
            self.ctx.log_outbound(kind, 0, "", server_round, "blocked", str(exc))
            raise
        nbytes = int(sum(np.asarray(p).nbytes for p in (params or [])))
        self.ctx.log_outbound(kind, nbytes, sha, server_round, "sent")
        return params, metrics

    def fit(self, parameters, config):
        server_round = int(config.get("round", 0))
        fedbn = bool(config.get("fedbn", False))
        base = {"node_id": self.ctx.node_id, "round": server_round}
        if not self.ctx.participation_approved():
            m = {**base, "skipped": "held_by_hospital_admin"}
            self._send("model_update", parameters, m, server_round, fedbn)
            return parameters, 0, m
        dp = bool(config.get("dp_enabled", False))
        sigma = float(config.get("dp_noise_multiplier", 1.0))
        budget = float(config.get("dp_budget", 10.0))
        delta_dp = float(config.get("dp_delta", 1e-5))
        released = self.ctx.dp_rounds_released()
        if dp and epsilon(sigma, released + 1, delta_dp) > budget:
            m = {**base, "skipped": "dp_budget_exhausted", "eps_spent": epsilon(sigma, released, delta_dp)}
            self._send("model_update", parameters, m, server_round, fedbn)
            return parameters, 0, m

        set_parameters(self.model, parameters, fedbn)
        global_params = [np.asarray(p).copy() for p in parameters]
        manifest, corrections_used = self.ctx.train_manifest()
        ds = ChestXrayDataset.for_node(self.ctx.node_dir, manifest, image_size=self.ctx.image_size, augment=True)
        loader = DataLoader(ds, batch_size=int(config.get("batch_size", 16)), shuffle=True)
        attack = None
        if config.get("attack_target") == self.ctx.node_id and config.get("attack_type"):
            attack = Attack(str(config["attack_type"]))
            log.warning("SIMULATED ATTACK active on this node: %s", attack.kind)
        tcfg = TrainConfig(
            epochs=int(config.get("local_epochs", 1)),
            lr=float(config.get("lr", 1e-4)),
            batch_size=int(config.get("batch_size", 16)),
            fedprox_mu=float(config.get("mu", 0.0)),
            max_steps=int(config.get("max_steps", 0)) or None,
        )
        prox_ref = [p.detach().clone() for p in self.model.parameters()] if tcfg.fedprox_mu > 0 else None
        stats = train_local(
            self.model, loader, tcfg, pos_weight=pos_weights(ds.labels), global_params=prox_ref,
            label_transform=attack.labels if attack else None,
        )
        local = get_parameters(self.model, fedbn)
        delta = [loc - g for loc, g in zip(local, global_params)]
        if attack:
            delta = attack.poison_update(delta, self.rng)
        metrics = {**base, "train_loss": stats["train_loss"], "steps": stats["steps"],
                   "samples": stats["samples"], "seconds": stats["seconds"], "corrections_used": corrections_used}
        if dp:
            delta, pre_norm = clip_and_noise(delta, float(config.get("dp_clip", 1.0)), sigma, self.rng)
            self.ctx.record_dp_release()
            metrics.update({"eps_spent": epsilon(sigma, released + 1, delta_dp), "eps_budget": budget,
                            "dp_sigma": sigma, "dp_clip": float(config.get("dp_clip", 1.0)), "update_norm": pre_norm})
        else:
            metrics["update_norm"] = float(np.sqrt(sum(float((d.astype(np.float64) ** 2).sum()) for d in delta)))
        if attack:
            metrics["attack"] = attack.kind
        out = [(g + d).astype(np.float32) for g, d in zip(global_params, delta)]
        # Post-processing (does not weaken DP): BatchNorm variances must stay positive.
        for i, key in enumerate(shared_keys(self.model, fedbn)):
            if key.endswith("running_var"):
                out[i] = np.maximum(out[i], 1e-5)
        self.ctx.save_local_state({k: v.clone() for k, v in self.model.state_dict().items()})
        del loader, ds
        release()
        self.ctx.record_round(server_round, "fit", metrics)
        self._send("model_update", out, metrics, server_round, fedbn)
        return out, int(stats["samples"]), metrics

    def evaluate(self, parameters, config):
        server_round = int(config.get("round", 0))
        fedbn = bool(config.get("fedbn", False))
        set_parameters(self.model, parameters, fedbn)
        df = self.ctx.val_manifest()
        if self.ctx.eval_max and len(df) > self.ctx.eval_max:
            df = df.sample(self.ctx.eval_max, random_state=0)
        ds = ChestXrayDataset.for_node(self.ctx.node_dir, df, image_size=self.ctx.image_size)
        out = predict(self.model, DataLoader(ds, batch_size=32))
        logits, y = out["logits"], out["y"]
        p = sigmoid(logits)
        loss = float(-(y * np.log(np.clip(p, 1e-6, 1)) + (1 - y) * np.log(np.clip(1 - p, 1e-6, 1))).mean())
        metrics: dict = {"node_id": self.ctx.node_id, "round": server_round}
        if self.ctx.is_research and len(y):
            temp = fit_temperature(logits, y)
            pc = sigmoid(logits / temp)
            thr = choose_thresholds(y, pc)
            res = compute_metrics(y, pc, thr)
            metrics["temperature"] = temp
            for lab, t in zip(LABELS, thr):
                metrics[f"thr/{lab}"] = float(t)
        else:
            res = compute_metrics(y, p)
        metrics.update({"mean_auroc": res["mean_auroc"] or 0.0, "mean_auprc": res["mean_auprc"] or 0.0,
                        "ece": res["ece"], "n": res["n"]})
        for lab, v in res["per_class"].items():
            if v["auroc"] is not None:
                metrics[f"auroc/{lab}"] = v["auroc"]
        self.ctx.record_round(server_round, "evaluate", metrics)
        release()
        self._send("evaluation_metrics", None, metrics, server_round, fedbn)
        return loss, len(y), metrics
