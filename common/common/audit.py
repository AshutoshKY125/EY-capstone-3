"""Audit trail for restricted data: who, what, when, why and from where."""
from .context import correlation_id, patient_ref
from .db import AuditLog
from .logging import log


def audit(db, user, action: str, resource: str, resource_id: str, patient_id: str | None = None,
          purpose: str = "care", outcome: str = "ok") -> None:
    """Adds to the caller's transaction, so a write and its audit record commit together."""
    db.add(AuditLog(user_id=user.id, user_role=user.role, action=action, resource=resource,
                    resource_id=resource_id, patient_id=patient_id, purpose=purpose,
                    source=user.source, outcome=outcome, correlation_id=correlation_id.get()))
    log("audit.record", action=action, resource=resource, user_role=user.role, audit=True,
        status=outcome, patient_ref=patient_ref(patient_id) if patient_id else None)
