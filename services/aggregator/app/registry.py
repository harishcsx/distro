"""Global model registry: versioned weights on the aggregator volume."""

from __future__ import annotations

import hashlib
import json
import threading
from pathlib import Path

import numpy as np
import torch
from sqlalchemy import select
from sqlalchemy.orm import Session

from ml.fl.params import shared_keys
from ml.labels import LABELS
from ml.models.densenet import build_model
from services.aggregator.app.models import ModelVersion

_template_lock = threading.Lock()
_template = None


def template():
    global _template
    with _template_lock:
        if _template is None:
            _template = build_model(pretrained=False)
        return _template


def registry_dir(data_dir: Path) -> Path:
    d = Path(data_dir) / "registry"
    d.mkdir(parents=True, exist_ok=True)
    return d


def params_to_state(params: list[np.ndarray], fedbn: bool, base_state: dict | None = None) -> dict:
    t = template()
    state = {k: v.clone() for k, v in (base_state or t.state_dict()).items()}
    for k, v in zip(shared_keys(t, fedbn), params):
        state[k] = torch.from_numpy(np.asarray(v)).to(state[k].dtype)
    return state


def state_to_params(state: dict, fedbn: bool = False) -> list[np.ndarray]:
    return [state[k].numpy().astype(np.float32) for k in shared_keys(template(), fedbn)]


def file_sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_state(db: Session, version: str) -> dict:
    mv = db.get(ModelVersion, version)
    if mv is None:
        raise KeyError(version)
    return torch.load(mv.path, map_location="cpu", weights_only=True)


def save_version(
    db: Session,
    data_dir: Path,
    version: str,
    state: dict,
    strategy: str,
    session_id: int | None = None,
    round_: int = 0,
    parent: str = "",
    **extra,
) -> ModelVersion:
    path = registry_dir(data_dir) / f"{version}.pt"
    torch.save(state, path)
    mv = db.get(ModelVersion, version) or ModelVersion(id=version)
    mv.session_id, mv.round, mv.strategy, mv.parent = session_id, round_, strategy, parent
    mv.sha256, mv.path = file_sha(path), str(path)
    for k, v in extra.items():
        setattr(mv, k, json.dumps(v) if k.endswith("_json") and not isinstance(v, str) else v)
    db.add(mv)
    db.commit()
    return mv


def ensure_initial(db: Session, data_dir: Path) -> ModelVersion:
    """v0-init: ImageNet DenseNet-121 + seeded random head. Production until replaced."""
    mv = db.get(ModelVersion, "v0-init")
    if mv and Path(mv.path).exists():
        return mv
    torch.manual_seed(0)
    model = build_model(pretrained=True)
    mv = save_version(
        db, data_dir, "v0-init", model.state_dict(), "init",
        notes="ImageNet-pretrained DenseNet-121, untrained 14-finding head",
        calibration_json={"temperature": 1.0, "thresholds": [0.5] * len(LABELS)},
    )
    if not production(db):
        mv.status = "production"
        db.commit()
    return mv


def production(db: Session) -> ModelVersion | None:
    return db.scalars(select(ModelVersion).where(ModelVersion.status == "production")).first()


def promote(db: Session, version: str) -> ModelVersion:
    target = db.get(ModelVersion, version)
    if target is None:
        raise KeyError(version)
    for mv in db.scalars(select(ModelVersion).where(ModelVersion.status == "production")):
        mv.status = "archived"
    target.status = "production"
    db.commit()
    return target


def to_dict(mv: ModelVersion) -> dict:
    return {
        "id": mv.id,
        "created_at": mv.created_at.isoformat() + "Z",
        "session_id": mv.session_id,
        "round": mv.round,
        "strategy": mv.strategy,
        "sha256": mv.sha256,
        "parent": mv.parent,
        "participants": json.loads(mv.participants_json or "[]"),
        "excluded": json.loads(mv.excluded_json or "[]"),
        "eps": json.loads(mv.eps_json or "{}"),
        "metrics": json.loads(mv.metrics_json or "{}"),
        "calibration": json.loads(mv.calibration_json or "{}"),
        "status": mv.status,
        "notes": mv.notes,
    }
