from sqlalchemy import update

from services.common.audit import AuditLog, audit, verify_chain
from services.common.db import Base, Database


def test_audit_chain_detects_tampering(tmp_path):
    db = Database(f"sqlite:///{tmp_path / 'a.db'}")
    db.create_all(Base)
    with db.SessionLocal() as s:
        audit(s, "admin", "platform_admin", "node_quarantined", "hospital-c", reason="test")
        audit(s, "admin", "platform_admin", "model_promoted", "s1-r2")
        assert verify_chain(s)
        s.execute(update(AuditLog).where(AuditLog.id == 1).values(target="hospital-b"))
        s.commit()
        assert not verify_chain(s)
