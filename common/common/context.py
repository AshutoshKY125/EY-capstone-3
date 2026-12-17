"""Request-scoped values and small helpers shared by logs, events and outgoing calls."""
import hashlib
import hmac
import secrets
from contextvars import ContextVar
from datetime import datetime, timezone

from .config import get_settings

correlation_id: ContextVar[str] = ContextVar("correlation_id", default="")


def new_correlation_id() -> str:
    return f"c-{secrets.token_hex(6)}"


def new_id(prefix: str) -> str:
    return f"{prefix}-{secrets.token_hex(4).upper()}"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def patient_ref(patient_id: str) -> str:
    """Keyed hash: support staff can follow a case without seeing who it is."""
    key = get_settings().patient_ref_hmac_key
    if not key:
        raise RuntimeError("CONFIG_ERROR: PATIENT_REF_HMAC_KEY is not set")
    return "p_" + hmac.new(key.encode(), patient_id.encode(), hashlib.sha256).hexdigest()[:12]
