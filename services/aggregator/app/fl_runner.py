"""Runs one federated training session at a time on a background thread.

The Flower gRPC server listens on ``settings.fl_address``. Nodes learn that a
session is open from their heartbeat response (pull model: hospitals never
need to accept inbound connections) and dial in with their Flower client.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from dataclasses import asdict
from pathlib import Path

import flwr as fl
import numpy as np
from sqlalchemy import select

from ml.fl.strategy import RadioFedStrategy, RunConfig
from ml.labels import LABELS
from services.aggregator.app import registry
from services.aggregator.app.config import settings
from services.aggregator.app.events import bus
from services.aggregator.app.models import (
    Alert,
    ClientRoundResult,
    ModelVersion,
    Node,
    TrainingSession,
    TransferEvent,
)
from services.common.db import Database, utcnow

log = logging.getLogger(__name__)


def _mean(vals):
    vals = [v for v in vals if v is not None]
    return float(np.mean(vals)) if vals else None


class Hooks:
    def __init__(self, runner: FLRunner, session_id: int, cfg: RunConfig, base_version: str):
        self.r = runner
        self.sid = session_id
        self.cfg = cfg
        self.parent = base_version
        self.round_eps: dict[str, float] = {}

    def emit(self, event: dict) -> None:
        event = {"session_id": self.sid, **event}
        bus.publish(event)
        if event.get("type") == "transfer":
            with self.r.db.SessionLocal() as db:
                db.add(TransferEvent(session_id=self.sid, round=event["round"], node_id=event["node_id"],
                                     direction=event["direction"], payload=event["payload"], bytes=event["bytes"]))
                db.commit()

    def quarantined(self) -> set[str]:
        with self.r.db.SessionLocal() as db:
            return {n.id for n in db.scalars(select(Node)) if n.quarantined or not n.active}

    def should_stop(self) -> bool:
        return self.r.stop_flag.is_set()

    def wait_if_paused(self) -> None:
        if self.r.pause_flag.is_set():
            self.r._set_status("paused")
            bus.publish({"type": "status", "status": "paused", "session_id": self.sid})
            while self.r.pause_flag.is_set() and not self.r.stop_flag.is_set():
                time.sleep(0.5)
            if not self.r.stop_flag.is_set():
                self.r._set_status("running")
                bus.publish({"type": "status", "status": "running", "session_id": self.sid})

    def version_id(self, server_round: int) -> str:
        return f"s{self.sid}-r{server_round}"

    def on_fit_round(self, server_round: int, params: list[np.ndarray], info: dict) -> None:
        with self.r.db.SessionLocal() as db:
            sess = db.get(TrainingSession, self.sid)
            sess.current_round = server_round
            if info.get("skipped"):
                db.commit()
                bus.publish({"type": "round_skipped", "round": server_round, "session_id": self.sid})
                return
            for s in info["scores"]:
                nid = s["node_id"]
                m = info["client_metrics"].get(nid, {})
                if "eps_spent" in m:
                    self.round_eps[nid] = float(m["eps_spent"])
                    node = db.get(Node, nid)
                    if node:
                        node.eps_spent = float(m["eps_spent"])
                        node.eps_budget = float(m.get("eps_budget", 0))
                db.add(ClientRoundResult(
                    session_id=self.sid, round=server_round, node_id=nid,
                    num_examples=int(info["num_examples"].get(nid, 0)),
                    used=nid in info["used"], flagged=s["flagged"],
                    anomaly_json=json.dumps(s), metrics_json=json.dumps(m, default=float),
                ))
                if s["flagged"]:
                    db.add(Alert(kind="rogue", severity="critical", node_id=nid,
                                 message=f"Round {server_round}: suspicious update from {nid}: "
                                         + "; ".join(s["reasons"])))
            parent_state = None
            if self.cfg.fedbn:
                try:
                    parent_state = registry.load_state(db, self.parent)
                except KeyError:
                    parent_state = None
            state = registry.params_to_state(params, self.cfg.fedbn, parent_state)
            vid = self.version_id(server_round)
            prev_cal = {}
            parent_mv = db.get(ModelVersion, self.parent)
            if parent_mv:
                prev_cal = json.loads(parent_mv.calibration_json or "{}")
            registry.save_version(
                db, settings.data_dir, vid, state, self.cfg.strategy, session_id=self.sid,
                round_=server_round, parent=self.parent,
                participants_json=info["participants"], excluded_json=info["excluded"],
                eps_json=self.round_eps, calibration_json=prev_cal or {"temperature": 1.0, "thresholds": [0.5] * len(LABELS)},
                notes=f"{self.cfg.strategy}; used={','.join(info['used'])}",
            )
            self.parent = vid
            db.commit()
        bus.publish({"type": "round_aggregated", "round": server_round, "session_id": self.sid,
                     "version": vid, "used": info["used"], "excluded": info["excluded"],
                     "scores": info["scores"]})

    def on_evaluate_round(self, server_round: int, info: dict) -> None:
        per_site = info["per_site"]
        vid = self.version_id(server_round)
        with self.r.db.SessionLocal() as db:
            mv = db.get(ModelVersion, vid)
            for nid, m in per_site.items():
                row = db.scalars(select(ClientRoundResult).where(
                    ClientRoundResult.session_id == self.sid, ClientRoundResult.round == server_round,
                    ClientRoundResult.node_id == nid)).first()
                if row is None:
                    row = ClientRoundResult(session_id=self.sid, round=server_round, node_id=nid, used=False)
                    db.add(row)
                row.eval_json = json.dumps(m, default=float)
            if mv is not None:
                per_class = {lab: _mean([m.get(f"auroc/{lab}") for m in per_site.values()]) for lab in LABELS}
                research = per_site.get("research-institute", {})
                metrics = {
                    "mean_auroc": _mean([m.get("mean_auroc") for m in per_site.values()]),
                    "per_class_auroc": per_class,
                    "per_site": {nid: {"mean_auroc": m.get("mean_auroc"), "ece": m.get("ece"),
                                       "loss": m.get("loss"), "n": m.get("num_examples"),
                                       "per_class": {lab: m.get(f"auroc/{lab}") for lab in LABELS}}
                                 for nid, m in per_site.items()},
                    "research_val_auroc": research.get("mean_auroc"),
                    "loss": info["loss"],
                }
                mv.metrics_json = json.dumps(metrics)
                if "temperature" in research:
                    mv.calibration_json = json.dumps({
                        "temperature": research["temperature"],
                        "thresholds": [float(research.get(f"thr/{lab}", 0.5)) for lab in LABELS],
                        "source": "research-institute validation slice",
                    })
                db.commit()
                self.r.mlflow_log(vid, server_round, metrics)
        bus.publish({"type": "round_evaluated", "round": server_round, "session_id": self.sid,
                     "version": vid, "per_site": {k: v.get("mean_auroc") for k, v in per_site.items()}})


class FLRunner:
    def __init__(self, db: Database):
        self.db = db
        self.thread: threading.Thread | None = None
        self.session_id: int | None = None
        self.stop_flag = threading.Event()
        self.pause_flag = threading.Event()
        self.cfg: RunConfig | None = None

    @property
    def active(self) -> bool:
        return self.thread is not None and self.thread.is_alive()

    def _set_status(self, status: str, error: str = "") -> None:
        if self.session_id is None:
            return
        with self.db.SessionLocal() as db:
            s = db.get(TrainingSession, self.session_id)
            s.status = status
            if error:
                s.error = error
            if status in ("done", "stopped", "failed"):
                s.finished_at = utcnow()
            db.commit()

    def start(self, cfg: RunConfig, user: str) -> int:
        if self.active:
            raise RuntimeError("A training session is already running")
        with self.db.SessionLocal() as db:
            base = registry.production(db) or registry.ensure_initial(db, settings.data_dir)
            sess = TrainingSession(config_json=json.dumps(asdict(cfg)), started_by=user,
                                   status="running", base_version=base.id)
            db.add(sess)
            db.commit()
            sid = sess.id
            state = registry.load_state(db, base.id)
        self.session_id, self.cfg = sid, cfg
        self.stop_flag.clear()
        self.pause_flag.clear()
        initial = registry.state_to_params(state, cfg.fedbn)
        hooks = Hooks(self, sid, cfg, base.id)
        strategy = RadioFedStrategy(cfg, initial, hooks)
        self.thread = threading.Thread(target=self._run, args=(strategy, cfg), daemon=True, name=f"fl-session-{sid}")
        self.thread.start()
        bus.publish({"type": "status", "status": "running", "session_id": sid, "config": asdict(cfg)})
        return sid

    def _certs(self):
        if not settings.use_tls:
            return None
        d = Path(settings.certs_dir)
        return ((d / "ca.crt").read_bytes(), (d / "server.crt").read_bytes(), (d / "server.key").read_bytes())

    def _run(self, strategy: RadioFedStrategy, cfg: RunConfig) -> None:
        try:
            # Flower installs SIGINT/SIGTERM handlers, which only works on the
            # main thread; the API process owns signals, so skip them here.
            import flwr.compat.server.app as flwr_compat_app

            flwr_compat_app.register_signal_handlers = lambda *a, **k: None
            fl.server.start_server(
                server_address=settings.fl_address,
                config=fl.server.ServerConfig(num_rounds=cfg.rounds, round_timeout=1800),
                strategy=strategy,
                certificates=self._certs(),
                grpc_max_message_length=1024 * 1024 * 1024,
            )
            self._set_status("stopped" if self.stop_flag.is_set() else "done")
            bus.publish({"type": "status", "status": "done", "session_id": self.session_id})
        except Exception as exc:  # noqa: BLE001
            log.exception("FL session failed")
            self._set_status("failed", str(exc))
            bus.publish({"type": "status", "status": "failed", "error": str(exc), "session_id": self.session_id})

    def pause(self) -> None:
        self.pause_flag.set()

    def resume(self) -> None:
        self.pause_flag.clear()

    def stop(self) -> None:
        self.stop_flag.set()
        self.pause_flag.clear()

    def mlflow_log(self, version: str, server_round: int, metrics: dict) -> None:
        if not settings.mlflow_uri:
            return
        try:
            import mlflow

            mlflow.set_tracking_uri(settings.mlflow_uri)
            mlflow.set_experiment("radiofed-federated")
            with mlflow.start_run(run_name=version):
                mlflow.log_param("session", self.session_id)
                mlflow.log_param("strategy", self.cfg.strategy if self.cfg else "")
                if metrics.get("mean_auroc") is not None:
                    mlflow.log_metric("mean_auroc", metrics["mean_auroc"], step=server_round)
                mlflow.log_metric("loss", metrics["loss"], step=server_round)
        except Exception as exc:  # noqa: BLE001
            log.warning("MLflow logging failed: %s", exc)
