"""Node API (one per hospital / research institute). All data stays on this node."""

from __future__ import annotations

import os

os.environ.setdefault("FLWR_TELEMETRY_ENABLED", "0")  # no phone-home from hospital or aggregator

import io
import json
import logging
from collections import Counter
from contextlib import asynccontextmanager
from dataclasses import asdict

import numpy as np
import torch
from fastapi import Depends, FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ml.data.dicom import is_dicom, read_dicom
from ml.fl.dp import epsilon
from ml.labels import LABELS
from services.common.audit import AuditLog, audit, verify_chain
from services.common.audit import to_dict as audit_dict
from services.common.db import Base, Database, utcnow
from services.common.logging import setup_logging
from services.common.security import Principal, TokenService, hash_password, make_auth_deps, verify_password
from services.node.app import jobs
from services.node.app.config import settings
from services.node.app.models import (
    Correction,
    InferenceLog,
    Job,
    OutboundLog,
    Report,
    RoundLog,
    Study,
    User,
)
from services.node.app.pdf import build_report
from services.node.app.runtime import NodeRuntime, worklist_sort_key

setup_logging(settings.node_id)
log = logging.getLogger("node")
torch.set_num_threads(max(1, settings.torch_threads))

settings.state_dir.mkdir(parents=True, exist_ok=True)
database = Database(settings.db_url)
tokens = TokenService(settings.jwt_secret, settings.node_id)
rt = NodeRuntime(settings, database)
current_user, require = make_auth_deps(lambda: tokens)
doctor_only = require("doctor")
clinical = require("doctor", "hospital_admin")
hadmin = require("hospital_admin")
researcher = require("researcher")
any_admin = require("hospital_admin", "researcher")

MAX_UPLOAD = 40 * 1024 * 1024


def get_db():
    yield from database.session()


def seed_users(db: Session) -> None:
    letter = settings.node_id[-1].upper()
    if settings.is_research:
        users = [("researcher", "Research Scientist", "researcher"),
                 ("research.admin", "Research Node Administrator", "hospital_admin")]
    else:
        users = [(f"doctor.{letter.lower()}", f"Dr. Demo ({settings.display_name})", "doctor"),
                 (f"doctor2.{letter.lower()}", f"Dr. Second ({settings.display_name})", "doctor"),
                 (f"admin.{letter.lower()}", f"Administrator ({settings.display_name})", "hospital_admin")]
    for username, name, role in users:
        if not db.scalars(select(User).where(User.username == username)).first():
            db.add(User(username=username, display_name=name, role=role,
                        password_hash=hash_password(settings.demo_password)))
    db.commit()


@asynccontextmanager
async def lifespan(app: FastAPI):
    database.create_all(Base)
    with database.SessionLocal() as db:
        seed_users(db)
    rt.seed_worklist()
    rt.start_background()
    yield
    rt.stop.set()


app = FastAPI(title=f"RadioFed Node ({settings.node_id})", version="0.1.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins.split(","), allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"])


@app.get("/health")
def health():
    return {"status": "ok", "node": settings.node_id, "kind": settings.node_kind, "model_version": rt.model_version,
            "aggregator_online": rt.aggregator_online,
            "training": bool(rt.fl_thread and rt.fl_thread.is_alive())}


@app.get("/api/info")
def info():
    """Public, non-sensitive node info for the login screen."""
    return {"node_id": settings.node_id, "kind": settings.node_kind, "display_name": settings.display_name,
            "model_version": rt.model_version}


# ----------------------------------------------------------------------- auth
class LoginIn(BaseModel):
    username: str
    password: str


class RefreshIn(BaseModel):
    refresh_token: str


@app.post("/api/auth/login")
def login(body: LoginIn, db: Session = Depends(get_db)):
    u = db.scalars(select(User).where(User.username == body.username)).first()
    if not u or not u.active or not verify_password(body.password, u.password_hash):
        audit(db, body.username, "-", "login_failed", settings.node_id)
        raise HTTPException(401, "Wrong username or password. Check the node you selected and try again.")
    audit(db, u.username, u.role, "login", settings.node_id)
    p = Principal(u.username, u.role, settings.node_id, u.display_name)
    return {**tokens.issue(p), "user": asdict(p)}


@app.post("/api/auth/refresh")
def refresh(body: RefreshIn):
    p = tokens.decode(body.refresh_token, kind="refresh")
    return {**tokens.issue(p), "user": asdict(p)}


@app.get("/api/auth/me")
def me(user: Principal = Depends(current_user)):
    return {**asdict(user), "node_display_name": settings.display_name, "model_version": rt.model_version}


# -------------------------------------------------------------------- studies
def study_summary(st: Study) -> dict:
    return {
        "id": st.id, "accession": st.accession, "created_at": st.created_at.isoformat() + "Z",
        "source": st.source, "status": st.status, "flagged": st.flagged, "assigned_to": st.assigned_to,
        "urgency": st.urgency, "needs_review": st.needs_review, "top_finding": st.top_finding,
        "top_probability": st.top_probability, "ai_version": st.ai_version, "age": st.age, "sex": st.sex,
        "view": st.view, "quality_issues": st.quality_issues, "ood": st.ood, "analysed": bool(st.ai_json),
    }


def _hospital_only():
    if settings.is_research:
        raise HTTPException(404, "The research node has no clinical worklist")


@app.get("/api/studies")
def list_studies(filter: str = Query("all", pattern="^(all|unread|flagged|mine|signed)$"),
                 db: Session = Depends(get_db), user: Principal = Depends(clinical)):
    _hospital_only()
    q = select(Study)
    if filter == "unread":
        q = q.where(Study.status != "signed")
    elif filter == "flagged":
        q = q.where(Study.flagged.is_(True))
    elif filter == "mine":
        q = q.where(Study.assigned_to == user.username)
    elif filter == "signed":
        q = q.where(Study.status == "signed")
    rows = sorted(db.scalars(q), key=worklist_sort_key)
    if filter in ("all", "unread", "mine", "flagged"):
        rows.sort(key=lambda s: s.status == "signed")
    return {"studies": [study_summary(s) for s in rows], "model_version": rt.model_version}


def _study(db: Session, study_id: str) -> Study:
    st = db.get(Study, study_id)
    if st is None:
        raise HTTPException(404, "Study not found on this node")
    return st


@app.get("/api/studies/{study_id}")
def get_study(study_id: str, db: Session = Depends(get_db), user: Principal = Depends(clinical)):
    _hospital_only()
    st = _study(db, study_id)
    if (not st.ai_json or (st.ai_version != rt.model_version and st.status != "signed")) and rt.model_version != "none":
        rt.infer_study(study_id)
        db.expire_all()
        st = _study(db, study_id)
    if user.role == "doctor" and st.status == "unread":
        st.status = "in_progress"
        st.assigned_to = st.assigned_to or user.username
        db.commit()
    corrections = [{"label": c.label, "verdict": c.verdict, "note": c.note, "doctor": c.doctor,
                    "region": json.loads(c.region_json) if c.region_json else None, "ts": c.ts.isoformat() + "Z"}
                   for c in db.scalars(select(Correction).where(Correction.study_id == st.id))]
    rep = db.scalars(select(Report).where(Report.study_id == st.id).order_by(Report.id.desc())).first()
    audit(db, user.username, user.role, "study_viewed", st.id)
    return {**study_summary(st), "ai": json.loads(st.ai_json) if st.ai_json else None, "corrections": corrections,
            "report": _report_dict(rep) if rep else None}


def _report_dict(r: Report) -> dict:
    return {"doctor": r.doctor, "ts": r.ts.isoformat() + "Z", "ai_version": r.ai_version,
            "final_findings": json.loads(r.final_findings_json), "changes": json.loads(r.changes_json),
            "impression": r.impression, "ai_impression": r.ai_impression}


@app.get("/api/studies/{study_id}/image")
def study_image(study_id: str, db: Session = Depends(get_db), user: Principal = Depends(clinical)):
    _hospital_only()
    st = _study(db, study_id)
    img = rt.load_study_image(st)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return Response(buf.getvalue(), media_type="image/png", headers={"Cache-Control": "private, max-age=300"})


@app.post("/api/studies/{study_id}/flag")
def flag_study(study_id: str, db: Session = Depends(get_db), user: Principal = Depends(doctor_only)):
    st = _study(db, study_id)
    st.flagged = not st.flagged
    db.commit()
    audit(db, user.username, user.role, "study_flag_toggled", st.id, flagged=st.flagged)
    return study_summary(st)


class CorrectionItem(BaseModel):
    label: str
    verdict: str = Field(pattern="^(agree|disagree|added|clear)$")
    note: str = Field("", max_length=1000)
    region: dict | None = None


class CorrectionsIn(BaseModel):
    items: list[CorrectionItem]


@app.post("/api/studies/{study_id}/corrections")
def save_corrections(study_id: str, body: CorrectionsIn, db: Session = Depends(get_db),
                     user: Principal = Depends(doctor_only)):
    st = _study(db, study_id)
    if st.status == "signed":
        raise HTTPException(409, "This study is already signed off. Corrections are locked.")
    ai = {f["label"]: f for f in (json.loads(st.ai_json)["findings"] if st.ai_json else [])}
    for item in body.items:
        if item.label not in LABELS:
            raise HTTPException(422, f"Unknown finding: {item.label}")
        for old in db.scalars(select(Correction).where(Correction.study_id == st.id, Correction.label == item.label,
                                                       Correction.doctor == user.username)):
            db.delete(old)
        if item.verdict == "clear":
            continue
        f = ai.get(item.label, {"positive": False, "probability": 0.0})
        db.add(Correction(study_id=st.id, label=item.label, verdict=item.verdict, ai_positive=bool(f["positive"]),
                          ai_probability=float(f["probability"]), note=item.note,
                          region_json=json.dumps(item.region) if item.region else "", doctor=user.username,
                          ai_version=st.ai_version or rt.model_version))
    db.commit()
    audit(db, user.username, user.role, "corrections_saved", st.id,
          items=[i.model_dump(exclude={"region"}) for i in body.items])
    return {"ok": True, "message": "Saved on this hospital's server. Your correction will improve the model in the next round."}


class SignOffIn(BaseModel):
    final_findings: list[str]
    impression: str = Field(..., min_length=1, max_length=4000)


@app.post("/api/studies/{study_id}/signoff")
def sign_off(study_id: str, body: SignOffIn, db: Session = Depends(get_db), user: Principal = Depends(doctor_only)):
    st = _study(db, study_id)
    if st.status == "signed":
        raise HTTPException(409, "Already signed off")
    bad = [f for f in body.final_findings if f not in LABELS]
    if bad:
        raise HTTPException(422, f"Unknown findings: {', '.join(bad)}")
    ai = json.loads(st.ai_json) if st.ai_json else {"findings": [], "impression": ""}
    ai_pos = sorted(f["label"] for f in ai["findings"] if f["positive"])
    final = sorted(set(body.final_findings))
    changes = {"added": sorted(set(final) - set(ai_pos)), "removed": sorted(set(ai_pos) - set(final)),
               "impression_edited": body.impression.strip() != ai.get("impression", "").strip()}
    rep = Report(study_id=st.id, doctor=user.username, ai_version=st.ai_version or rt.model_version,
                 ai_findings_json=json.dumps(ai_pos), final_findings_json=json.dumps(final),
                 changes_json=json.dumps(changes), impression=body.impression, ai_impression=ai.get("impression", ""))
    db.add(rep)
    st.status = "signed"
    db.commit()
    audit(db, user.username, user.role, "study_signed_off", st.id, ai_version=rep.ai_version, changes=changes)
    return {"ok": True, "report": _report_dict(rep)}


@app.post("/api/studies/upload")
async def upload(file: UploadFile = File(...), db: Session = Depends(get_db), user: Principal = Depends(doctor_only)):
    _hospital_only()
    data = await file.read()
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "File too large (max 40 MB)")
    meta: dict = {}
    try:
        if is_dicom(data) or (file.filename or "").lower().endswith(".dcm"):
            arr, meta = read_dicom(data)  # PHI never read beyond an allow-list
            img = Image.fromarray(arr)
        else:
            img = Image.open(io.BytesIO(data))
            img.load()
    except (ValueError, UnidentifiedImageError) as exc:
        raise HTTPException(422, "Could not read this file. Upload a PNG, JPG or DICOM chest X-ray.") from exc
    st = rt.add_upload(img, meta, user.username)
    audit(db, user.username, user.role, "study_uploaded", st.id, kind="dicom" if meta else "image")
    if rt.model_version != "none":
        rt.infer_study(st.id)
    return {"id": st.id, "phi_stripped": True, "kept_tags": meta}


# ------------------------------------------------------------- hospital admin
def _outbound_summary(db: Session) -> dict:
    rows = list(db.scalars(select(OutboundLog)))
    by_kind = Counter(r.kind for r in rows if r.status == "sent")
    image_like = [r for r in rows if r.kind not in ("model_update", "evaluation_metrics", "heartbeat")]
    return {"sent": sum(r.status == "sent" for r in rows), "blocked": sum(r.status == "blocked" for r in rows),
            "bytes": sum(r.bytes for r in rows if r.status == "sent"), "by_kind": dict(by_kind),
            "image_payloads": len(image_like),
            "statement": "Every outbound payload was a model update or aggregate metrics; zero image, DICOM or patient-identifier payloads."
            if not image_like else "WARNING: unexpected payload kinds found"}


def _outbound_rows(db: Session, limit: int = 500, r0: int | None = None, r1: int | None = None) -> list[dict]:
    q = select(OutboundLog).order_by(OutboundLog.id.desc())
    if r0 is not None:
        q = q.where(OutboundLog.round >= r0)
    if r1 is not None:
        q = q.where(OutboundLog.round <= r1)
    return [{"ts": r.ts.isoformat() + "Z", "kind": r.kind, "destination": r.destination, "bytes": r.bytes,
             "sha256": r.sha256, "round": r.round, "status": r.status, "note": r.note}
            for r in db.scalars(q.limit(limit))]


@app.get("/api/admin/outbound")
def outbound(db: Session = Depends(get_db), user: Principal = Depends(any_admin)):
    return {"summary": _outbound_summary(db), "rows": _outbound_rows(db)}


def _privacy(db: Session) -> dict:
    dp_last = rt.kv_get("dp_last", {}) or {}
    released = rt.dp_rounds_released()
    sigma = dp_last.get("sigma")
    return {"enabled": bool(sigma), "sigma": sigma, "rounds_released": released,
            "eps_spent": epsilon(sigma, released) if sigma else 0.0,
            "eps_budget": dp_last.get("budget"), "delta": 1e-5,
            "mechanism": "Update-level DP: L2 clipping + Gaussian noise, Renyi-DP accountant",
            "mia": rt.kv_get("latest_mia")}


@app.get("/api/admin/privacy")
def privacy(db: Session = Depends(get_db), user: Principal = Depends(any_admin)):
    return _privacy(db)


@app.get("/api/admin/privacy/report.pdf")
def privacy_pdf(from_round: int | None = None, to_round: int | None = None, db: Session = Depends(get_db),
                user: Principal = Depends(any_admin)):
    pdf = build_report(settings.display_name, (from_round, to_round), _outbound_summary(db),
                       _outbound_rows(db, 200, from_round, to_round), _privacy(db), rt.kv_get("latest_mia"))
    audit(db, user.username, user.role, "privacy_report_downloaded", settings.node_id)
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="radiofed-privacy-{settings.node_id}.pdf"'})


@app.get("/api/admin/overview")
def admin_overview(db: Session = Depends(get_db), user: Principal = Depends(any_admin)):
    rounds = list(db.scalars(select(RoundLog).order_by(RoundLog.id)))
    fits = [json.loads(r.metrics_json) | {"round": r.round, "session_id": r.session_id, "ts": r.ts.isoformat() + "Z"}
            for r in rounds if r.phase == "fit"]
    evals = [json.loads(r.metrics_json) | {"round": r.round, "session_id": r.session_id, "ts": r.ts.isoformat() + "Z"}
             for r in rounds if r.phase == "evaluate"]
    global_metrics = None
    try:
        reg = rt.agg_get("/api/node/registry").json()
        global_metrics = [{"id": v["id"], "status": v["status"], "strategy": v["strategy"], "created_at": v["created_at"],
                           "global_mean_auroc": v["metrics"].get("mean_auroc"),
                           "local_mean_auroc": (v["metrics"].get("per_site", {}).get(settings.node_id) or {}).get("mean_auroc"),
                           "global_test": (v["metrics"].get("global_test") or {}).get("mean_auroc")}
                          for v in reg]
    except Exception as exc:  # noqa: BLE001
        log.info("registry unavailable: %s", exc)
    train_n = len(rt._manifest("train"))
    _, corr = rt.correction_labels()
    return {
        "node_id": settings.node_id, "display_name": settings.display_name,
        "approved": rt.participation_approved(), "model_version": rt.model_version,
        "aggregator_online": rt.aggregator_online, "training_now": bool(rt.fl_thread and rt.fl_thread.is_alive()),
        "rounds_participated": len({(f.get("session_id"), f["round"]) for f in fits if not f.get("skipped")}),
        "samples": {"train_images": train_n, "val_images": len(rt._manifest("val")), "doctor_labels": corr},
        "compute_seconds": sum(float(f.get("seconds", 0)) for f in fits),
        "fit_history": fits[-50:], "eval_history": evals[-50:], "versions": global_metrics,
    }


class ParticipationIn(BaseModel):
    approved: bool
    reason: str = ""


@app.get("/api/admin/participation")
def get_participation(user: Principal = Depends(any_admin)):
    return {"approved": rt.participation_approved()}


@app.post("/api/admin/participation")
def set_participation(body: ParticipationIn, db: Session = Depends(get_db), user: Principal = Depends(hadmin)):
    rt.kv_set("participation_approved", body.approved)
    audit(db, user.username, user.role, "participation_" + ("approved" if body.approved else "held"),
          settings.node_id, reason=body.reason)
    return {"approved": body.approved}


@app.get("/api/admin/outliers")
def outliers(db: Session = Depends(get_db), user: Principal = Depends(hadmin)):
    _hospital_only()
    corrs = list(db.scalars(select(Correction).order_by(Correction.id.desc())))
    studies = {s.id: s for s in db.scalars(select(Study))}
    disagreements = [{"study_id": c.study_id, "accession": studies[c.study_id].accession, "label": c.label,
                      "verdict": c.verdict, "ai_probability": c.ai_probability, "doctor": c.doctor, "note": c.note,
                      "ts": c.ts.isoformat() + "Z"}
                     for c in corrs if c.verdict in ("disagree", "added") and c.study_id in studies]
    fp_fn: dict[str, dict] = {lab: {"fp": 0, "fn": 0, "tp": 0} for lab in LABELS}
    for c in corrs:
        if c.verdict == "disagree" and c.ai_positive:
            fp_fn[c.label]["fp"] += 1
        elif c.verdict == "added" or (c.verdict == "disagree" and not c.ai_positive):
            fp_fn[c.label]["fn"] += 1
        elif c.verdict == "agree" and c.ai_positive:
            fp_fn[c.label]["tp"] += 1
    uncertain = [study_summary(s) for s in studies.values() if s.needs_review and s.ai_json]
    quality = [study_summary(s) for s in studies.values() if s.quality_issues or s.ood]
    return {"disagreements": disagreements, "fp_fn": fp_fn, "uncertain": uncertain, "quality": quality,
            "label_errors": rt.kv_get("latest_label_errors")}


@app.get("/api/admin/drift")
def node_drift(user: Principal = Depends(any_admin)):
    return rt.drift_summary()


@app.post("/api/admin/simulate-drift")
def simulate_drift(n: int = Query(15, ge=1, le=60), db: Session = Depends(get_db), user: Principal = Depends(hadmin)):
    """DEMO: inject studies from a 'new scanner' (strong contrast/brightness shift)."""
    _hospital_only()
    df = rt._manifest("val").sample(frac=1, random_state=11).head(n)
    rng = np.random.default_rng(5)
    from ml.data.dataset import apply_site_effect

    for p in df["image_path"]:
        img = apply_site_effect(Image.open(p).convert("L"), {"contrast": 0.55, "brightness": 0.22, "noise": 0.05, "blur": 1.2}, rng)
        rt.add_upload(img, {"ViewPosition": "PA"}, "")
    audit(db, user.username, user.role, "drift_simulation", settings.node_id, n=n)
    rt.inference_wakeup.set()
    return {"ok": True, "added": int(len(df))}


@app.get("/api/admin/audit")
def node_audit(limit: int = Query(200, le=2000), db: Session = Depends(get_db), user: Principal = Depends(any_admin)):
    rows = db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(limit))
    return {"chain_valid": verify_chain(db), "entries": [audit_dict(e) for e in rows]}


@app.get("/api/admin/feedback-impact")
def feedback_impact(db: Session = Depends(get_db), user: Principal = Depends(any_admin)):
    """Before/after of local validation AUROC around rounds that used doctor labels."""
    evals = [(r.session_id, r.round, json.loads(r.metrics_json)) for r in
             db.scalars(select(RoundLog).where(RoundLog.phase == "evaluate").order_by(RoundLog.id))]
    fits = {(r.session_id, r.round): json.loads(r.metrics_json) for r in
            db.scalars(select(RoundLog).where(RoundLog.phase == "fit"))}
    series = [{"session_id": s, "round": rd, "local_val_auroc": m.get("mean_auroc"),
               "corrections_used": (fits.get((s, rd)) or {}).get("corrections_used", 0)} for s, rd, m in evals]
    n_corr = db.scalar(select(func.count(Correction.id))) or 0
    signed = db.scalar(select(func.count(Report.id))) or 0
    return {"series": series, "corrections": n_corr, "signed_reports": signed}


# --------------------------------------------------------------------- jobs
class JobIn(BaseModel):
    kind: str
    version: str | None = None


@app.post("/api/jobs")
def start_job(body: JobIn, db: Session = Depends(get_db), user: Principal = Depends(any_admin)):
    allowed = jobs.RESEARCH_JOBS if settings.is_research else jobs.HOSPITAL_JOBS
    if body.kind not in allowed:
        raise HTTPException(403, f"Job '{body.kind}' is not available on this node")
    if body.kind in ("global_test", "xai_sanity", "external") and user.role != "researcher":
        raise HTTPException(403, "Requires role: researcher")
    if rt.model_version == "none" and not body.version:
        raise HTTPException(409, "No model loaded yet. Wait for the node to sync with the aggregator.")
    params = {"version": body.version} if body.kind in ("global_test", "xai_sanity", "external", "local_eval") else {}
    jid = jobs.submit(rt, body.kind, params, user.username)
    audit(db, user.username, user.role, f"job_{body.kind}_started", str(jid))
    return {"job_id": jid}


@app.get("/api/jobs")
def list_jobs(kind: str | None = None, db: Session = Depends(get_db), user: Principal = Depends(any_admin)):
    q = select(Job).order_by(Job.id.desc()).limit(50)
    if kind:
        q = q.where(Job.kind == kind)
    return [jobs.job_dict(j) for j in db.scalars(q)]


@app.get("/api/jobs/{job_id}")
def get_job(job_id: int, db: Session = Depends(get_db), user: Principal = Depends(any_admin)):
    j = db.get(Job, job_id)
    if j is None:
        raise HTTPException(404, "Job not found")
    return jobs.job_dict(j)


# ----------------------------------------------------------------- research
@app.get("/api/research/registry")
def research_registry(user: Principal = Depends(researcher)):
    try:
        return rt.agg_get("/api/node/registry").json()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(503, "Aggregator unreachable. Results will appear when it is back online.") from exc


@app.get("/api/research/summary")
def research_summary(user: Principal = Depends(researcher)):
    latest = {k: rt.kv_get(f"latest_{k}") for k in ("global_test", "xai_sanity", "external")}
    return {"latest": latest, "model_version": rt.model_version,
            "datasets": {s: int(len(rt._manifest(s))) for s in ("train", "val", "global_test")}}


@app.get("/api/inference/stats")
def inference_stats(db: Session = Depends(get_db), user: Principal = Depends(any_admin)):
    rows = list(db.scalars(select(InferenceLog).order_by(InferenceLog.id.desc()).limit(500)))
    lat = [r.latency_ms for r in rows]
    return {"count": len(rows), "p50_ms": float(np.median(lat)) if lat else None,
            "p95_ms": float(np.percentile(lat, 95)) if lat else None, "now": utcnow().isoformat() + "Z"}
