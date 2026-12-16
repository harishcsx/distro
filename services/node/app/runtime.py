"""Node runtime: model management, inference worker, heartbeat, FL client.

Network direction is deliberately one-way (node -> aggregator). The node polls
the aggregator; hospitals never need to open an inbound port.
"""

from __future__ import annotations

import hashlib
import io
import json
import logging
import os
import threading
import time
import uuid
from pathlib import Path

import httpx
import numpy as np
import pandas as pd
import torch
from PIL import Image
from sqlalchemy import func, select

from ml.data.dataset import apply_site_effect, preprocess
from ml.data.partition import load_manifest
from ml.fl.dp import epsilon
from ml.fl.guard import check_outbound
from ml.inference import ModelBundle, Predictor
from ml.labels import LABELS, SEVERITY_RANK
from ml.memory import release
from ml.monitoring import drift as driftlib
from services.common.db import Database
from services.node.app.config import Settings
from services.node.app.models import (
    KV,
    Correction,
    InferenceLog,
    OutboundLog,
    Report,
    RoundLog,
    Study,
)

log = logging.getLogger("node.runtime")


MIN_DRIFT_SAMPLES = 20  # below this, drift statistics are noise; report 0


class NodeRuntime:
    def __init__(self, settings: Settings, db: Database):
        self.s = settings
        self.db = db
        self.node_id = settings.node_id
        self.node_dir = Path(settings.data_dir)
        self.state_dir = Path(settings.state_dir)
        self.image_size = settings.image_size
        self.is_research = settings.is_research
        self.eval_max = settings.eval_max
        (self.state_dir / "uploads").mkdir(parents=True, exist_ok=True)
        (self.state_dir / "models").mkdir(parents=True, exist_ok=True)
        self.predictor = Predictor(image_size=settings.image_size)
        self.model_lock = threading.RLock()
        self.model_version = "none"
        self.model_strategy = ""
        self.ref: dict = {}
        self.stop = threading.Event()
        self.fl_thread: threading.Thread | None = None
        self.joined_sessions: set[int] = set()
        self.last_heartbeat: dict = {}
        self.aggregator_online = False
        self.current_session: int | None = None
        self.inference_wakeup = threading.Event()

    # ------------------------------------------------------------------ kv
    def kv_get(self, key: str, default=None):
        with self.db.SessionLocal() as db:
            row = db.get(KV, key)
            return json.loads(row.value) if row else default

    def kv_set(self, key: str, value) -> None:
        with self.db.SessionLocal() as db:
            row = db.get(KV, key) or KV(key=key, value="null")
            row.value = json.dumps(value)
            db.add(row)
            db.commit()

    # ---------------------------------------------------- NodeContext (FL)
    def _manifest(self, split: str) -> pd.DataFrame:
        p = self.node_dir / "manifests" / f"{split}.csv"
        return load_manifest(self.node_dir, split) if p.exists() else pd.DataFrame(columns=["image_path", *LABELS])

    def val_manifest(self) -> pd.DataFrame:
        return self._manifest("val")

    def correction_labels(self) -> tuple[pd.DataFrame, int]:
        """Doctor-confirmed labels for local studies (feedback loop)."""
        rows, n_corr = [], 0
        with self.db.SessionLocal() as db:
            for st in db.scalars(select(Study)):
                rep = db.scalars(select(Report).where(Report.study_id == st.id).order_by(Report.id.desc())).first()
                corrs = list(db.scalars(select(Correction).where(Correction.study_id == st.id)))
                if rep is None and not corrs:
                    continue
                if rep is not None:
                    final = set(json.loads(rep.final_findings_json))
                else:
                    ai = json.loads(st.ai_json or "{}")
                    final = {f["label"] for f in ai.get("findings", []) if f["positive"]}
                    for c in corrs:
                        if c.verdict == "added" or (c.verdict == "disagree" and not c.ai_positive):
                            final.add(c.label)
                        elif c.verdict == "disagree" and c.ai_positive:
                            final.discard(c.label)
                n_corr += len(corrs) + (1 if rep else 0)
                row = {"image_path": str(self.resolve_image(st)), "patient_id": f"local-{st.id}"}
                row.update({lab: int(lab in final) for lab in LABELS})
                rows.append(row)
        return pd.DataFrame(rows), n_corr

    def train_manifest(self) -> tuple[pd.DataFrame, int]:
        base = self._manifest("train")
        extra, n_corr = self.correction_labels()
        if len(extra):
            base = pd.concat([base, extra], ignore_index=True)
        return base, n_corr

    def participation_approved(self) -> bool:
        return bool(self.kv_get("participation_approved", True))

    def dp_rounds_released(self) -> int:
        return int(self.kv_get("dp_rounds_released", 0))

    def record_dp_release(self) -> None:
        self.kv_set("dp_rounds_released", self.dp_rounds_released() + 1)

    def log_outbound(self, kind, nbytes, sha256, server_round, status, note="") -> None:
        with self.db.SessionLocal() as db:
            db.add(OutboundLog(kind=kind, destination=self.s.aggregator_url, bytes=nbytes, sha256=sha256,
                               round=server_round, status=status, note=note[:500]))
            db.commit()

    def record_round(self, server_round: int, phase: str, metrics: dict) -> None:
        if phase == "fit" and "dp_sigma" in metrics:
            self.kv_set("dp_last", {"sigma": metrics["dp_sigma"], "budget": metrics.get("eps_budget"),
                                    "eps": metrics.get("eps_spent")})
        with self.db.SessionLocal() as db:
            db.add(RoundLog(session_id=self.current_session, round=server_round, phase=phase,
                            metrics_json=json.dumps(metrics, default=float)))
            db.commit()

    def local_state_path(self) -> Path:
        return self.state_dir / "models" / "local_state.pt"

    def save_local_state(self, state: dict) -> None:
        torch.save(state, self.local_state_path())

    def load_local_state(self) -> dict | None:
        p = self.local_state_path()
        return torch.load(p, map_location="cpu", weights_only=True) if p.exists() else None

    # ---------------------------------------------------------- aggregator
    def _headers(self) -> dict:
        return {"X-Node-Id": self.node_id, "X-Node-Key": self.s.node_api_key}

    def _verify(self):
        """Pin the network CA for HTTPS to the aggregator (self-signed in simulation)."""
        ca = Path(self.s.certs_dir) / "ca.crt"
        if self.s.aggregator_url.startswith("https") and ca.exists():
            return str(ca)
        return True

    def agg_get(self, path: str, **kw):
        with httpx.Client(base_url=self.s.aggregator_url, timeout=60, verify=self._verify()) as c:
            r = c.get(path, headers=self._headers(), **kw)
            r.raise_for_status()
            return r

    def agg_post_json(self, path: str, payload: dict, kind: str = "heartbeat"):
        sha = check_outbound(kind, None, payload) if kind == "heartbeat" else ""
        body = json.dumps(payload, default=float).encode()
        with httpx.Client(base_url=self.s.aggregator_url, timeout=30, verify=self._verify()) as c:
            r = c.post(path, content=body, headers={**self._headers(), "Content-Type": "application/json"})
        if kind != "heartbeat":
            sha = hashlib.sha256(body).hexdigest()
            self.log_outbound(kind, len(body), sha, None, "sent" if r.status_code < 400 else "rejected")
        r.raise_for_status()
        return r.json()

    def heartbeat_payload(self) -> dict:
        with self.db.SessionLocal() as db:
            inf_count = db.scalar(select(func.count(InferenceLog.id))) or 0
        dp_last = self.kv_get("dp_last", {}) or {}
        d = self.drift_summary()
        payload = {
            "node_id": self.node_id,
            "status": "online",
            "dataset_count": int(len(self._manifest("train"))),
            "approved": self.participation_approved(),
            "version": self.model_version,
            "inference_count": int(inf_count),
            "cpu_percent": float(os.getloadavg()[0] * 100 / max(os.cpu_count() or 1, 1)),
            "gpu": "cuda" if torch.cuda.is_available() else "none",
        }
        if dp_last.get("sigma"):
            payload["eps_spent"] = float(epsilon(dp_last["sigma"], self.dp_rounds_released()))
            payload["eps_budget"] = float(dp_last.get("budget") or 0)
        payload.update({f"drift_{k}": v for k, v in d.items() if k in ("input_psi", "embedding_psi", "prediction_shift")})
        if d.get("agreement_rate") is not None:
            payload["agreement_rate"] = d["agreement_rate"]
        return payload

    def heartbeat_once(self) -> None:
        resp = self.agg_post_json("/api/node/heartbeat", self.heartbeat_payload())
        self.aggregator_online = True
        self.last_heartbeat = resp
        prod = resp.get("production")
        if prod and prod["version"] != self.model_version:
            self.sync_model(prod["version"], prod.get("calibration") or {})
        elif prod:
            self._apply_calibration(prod.get("calibration") or {})
        tr = resp.get("training", {})
        if tr.get("active") and tr.get("session_id") and self.participation_approved():
            sid = int(tr["session_id"])
            if sid not in self.joined_sessions and not (self.fl_thread and self.fl_thread.is_alive()):
                self.start_fl_client(sid, tr["fl_address"], bool(tr.get("tls")))

    def heartbeat_loop(self) -> None:
        while not self.stop.is_set():
            try:
                self.heartbeat_once()
            except Exception as exc:  # noqa: BLE001
                if self.aggregator_online:
                    log.warning("Aggregator unreachable: %s", exc)
                self.aggregator_online = False
            self.stop.wait(self.s.heartbeat_s)

    # ------------------------------------------------------------- FL client
    def start_fl_client(self, session_id: int, address: str, tls: bool) -> None:
        def run():
            import flwr as fl

            from ml.fl.client import RadioFedClient

            self.current_session = session_id
            certs = (Path(self.s.certs_dir) / "ca.crt").read_bytes() if tls else None
            log.info("Joining FL session %s at %s", session_id, address)
            try:
                fl.client.start_client(
                    server_address=address, client=RadioFedClient(self).to_client(),
                    root_certificates=certs, grpc_max_message_length=1024 * 1024 * 1024,
                    max_retries=3, max_wait_time=30,
                )
                self.joined_sessions.add(session_id)
                log.info("FL session %s finished", session_id)
                release()
            except Exception as exc:  # noqa: BLE001
                log.warning("FL client error: %s", exc)
                time.sleep(3)

        self.fl_thread = threading.Thread(target=run, daemon=True, name="fl-client")
        self.fl_thread.start()

    # ---------------------------------------------------------------- model
    def _apply_calibration(self, cal: dict) -> None:
        with self.model_lock:
            if cal.get("temperature"):
                self.predictor.bundle.temperature = float(cal["temperature"])
            if cal.get("thresholds"):
                self.predictor.bundle.thresholds = [float(t) for t in cal["thresholds"]]

    def sync_model(self, version: str, calibration: dict) -> None:
        path = self.state_dir / "models" / f"{version}.pt"
        meta = self.agg_get(f"/api/node/models/{version}").json()
        if not path.exists():
            r = self.agg_get(f"/api/node/models/{version}/weights")
            path.write_bytes(r.content)
        state = torch.load(path, map_location="cpu", weights_only=True)
        if meta.get("strategy") == "fedbn":
            local = self.load_local_state()
            if local:  # FedBN: keep this site's own BatchNorm statistics
                state.update({k: v for k, v in local.items() if ".norm" in k or k.startswith("norm")})
        bundle = ModelBundle(version=version, temperature=float(calibration.get("temperature", 1.0)),
                             thresholds=[float(t) for t in calibration.get("thresholds", [0.5] * len(LABELS))])
        with self.model_lock:
            self.predictor.load_state(state, bundle)
            self.model_version = version
            self.model_strategy = meta.get("strategy", "")
            self._build_reference()
        self.kv_set("model_version", version)
        self.kv_set("model_meta", {"strategy": meta.get("strategy", ""), "calibration": calibration})
        log.info("Loaded global model %s", version)
        self.inference_wakeup.set()

    def load_cached_model(self) -> None:
        """Serve the last synced model while the aggregator is unreachable."""
        version = self.kv_get("model_version")
        meta = self.kv_get("model_meta", {}) or {}
        path = self.state_dir / "models" / f"{version}.pt"
        if not version or not path.exists():
            return
        state = torch.load(path, map_location="cpu", weights_only=True)
        cal = meta.get("calibration", {})
        bundle = ModelBundle(version=version, temperature=float(cal.get("temperature", 1.0)),
                             thresholds=[float(t) for t in cal.get("thresholds", [0.5] * len(LABELS))])
        with self.model_lock:
            self.predictor.load_state(state, bundle)
            self.model_version = version
            self.model_strategy = meta.get("strategy", "")
            self._build_reference()

    def _build_reference(self, n: int = 40) -> None:
        """Reference distribution for OOD + drift, from local training images."""
        df = self._manifest("train")
        if not len(df):
            return
        sample = df.sample(min(n, len(df)), random_state=0)
        effect = self.site_effect()
        rng = np.random.default_rng(0)
        imgs = []
        for p in sample["image_path"]:
            im = Image.open(p).convert("L")
            imgs.append(apply_site_effect(im, effect, rng) if effect else im)
        self.predictor.fit_ood(imgs)
        with torch.no_grad():
            x = torch.stack([preprocess(im, self.image_size) for im in imgs])
            emb = self.predictor.model.embed(x).numpy()
            probs = torch.sigmoid(self.predictor.model.classifier(torch.from_numpy(emb)) /
                                  self.predictor.bundle.temperature).numpy()
        thr = np.array(self.predictor.bundle.thresholds)
        centred = emb - emb.mean(0)
        _, _, vt = np.linalg.svd(centred, full_matrices=False)
        self.ref = {
            "intensity": [float(np.asarray(im, dtype=np.float32).mean() / 255) for im in imgs],
            "pc1": vt[0],
            "emb_mean": emb.mean(0),
            "proj": (centred @ vt[0]).tolist(),
            "prevalence": (probs >= thr).mean(0).tolist(),
        }

    def site_effect(self) -> dict | None:
        p = self.node_dir / "site_effects.json"
        return json.loads(p.read_text()) if p.exists() else None

    # ------------------------------------------------------------ inference
    def resolve_image(self, st: Study) -> Path:
        p = Path(st.image_path)
        return p if p.is_absolute() else (self.state_dir / p if st.source == "upload" else self.node_dir / p)

    def load_study_image(self, st: Study) -> Image.Image:
        img = Image.open(self.resolve_image(st)).convert("L")
        if st.source == "incoming":
            effect = self.site_effect()
            if effect:  # the simulated scanner of this site
                img = apply_site_effect(img, effect, np.random.default_rng(int(hashlib.sha256(st.id.encode()).hexdigest()[:8], 16)))
        return img

    def infer_study(self, study_id: str) -> dict:
        with self.db.SessionLocal() as db:
            st = db.get(Study, study_id)
            img = self.load_study_image(st)
        with self.model_lock:
            version = self.model_version
            result = self.predictor.predict(img, with_cams=True)
            x = preprocess(img, self.image_size)[None]
            with torch.no_grad():
                emb = self.predictor.model.embed(x)[0].numpy()
        proj = float((emb - self.ref["emb_mean"]) @ self.ref["pc1"]) if self.ref else 0.0
        positives = [f["label"] for f in result["findings"] if f["positive"]]
        top = result["findings"][0]
        with self.db.SessionLocal() as db:
            st = db.get(Study, study_id)
            st.ai_json = json.dumps(result)
            st.ai_version = version
            st.urgency = result["urgency"]
            st.needs_review = result["needs_review"]
            st.top_finding = top["label"] if top["positive"] else ""
            st.top_probability = top["probability"]
            st.quality_issues = "; ".join(result["quality"]["issues"])
            st.ood = bool(result["ood"]["flagged"])
            db.add(InferenceLog(study_id=study_id, model_version=version,
                                mean_intensity=float(np.asarray(img, dtype=np.float32).mean() / 255),
                                embedding_proj=proj, positives_json=json.dumps(positives),
                                latency_ms=result["latency_ms"]))
            db.commit()
        return result

    def inference_worker(self) -> None:
        while not self.stop.is_set():
            try:
                if self.model_version == "none":
                    self.inference_wakeup.wait(5)
                    self.inference_wakeup.clear()
                    continue
                with self.db.SessionLocal() as db:
                    pending = [s.id for s in db.scalars(
                        select(Study).where(Study.ai_version != self.model_version, Study.status != "signed")
                        .order_by(Study.created_at).limit(5))]
                for sid in pending:
                    if self.stop.is_set():
                        break
                    if self.fl_thread and self.fl_thread.is_alive():
                        break  # training has priority for CPU
                    self.infer_study(sid)
                if pending:
                    release()
                if not pending or (self.fl_thread and self.fl_thread.is_alive()):
                    self.inference_wakeup.wait(5)
                    self.inference_wakeup.clear()
            except Exception:  # noqa: BLE001
                log.exception("inference worker error")
                time.sleep(5)

    # ---------------------------------------------------------------- drift
    def drift_summary(self) -> dict:
        if not self.ref:
            return {}
        with self.db.SessionLocal() as db:
            rows = list(db.scalars(select(InferenceLog).where(InferenceLog.model_version == self.model_version)
                                   .order_by(InferenceLog.id.desc()).limit(200)))
            verdicts = list(db.scalars(select(Correction).order_by(Correction.id.desc()).limit(200)))
        out: dict = {"inference_count": len(rows)}
        if len(rows) >= MIN_DRIFT_SAMPLES:
            out["input_psi"] = driftlib.psi_corrected(np.array(self.ref["intensity"]),
                                                      np.array([r.mean_intensity for r in rows]))
            out["embedding_psi"] = driftlib.psi_corrected(np.array(self.ref["proj"]),
                                                          np.array([r.embedding_proj for r in rows]))
            cur = np.zeros(len(LABELS))
            for r in rows:
                for lab in json.loads(r.positives_json):
                    cur[LABELS.index(lab)] += 1
            out["prediction_shift"] = driftlib.prevalence_shift(np.array(self.ref["prevalence"]), cur / len(rows))
            out["input_ks"] = driftlib.ks(np.array(self.ref["intensity"]), np.array([r.mean_intensity for r in rows]))
        else:
            out.update({"input_psi": 0.0, "embedding_psi": 0.0, "prediction_shift": 0.0})
        judged = [c for c in verdicts if c.verdict in ("agree", "disagree", "added")]
        out["agreement_rate"] = (sum(c.verdict == "agree" for c in judged) / len(judged)) if judged else None
        return out

    # -------------------------------------------------------------- seeding
    def seed_worklist(self) -> None:
        if self.is_research:
            return
        with self.db.SessionLocal() as db:
            if db.scalar(select(func.count(Study.id))):
                return
            df = self._manifest("incoming")
            if not len(df):
                return
            df = df.sample(min(self.s.worklist_size, len(df)), random_state=1)
            for i, (_, row) in enumerate(df.iterrows()):
                rel = os.path.relpath(row["image_path"], self.node_dir)
                db.add(Study(id=uuid.uuid4().hex[:12], accession=f"{self.node_id[-1].upper()}-{10000 + i}",
                             source="incoming", image_path=rel,
                             age=int(row["age"]) if pd.notna(row.get("age")) else None,
                             sex=row.get("sex") if pd.notna(row.get("sex")) else None,
                             view=row.get("view") if pd.notna(row.get("view")) else None))
            db.commit()

    def add_upload(self, img: Image.Image, meta: dict, user: str) -> Study:
        sid = uuid.uuid4().hex[:12]
        rel = Path("uploads") / f"{sid}.png"
        img.convert("L").save(self.state_dir / rel, format="PNG")  # re-encode: no EXIF/metadata survives
        with self.db.SessionLocal() as db:
            n = db.scalar(select(func.count(Study.id))) or 0
            st = Study(id=sid, accession=f"{self.node_id[-1].upper()}-U{n + 1:04d}", source="upload",
                       image_path=str(rel), view=meta.get("ViewPosition"), assigned_to=user)
            db.add(st)
            db.commit()
            return st

    def start_background(self) -> None:
        if self.s.disable_background:
            return
        try:
            self.load_cached_model()
        except Exception:  # noqa: BLE001
            log.exception("could not load cached model")
        for target, name in ((self.heartbeat_loop, "heartbeat"), (self.inference_worker, "inference")):
            threading.Thread(target=target, daemon=True, name=name).start()


def worklist_sort_key(st: Study):
    return (-st.urgency, -int(st.needs_review), st.created_at)


def image_bytes_to_pil(data: bytes) -> Image.Image:
    return Image.open(io.BytesIO(data))


__all__ = ["NodeRuntime", "worklist_sort_key", "image_bytes_to_pil", "SEVERITY_RANK"]
