"""Append-only, hash-chained audit log.

Each entry stores the hash of the previous entry; editing or deleting a past
row breaks the chain, which ``verify_chain`` detects. The ORM model also
refuses UPDATE/DELETE at the session level.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime

from sqlalchemy import DateTime, Integer, String, Text, event, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from services.common.db import Base, utcnow


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    actor: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(40))
    action: Mapped[str] = mapped_column(String(120))
    target: Mapped[str] = mapped_column(String(200), default="")
    details: Mapped[str] = mapped_column(Text, default="{}")
    prev_hash: Mapped[str] = mapped_column(String(64), default="")
    hash: Mapped[str] = mapped_column(String(64), default="")


@event.listens_for(AuditLog, "before_update")
def _no_update(*_):  # pragma: no cover - defensive
    raise ValueError("audit_log is append-only")


@event.listens_for(AuditLog, "before_delete")
def _no_delete(*_):  # pragma: no cover - defensive
    raise ValueError("audit_log is append-only")


def _digest(prev: str, actor: str, action: str, target: str, details: str, ts: str) -> str:
    return hashlib.sha256(f"{prev}|{ts}|{actor}|{action}|{target}|{details}".encode()).hexdigest()


def audit(db: Session, actor: str, role: str, action: str, target: str = "", **details) -> AuditLog:
    last = db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(1)).first()
    prev = last.hash if last else "genesis"
    ts = utcnow()
    body = json.dumps(details, default=str, sort_keys=True)
    entry = AuditLog(
        ts=ts, actor=actor, role=role, action=action, target=target, details=body, prev_hash=prev,
        hash=_digest(prev, actor, action, target, body, ts.isoformat()),
    )
    db.add(entry)
    db.commit()
    return entry


def verify_chain(db: Session) -> bool:
    prev = "genesis"
    for e in db.scalars(select(AuditLog).order_by(AuditLog.id)):
        if e.prev_hash != prev or e.hash != _digest(prev, e.actor, e.action, e.target, e.details, e.ts.isoformat()):
            return False
        prev = e.hash
    return True


def to_dict(e: AuditLog) -> dict:
    return {
        "id": e.id, "ts": e.ts.isoformat() + "Z", "actor": e.actor, "role": e.role, "action": e.action,
        "target": e.target, "details": json.loads(e.details or "{}"), "hash": e.hash,
    }
