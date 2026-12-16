"""RadioFed Flower strategy: pluggable (robust) aggregation, rogue scoring,
quarantine, transfer logging and per-site evaluation.

The strategy is framework glue only. Everything stateful (registry, database,
websocket events) lives behind ``StrategyHooks`` in the aggregator service.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Protocol

import numpy as np
from flwr.common import (
    EvaluateIns,
    EvaluateRes,
    FitIns,
    FitRes,
    GetPropertiesIns,
    Parameters,
    Scalar,
    ndarrays_to_parameters,
    parameters_to_ndarrays,
)
from flwr.server.client_manager import ClientManager
from flwr.server.client_proxy import ClientProxy
from flwr.server.strategy import Strategy

from ml.fl.aggregation import aggregate
from ml.fl.params import flatten
from ml.monitoring.rogue import score_updates

log = logging.getLogger(__name__)


class StrategyHooks(Protocol):
    def emit(self, event: dict) -> None: ...
    def quarantined(self) -> set[str]: ...
    def should_stop(self) -> bool: ...
    def wait_if_paused(self) -> None: ...
    def on_fit_round(self, server_round: int, params: list[np.ndarray], info: dict) -> None: ...
    def on_evaluate_round(self, server_round: int, info: dict) -> None: ...


@dataclass
class RunConfig:
    strategy: str = "fedavg"
    rounds: int = 3
    local_epochs: int = 1
    max_steps: int = 10
    lr: float = 1e-4
    batch_size: int = 16
    fraction_fit: float = 1.0
    min_clients: int = 2
    mu: float = 0.0
    trim_beta: float = 0.2
    krum_f: int = 1
    dp_enabled: bool = False
    dp_noise_multiplier: float = 1.0
    dp_clip: float = 1.0
    dp_budget: float = 10.0
    dp_delta: float = 1e-5
    attack_target: str = ""
    attack_type: str = ""
    auto_quarantine: bool = False
    expected_nodes: list[str] = field(default_factory=list)
    wait_timeout: int = 120

    @property
    def fedbn(self) -> bool:
        return self.strategy == "fedbn"

    def fit_config(self, server_round: int) -> dict[str, Scalar]:
        return {
            "round": server_round,
            "strategy": self.strategy,
            "local_epochs": self.local_epochs,
            "max_steps": self.max_steps,
            "lr": self.lr,
            "batch_size": self.batch_size,
            "mu": self.mu if self.strategy == "fedprox" else 0.0,
            "fedbn": self.fedbn,
            "dp_enabled": self.dp_enabled,
            "dp_noise_multiplier": self.dp_noise_multiplier,
            "dp_clip": self.dp_clip,
            "dp_budget": self.dp_budget,
            "dp_delta": self.dp_delta,
            "attack_target": self.attack_target,
            "attack_type": self.attack_type,
        }


class RadioFedStrategy(Strategy):
    def __init__(self, cfg: RunConfig, initial: list[np.ndarray], hooks: StrategyHooks):
        super().__init__()
        self.cfg = cfg
        self.hooks = hooks
        self.current = [np.asarray(a) for a in initial]
        self.node_of: dict[str, str] = {}  # flower cid -> node id

    # --- helpers ---------------------------------------------------------
    def _node(self, client: ClientProxy) -> str:
        if client.cid not in self.node_of:
            try:
                res = client.get_properties(GetPropertiesIns({}), timeout=30, group_id=None)
                self.node_of[client.cid] = str(res.properties.get("node_id", client.cid))
            except Exception:  # noqa: BLE001
                return client.cid
        return self.node_of[client.cid]

    def _sample(self, client_manager: ClientManager) -> list[ClientProxy]:
        client_manager.wait_for(self.cfg.min_clients, timeout=self.cfg.wait_timeout)
        n_avail = client_manager.num_available()
        n = max(self.cfg.min_clients, int(np.ceil(n_avail * self.cfg.fraction_fit)))
        return client_manager.sample(min(n, n_avail), min_num_clients=min(self.cfg.min_clients, n_avail))

    # --- Strategy API ----------------------------------------------------
    def initialize_parameters(self, client_manager: ClientManager) -> Parameters | None:
        return ndarrays_to_parameters(self.current)

    def configure_fit(self, server_round, parameters, client_manager):
        self.hooks.wait_if_paused()
        if self.hooks.should_stop():
            self.hooks.emit({"type": "status", "status": "stopping", "round": server_round})
            return []
        clients = self._sample(client_manager)
        size = sum(len(t) for t in parameters.tensors)
        self.hooks.emit({"type": "round_start", "round": server_round, "clients": len(clients)})
        ins = FitIns(parameters, self.cfg.fit_config(server_round))
        for c in clients:
            self.hooks.emit(
                {"type": "transfer", "direction": "send", "node_id": self._node(c), "round": server_round,
                 "bytes": size, "payload": "global_model", "ts": time.time()}
            )
        return [(c, ins) for c in clients]

    def aggregate_fit(self, server_round, results: list[tuple[ClientProxy, FitRes]], failures):
        quarantined = self.hooks.quarantined()
        global_flat = flatten(self.current)
        received = []
        for client, res in results:
            node = str(res.metrics.get("node_id", self._node(client)))
            self.node_of[client.cid] = node
            self.hooks.emit(
                {"type": "transfer", "direction": "receive", "node_id": node, "round": server_round,
                 "bytes": sum(len(t) for t in res.parameters.tensors), "payload": "model_update",
                 "ts": time.time()}
            )
            if res.num_examples <= 0 or res.metrics.get("skipped"):
                continue
            received.append((node, parameters_to_ndarrays(res.parameters), res.num_examples, dict(res.metrics)))
        if not received:
            self.hooks.on_fit_round(server_round, self.current, {"skipped": True, "failures": len(failures)})
            return ndarrays_to_parameters(self.current), {}

        deltas = [flatten(p) - global_flat for _, p, _, _ in received]
        scores = score_updates(deltas, [n for n, _, _, _ in received])
        auto = {s["node_id"] for s in scores if s["flagged"]} if self.cfg.auto_quarantine else set()
        excluded = quarantined | auto
        usable = [(p, n) for (node, p, n, _) in received if node not in excluded]
        used_nodes = [node for (node, _, _, _) in received if node not in excluded]
        if not usable:
            usable = [(self.current, 1)]
            used_nodes = []
        new, idx = aggregate(
            self.cfg.strategy, usable, beta=self.cfg.trim_beta, f=self.cfg.krum_f
        )
        selected = [used_nodes[i] for i in idx] if used_nodes else []
        self.current = [np.asarray(a, dtype=np.float32) for a in new]
        info = {
            "participants": [n for n, _, _, _ in received],
            "used": selected,
            "excluded": sorted(excluded & {n for n, _, _, _ in received}),
            "scores": scores,
            "client_metrics": {node: m for node, _, _, m in received},
            "num_examples": {node: n for node, _, n, _ in received},
            "failures": len(failures),
        }
        self.hooks.on_fit_round(server_round, self.current, info)
        return ndarrays_to_parameters(self.current), {"participants": len(received)}

    def configure_evaluate(self, server_round, parameters, client_manager):
        if self.hooks.should_stop():
            return []
        clients = client_manager.all().values()
        return [(c, EvaluateIns(parameters, {"round": server_round, "fedbn": self.cfg.fedbn})) for c in clients]

    def aggregate_evaluate(self, server_round, results: list[tuple[ClientProxy, EvaluateRes]], failures):
        per_site: dict[str, dict] = {}
        for client, res in results:
            node = str(res.metrics.get("node_id", self._node(client)))
            per_site[node] = {"loss": float(res.loss), "num_examples": res.num_examples, **dict(res.metrics)}
        total = sum(v["num_examples"] for v in per_site.values()) or 1
        loss = sum(v["loss"] * v["num_examples"] for v in per_site.values()) / total
        self.hooks.on_evaluate_round(server_round, {"per_site": per_site, "loss": loss, "failures": len(failures)})
        return loss, {}

    def evaluate(self, server_round, parameters):
        return None
