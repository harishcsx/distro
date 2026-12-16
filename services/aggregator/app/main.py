"""Aggregator API: node registry, training control, model registry, monitoring."""

from __future__ import annotations

import os

os.environ.setdefault("FLWR_TELEMETRY_ENABLED", "0")  # no phone-home from hospital or aggregator

import asyncio
import json
import logging
import shutil
from contextlib import asynccontextmanager
from dataclasses import asdict, fields
from datetime import timedelta
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ml.fl.aggregation import STRATEGIES
from ml.fl.guard import OutboundViolation, check_outbound
from ml.fl.strategy import RunConfig
from ml.labels import LABELS
from services.aggregator.app import registry
from services.aggregator.app.config import settings
from services.aggregator.app.events import bus
from services.aggregator.app.fl_runner import FLRunner
from services.aggregator.app.models import (
    Alert,
    ClientRoundResult,
    DriftReport,
    ModelVersion,
    Node,
    TrainingSession,
    TransferEvent,
    User,
)
from services.common.audit import AuditLog, audit, verify_chain
from services.common.audit import to_dict as audit_dict
from services.common.db import Base, Database, utcnow
from services.common.logging import setup_logging
from services.common.security import (
    Principal,
    TokenService,
    hash_api_key,
    hash_password,
    keys_equal,
    make_auth_deps,
    new_api_key,
    verify_password,
)

setup_logging("aggregator")
log = logging.getLogger("aggregator")

settings.data_dir.mkdir(parents=True, exist_ok=True)
database = Database(settings.db_url)
tokens = TokenService(settings.jwt_secret, settings.node_id)
runner = FLRunner(database)
current_user, require = make_auth_deps(lambda: tokens)
admin_only = require("platform_admin")

NODE_DEFAULTS = {
    "hospital-a": ("hospital", "Hospital A (large, urban)"),
    "hospital-b": ("hospital", "Hospital B (mid-size)"),
    "hospital-c": ("hospital", "Hospital C (small, rural)"),
    "research-institute": ("research", "Research Institute"),
}


def get_db():
    yield from database.session()


def seed(db: Session) -> None:
    if not db.scalars(select(User).where(User.username == "admin")).first():
        db.add(User(username="admin", display_name="Platform Admin (Irynt)", role="platform_admin",
                    password_hash=hash_password(settings.admin_password)))
    for pair in filter(None, settings.node_keys.split(",")):
        nid, key = pair.split("=", 1)
        nid = nid.strip()
        kind, name = NODE_DEFAULTS.get(nid, ("hospital", nid))
        node = db.get(Node, nid)
        if node is None:
            db.add(Node(id=nid, kind=kind, display_name=name, api_key_hash=hash_api_key(key.strip())))
        else:
            node.api_key_hash = hash_api_key(key.strip())
    db.commit()
    registry.ensure_initial(db, settings.data_dir)
    import_baseline(db)


def import_baseline(db: Session) -> None:
    src = Path(settings.artifacts_dir) / "baseline"
    if not (src / "model.pt").exists():
        return
    meta = json.loads((src / "metrics.json").read_text()) if (src / "metrics.json").exists() else {}
    existing = db.get(ModelVersion, "baseline")
    if existing and existing.sha256 == registry.file_sha(src / "model.pt"):
        return
    dst = registry.registry_dir(settings.data_dir) / "baseline.pt"
    shutil.copy2(src / "model.pt", dst)
    mv = existing or ModelVersion(id="baseline")
    mv.strategy, mv.path, mv.sha256 = "centralised", str(dst), registry.file_sha(dst)
    mv.metrics_json = json.dumps(meta.get("metrics", {}))
    mv.calibration_json = json.dumps(meta.get("calibration", {}))
    mv.notes = "Centralised baseline on pooled training data (comparison only; never deployed by default)"
    mv.status = mv.status or "candidate"
    db.add(mv)
    db.commit()


@asynccontextmanager
async def lifespan(app: FastAPI):
    database.create_all(Base)
    with database.SessionLocal() as db:
        seed(db)
    yield
    runner.stop()


app = FastAPI(title="RadioFed Aggregator", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware, allow_origins=settings.cors_origins.split(","), allow_credentials=True,
    allow_methods=["*"], allow_headers=["*"],
)


# --------------------------------------------------------------------- health
@app.get("/health")
def health():
    return {"status": "ok", "node": settings.node_id, "training_active": runner.active}


# ----------------------------------------------------------------------- auth
class LoginIn(BaseModel):
    username: str
    password: str


class RefreshIn(BaseModel):
    refresh_token: str


def _principal(u: User) -> Principal:
    return Principal(u.username, u.role, settings.node_id, u.display_name)


@app.post("/api/auth/login")
def login(body: LoginIn, db: Session = Depends(get_db)):
    u = db.scalars(select(User).where(User.username == body.username)).first()
    if not u or not u.active or not verify_password(body.password, u.password_hash):
        audit(db, body.username, "-", "login_failed", settings.node_id)
        raise HTTPException(401, "Wrong username or password. Check the node you selected and try again.")
    audit(db, u.username, u.role, "login", settings.node_id)
    p = _principal(u)
    return {**tokens.issue(p), "user": asdict(p)}


@app.post("/api/auth/refresh")
def refresh(body: RefreshIn):
    p = tokens.decode(body.refresh_token, kind="refresh")
    return {**tokens.issue(p), "user": asdict(p)}


@app.get("/api/auth/me")
def me(user: Principal = Depends(current_user)):
    return asdict(user)


# ----------------------------------------------------------------------- nodes
def node_dict(n: Node) -> dict:
    online = bool(n.last_heartbeat and utcnow() - n.last_heartbeat < timedelta(seconds=settings.heartbeat_timeout_s))
    return {
        "id": n.id, "kind": n.kind, "display_name": n.display_name, "active": n.active,
        "quarantined": n.quarantined, "quarantine_reason": n.quarantine_reason,
        "online": online and n.active,
        "last_heartbeat": n.last_heartbeat.isoformat() + "Z" if n.last_heartbeat else None,
        "status": json.loads(n.status_json or "{}"), "eps_spent": n.eps_spent, "eps_budget": n.eps_budget,
    }


@app.get("/api/nodes")
def list_nodes(db: Session = Depends(get_db), user: Principal = Depends(admin_only)):
    return [node_dict(n) for n in db.scalars(select(Node).order_by(Node.id))]


class NodeIn(BaseModel):
    id: str = Field(pattern=r"^[a-z0-9-]{3,40}$")
    kind: str = Field(pattern=r"^(hospital|research)$")
    display_name: str


@app.post("/api/nodes")
def register_node(body: NodeIn, db: Session = Depends(get_db), user: Principal = Depends(admin_only)):
    if db.get(Node, body.id):
        raise HTTPException(409, "A node with this id already exists")
    key = new_api_key()
    db.add(Node(id=body.id, kind=body.kind, display_name=body.display_name, api_key_hash=hash_api_key(key)))
    db.commit()
    audit(db, user.username, user.role, "node_registered", body.id)
    return {"id": body.id, "api_key": key, "note": "Store this key in the node's .env now; it is shown only once."}


@app.post("/api/nodes/{node_id}/rotate-key")
def rotate_key(node_id: str, db: Session = Depends(get_db), user: Principal = Depends(admin_only)):
    n = db.get(Node, node_id) or _404("node")
    key = new_api_key()
    n.api_key_hash = hash_api_key(key)
    db.commit()
    audit(db, user.username, user.role, "node_key_rotated", node_id)
    return {"id": node_id, "api_key": key}


@app.delete("/api/nodes/{node_id}")
def deregister_node(node_id: str, db: Session = Depends(get_db), user: Principal = Depends(admin_only)):
    n = db.get(Node, node_id) or _404("node")
    n.active = False
    db.commit()
    audit(db, user.username, user.role, "node_deregistered", node_id)
    return node_dict(n)


@app.post("/api/nodes/{node_id}/activate")
def activate_node(node_id: str, db: Session = Depends(get_db), user: Principal = Depends(admin_only)):
    n = db.get(Node, node_id) or _404("node")
    n.active = True
    db.commit()
    audit(db, user.username, user.role, "node_activated", node_id)
    return node_dict(n)


class QuarantineIn(BaseModel):
    reason: str = ""


@app.post("/api/nodes/{node_id}/quarantine")
def quarantine(node_id: str, body: QuarantineIn, db: Session = Depends(get_db), user: Principal = Depends(admin_only)):
    n = db.get(Node, node_id) or _404("node")
    n.quarantined, n.quarantine_reason = True, body.reason or "Quarantined by platform admin"
    evidence = [json.loads(r.anomaly_json) for r in db.scalars(
        select(ClientRoundResult).where(ClientRoundResult.node_id == node_id)
        .order_by(ClientRoundResult.id.desc()).limit(3))]
    db.commit()
    audit(db, user.username, user.role, "node_quarantined", node_id, reason=n.quarantine_reason, evidence=evidence)
    bus.publish({"type": "quarantine", "node_id": node_id, "quarantined": True})
    return node_dict(n)


@app.post("/api/nodes/{node_id}/release")
def release(node_id: str, db: Session = Depends(get_db), user: Principal = Depends(admin_only)):
    n = db.get(Node, node_id) or _404("node")
    n.quarantined, n.quarantine_reason = False, ""
    db.commit()
    audit(db, user.username, user.role, "node_released", node_id)
    bus.publish({"type": "quarantine", "node_id": node_id, "quarantined": False})
    return node_dict(n)


def _404(what: str):
    raise HTTPException(404, f"{what} not found")


# ------------------------------------------------------- node-facing (API key)
def node_auth(x_node_id: str = Header(...), x_node_key: str = Header(...), db: Session = Depends(get_db)) -> Node:
    n = db.get(Node, x_node_id)
    if n is None or not keys_equal(n.api_key_hash, hash_api_key(x_node_key)):
        raise HTTPException(401, "Unknown node or bad API key")
    if not n.active:
        raise HTTPException(403, "Node is deregistered")
    return n


@app.post("/api/node/heartbeat")
def heartbeat(payload: dict, node: Node = Depends(node_auth), db: Session = Depends(get_db)):
    # The aggregator re-checks the node's payload with the same allow-list guard.
    try:
        check_outbound("heartbeat", None, payload)
    except OutboundViolation as exc:
        audit(db, node.id, "node", "heartbeat_rejected", node.id, reason=str(exc))
        raise HTTPException(422, f"Heartbeat rejected by payload guard: {exc}") from exc
    node.last_heartbeat = utcnow()
    node.status_json = json.dumps(payload)
    if "eps_spent" in payload:
        node.eps_spent = float(payload["eps_spent"] or 0)
        node.eps_budget = float(payload.get("eps_budget") or 0)
    _record_drift(db, node.id, payload)
    db.commit()
    prod = registry.production(db)
    sess = db.get(TrainingSession, runner.session_id) if runner.session_id else None
    return {
        "training": {
            "active": runner.active,
            "session_id": runner.session_id,
            "fl_address": settings.fl_public_address,
            "round": sess.current_round if sess else 0,
            "tls": settings.use_tls,
        },
        "production": {"version": prod.id, "sha256": prod.sha256,
                       "calibration": json.loads(prod.calibration_json or "{}")} if prod else None,
        "quarantined": node.quarantined,
    }


def _record_drift(db: Session, node_id: str, p: dict) -> None:
    if "drift_input_psi" not in p:
        return
    last = db.scalars(select(DriftReport).where(DriftReport.node_id == node_id).order_by(DriftReport.id.desc())).first()
    count = int(p.get("inference_count") or 0)
    if last and last.inference_count == count and utcnow() - last.ts < timedelta(minutes=10):
        return
    rep = DriftReport(node_id=node_id, input_psi=float(p.get("drift_input_psi") or 0),
                      embedding_psi=float(p.get("drift_embedding_psi") or 0),
                      prediction_shift=float(p.get("drift_prediction_shift") or 0),
                      agreement_rate=p.get("agreement_rate"), inference_count=count)
    db.add(rep)
    checks = [("input", rep.input_psi, 0.25), ("embedding", rep.embedding_psi, 0.25),
              ("prediction", rep.prediction_shift, 0.2)]
    if rep.agreement_rate is not None:
        checks.append(("performance", 1 - rep.agreement_rate, 0.3))
    for kind, value, thr in checks:
        if value > thr:
            recent = db.scalars(select(Alert).where(
                Alert.kind == "drift", Alert.node_id == node_id, Alert.acknowledged.is_(False),
                Alert.message.like(f"{kind.capitalize()} drift%"))).first()
            if not recent:
                db.add(Alert(kind="drift", severity="warning", node_id=node_id,
                             message=f"{kind.capitalize()} drift at {node_id}: {value:.2f} (threshold {thr})"))


@app.get("/api/node/models/{version}")
def node_model_meta(version: str, node: Node = Depends(node_auth), db: Session = Depends(get_db)):
    mv = db.get(ModelVersion, version) or _404("model version")
    return registry.to_dict(mv)


@app.get("/api/node/models/{version}/weights")
def node_model_weights(version: str, node: Node = Depends(node_auth), db: Session = Depends(get_db)):
    mv = db.get(ModelVersion, version) or _404("model version")
    return FileResponse(mv.path, media_type="application/octet-stream", filename=f"{version}.pt")


@app.get("/api/node/registry")
def node_registry(node: Node = Depends(node_auth), db: Session = Depends(get_db)):
    return [registry.to_dict(m) for m in db.scalars(select(ModelVersion).order_by(ModelVersion.created_at))]


@app.get("/api/node/rounds")
def node_rounds(node: Node = Depends(node_auth), db: Session = Depends(get_db)):
    """A node may see the global outcome of rounds and its own per-round rows only."""
    rows = db.scalars(select(ClientRoundResult).where(ClientRoundResult.node_id == node.id)
                      .order_by(ClientRoundResult.id.desc()).limit(200))
    return [_crr(r) for r in rows]


class ReportIn(BaseModel):
    version: str
    kind: str = Field(pattern=r"^(global_test|external_validation|xai_sanity|fairness)$")
    metrics: dict


@app.post("/api/node/report")
def node_report(body: ReportIn, node: Node = Depends(node_auth), db: Session = Depends(get_db)):
    if node.kind != "research":
        raise HTTPException(403, "Only the research node may submit evaluation reports")
    _check_nested_scalars(body.metrics)
    mv = db.get(ModelVersion, body.version) or _404("model version")
    m = json.loads(mv.metrics_json or "{}")
    m[body.kind] = body.metrics
    mv.metrics_json = json.dumps(m)
    db.commit()
    audit(db, node.id, "node", f"report_{body.kind}", body.version)
    return {"ok": True}


def _check_nested_scalars(obj, depth: int = 0) -> None:
    if depth > 4:
        raise HTTPException(422, "Report too deeply nested")
    if isinstance(obj, dict):
        for k, v in obj.items():
            if not isinstance(k, str) or len(k) > 64:
                raise HTTPException(422, "Bad report key")
            _check_nested_scalars(v, depth + 1)
    elif isinstance(obj, list):
        if len(obj) > 64:
            raise HTTPException(422, "Report list too long")
        for v in obj:
            _check_nested_scalars(v, depth + 1)
    elif not (obj is None or isinstance(obj, (int, float, bool)) or (isinstance(obj, str) and len(obj) <= 120)):
        raise HTTPException(422, "Reports may only contain scalar metrics")


# -------------------------------------------------------------------- training
class TrainingIn(BaseModel):
    strategy: str = "fedavg"
    rounds: int = Field(3, ge=1, le=100)
    local_epochs: int = Field(1, ge=1, le=20)
    max_steps: int = Field(10, ge=0, le=100000)
    lr: float = Field(1e-4, gt=0, le=1)
    batch_size: int = Field(16, ge=1, le=256)
    fraction_fit: float = Field(1.0, gt=0, le=1)
    min_clients: int = Field(2, ge=1, le=50)
    mu: float = Field(0.01, ge=0, le=10)
    trim_beta: float = Field(0.2, ge=0, lt=0.5)
    krum_f: int = Field(1, ge=0, le=10)
    dp_enabled: bool = False
    dp_noise_multiplier: float = Field(1.0, ge=0)
    dp_clip: float = Field(1.0, gt=0)
    dp_budget: float = Field(10.0, gt=0)
    attack_target: str = ""
    attack_type: str = Field("", pattern=r"^(|label_flip|noise)$")
    auto_quarantine: bool = False


@app.post("/api/training/start")
def training_start(body: TrainingIn, db: Session = Depends(get_db), user: Principal = Depends(admin_only)):
    if body.strategy not in STRATEGIES:
        raise HTTPException(422, f"Unknown strategy. Choose one of: {', '.join(STRATEGIES)}")
    valid = {f.name for f in fields(RunConfig)}
    cfg = RunConfig(**{k: v for k, v in body.model_dump().items() if k in valid})
    try:
        sid = runner.start(cfg, user.username)
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc
    audit(db, user.username, user.role, "training_started", f"session-{sid}", config=body.model_dump())
    if body.attack_target:
        audit(db, user.username, user.role, "attack_simulation_enabled", body.attack_target, type=body.attack_type)
    return {"session_id": sid}


@app.post("/api/training/{action}")
def training_action(action: str, db: Session = Depends(get_db), user: Principal = Depends(admin_only)):
    if action not in ("pause", "resume", "stop"):
        raise HTTPException(404, "Unknown action")
    if not runner.active:
        raise HTTPException(409, "No training session is running")
    getattr(runner, action)()
    audit(db, user.username, user.role, f"training_{action}", f"session-{runner.session_id}")
    return {"ok": True}


def _session_dict(s: TrainingSession) -> dict:
    return {"id": s.id, "created_at": s.created_at.isoformat() + "Z",
            "finished_at": s.finished_at.isoformat() + "Z" if s.finished_at else None,
            "status": s.status, "config": json.loads(s.config_json), "started_by": s.started_by,
            "base_version": s.base_version, "current_round": s.current_round, "error": s.error}


@app.get("/api/training/status")
def training_status(db: Session = Depends(get_db), user: Principal = Depends(admin_only)):
    s = db.get(TrainingSession, runner.session_id) if runner.session_id else db.scalars(
        select(TrainingSession).order_by(TrainingSession.id.desc())).first()
    return {"active": runner.active, "paused": runner.pause_flag.is_set(),
            "session": _session_dict(s) if s else None, "events": bus.since(max(0, bus.last_seq - 50))}


@app.get("/api/training/sessions")
def training_sessions(db: Session = Depends(get_db), user: Principal = Depends(admin_only)):
    return [_session_dict(s) for s in db.scalars(select(TrainingSession).order_by(TrainingSession.id.desc()).limit(50))]


def _crr(r: ClientRoundResult) -> dict:
    return {"session_id": r.session_id, "round": r.round, "node_id": r.node_id, "num_examples": r.num_examples,
            "used": r.used, "flagged": r.flagged, "anomaly": json.loads(r.anomaly_json or "{}"),
            "metrics": json.loads(r.metrics_json or "{}"), "eval": json.loads(r.eval_json or "{}")}


@app.get("/api/training/rounds")
def training_rounds(session_id: int | None = None, db: Session = Depends(get_db), user: Principal = Depends(admin_only)):
    q = select(ClientRoundResult).order_by(ClientRoundResult.session_id.desc(), ClientRoundResult.round)
    if session_id:
        q = q.where(ClientRoundResult.session_id == session_id)
    return [_crr(r) for r in db.scalars(q.limit(500))]


@app.get("/api/transfers")
def transfers(session_id: int | None = None, limit: int = Query(200, le=2000),
              db: Session = Depends(get_db), user: Principal = Depends(admin_only)):
    q = select(TransferEvent).order_by(TransferEvent.id.desc())
    if session_id:
        q = q.where(TransferEvent.session_id == session_id)
    return [{"ts": t.ts.isoformat() + "Z", "session_id": t.session_id, "round": t.round, "node_id": t.node_id,
             "direction": t.direction, "payload": t.payload, "bytes": t.bytes}
            for t in db.scalars(q.limit(limit))]


# -------------------------------------------------------------------- registry
@app.get("/api/registry")
def registry_list(db: Session = Depends(get_db), user: Principal = Depends(admin_only)):
    return [registry.to_dict(m) for m in db.scalars(select(ModelVersion).order_by(ModelVersion.created_at.desc()))]


@app.get("/api/registry/{version}")
def registry_get(version: str, db: Session = Depends(get_db), user: Principal = Depends(admin_only)):
    return registry.to_dict(db.get(ModelVersion, version) or _404("model version"))


@app.post("/api/registry/{version}/promote")
def registry_promote(version: str, db: Session = Depends(get_db), user: Principal = Depends(admin_only)):
    prev = registry.production(db)
    try:
        mv = registry.promote(db, version)
    except KeyError:
        _404("model version")
    audit(db, user.username, user.role, "model_promoted", version, previous=prev.id if prev else None)
    bus.publish({"type": "model_promoted", "version": version})
    return registry.to_dict(mv)


@app.post("/api/registry/{version}/rollback")
def registry_rollback(version: str, db: Session = Depends(get_db), user: Principal = Depends(admin_only)):
    prev = registry.production(db)
    try:
        mv = registry.promote(db, version)
    except KeyError:
        _404("model version")
    audit(db, user.username, user.role, "model_rollback", version, previous=prev.id if prev else None)
    bus.publish({"type": "model_promoted", "version": version, "rollback": True})
    return registry.to_dict(mv)


class CalibrationIn(BaseModel):
    temperature: float | None = Field(None, gt=0.05, lt=20)
    thresholds: dict[str, float] | None = None


@app.post("/api/registry/{version}/calibration")
def registry_calibration(version: str, body: CalibrationIn, db: Session = Depends(get_db),
                         user: Principal = Depends(admin_only)):
    mv = db.get(ModelVersion, version) or _404("model version")
    cal = json.loads(mv.calibration_json or "{}")
    cal.setdefault("thresholds", [0.5] * len(LABELS))
    if body.temperature is not None:
        cal["temperature"] = body.temperature
    for lab, t in (body.thresholds or {}).items():
        if lab not in LABELS or not 0 < t < 1:
            raise HTTPException(422, f"Bad threshold for {lab}")
        cal["thresholds"][LABELS.index(lab)] = t
    cal["source"] = f"manual override by {user.username}"
    mv.calibration_json = json.dumps(cal)
    db.commit()
    audit(db, user.username, user.role, "calibration_updated", version, **body.model_dump())
    return registry.to_dict(mv)


# ------------------------------------------------------------------ monitoring
@app.get("/api/alerts")
def alerts(include_ack: bool = False, db: Session = Depends(get_db), user: Principal = Depends(admin_only)):
    q = select(Alert).order_by(Alert.id.desc()).limit(200)
    if not include_ack:
        q = q.where(Alert.acknowledged.is_(False))
    return [{"id": a.id, "ts": a.ts.isoformat() + "Z", "kind": a.kind, "severity": a.severity,
             "node_id": a.node_id, "message": a.message, "acknowledged": a.acknowledged} for a in db.scalars(q)]


@app.post("/api/alerts/{alert_id}/ack")
def ack_alert(alert_id: int, db: Session = Depends(get_db), user: Principal = Depends(admin_only)):
    a = db.get(Alert, alert_id) or _404("alert")
    a.acknowledged = True
    db.commit()
    audit(db, user.username, user.role, "alert_acknowledged", str(alert_id))
    return {"ok": True}


@app.get("/api/drift")
def drift(db: Session = Depends(get_db), user: Principal = Depends(admin_only)):
    out: dict[str, list] = {}
    for r in db.scalars(select(DriftReport).order_by(DriftReport.id.desc()).limit(500)):
        out.setdefault(r.node_id, []).append({
            "ts": r.ts.isoformat() + "Z", "input_psi": r.input_psi, "embedding_psi": r.embedding_psi,
            "prediction_shift": r.prediction_shift, "agreement_rate": r.agreement_rate,
            "inference_count": r.inference_count})
    return {k: list(reversed(v)) for k, v in out.items()}


@app.get("/api/audit")
def audit_log(limit: int = Query(200, le=2000), db: Session = Depends(get_db), user: Principal = Depends(admin_only)):
    rows = db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(limit))
    return {"chain_valid": verify_chain(db), "entries": [audit_dict(e) for e in rows]}


@app.get("/api/overview")
def overview(db: Session = Depends(get_db), user: Principal = Depends(admin_only)):
    prod = registry.production(db)
    return {
        "nodes": [node_dict(n) for n in db.scalars(select(Node).order_by(Node.id))],
        "production": registry.to_dict(prod) if prod else None,
        "versions": db.scalar(select(func.count(ModelVersion.id))),
        "open_alerts": db.scalar(select(func.count(Alert.id)).where(Alert.acknowledged.is_(False))),
        "training_active": runner.active,
        "session_id": runner.session_id,
    }


# ------------------------------------------------------------------- websocket
@app.websocket("/api/ws")
async def ws(websocket: WebSocket, token: str = Query(...), since: int = 0):
    try:
        user = tokens.decode(token)
    except HTTPException:
        await websocket.close(code=4401)
        return
    if user.role != "platform_admin":
        await websocket.close(code=4403)
        return
    await websocket.accept()
    seq = since
    try:
        while True:
            for e in bus.since(seq):
                await websocket.send_text(json.dumps(e, default=str))
                seq = e["seq"]
            await asyncio.sleep(0.4)
    except (WebSocketDisconnect, RuntimeError):
        return
