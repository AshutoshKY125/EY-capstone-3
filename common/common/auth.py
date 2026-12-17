"""Token validation, role matrix and patient-scope checks, enforced inside every service."""
from dataclasses import dataclass, field
from functools import lru_cache

import jwt
from fastapi import Depends, Request

from .audit import audit
from .config import get_settings
from .db import SessionLocal
from .errors import AppError
from .logging import log
from .telemetry import auth_failures

# Guide 6.2. R read, W write, A approve, O own records only, M minimal fields only.
# V vitals only, X may order tests or prescribe, D may save drafts for approval. Anything missing is denied.
MATRIX: dict[str, dict[str, str]] = {
    "patient": {"patient": "RWO", "appointment": "RWO", "emr": "RO", "lab": "RO", "billing": "RO"},
    "receptionist": {"patient": "RW", "appointment": "RW", "bed": "R"},
    "doctor": {"patient": "R", "appointment": "R", "emr": "RWAVXD", "lab": "RXAD", "pharmacy": "RX",
               "bed": "R"},
    "nurse": {"patient": "R", "appointment": "R", "emr": "RV", "lab": "R", "pharmacy": "R", "bed": "RW"},
    "lab_technician": {"patient": "RM", "lab": "RW"},
    "pharmacist": {"patient": "RM", "emr": "RM", "pharmacy": "RWA"},
    "billing_officer": {"patient": "RM", "appointment": "R", "billing": "RWA"},
    "administrator": {"patient": "R", "appointment": "R", "pharmacy": "R", "billing": "R",
                      "bed": "RW", "staff": "RW", "telemetry": "R", "audit": "R", "ops": "RW"},
    "sre": {"telemetry": "R", "ops": "RW"},
    # Machine callers (event handlers and agents), authenticated with client credentials.
    "service": {"patient": "R", "appointment": "R", "emr": "RD", "lab": "RD", "pharmacy": "R",
                "billing": "R", "bed": "R", "notification": "RW", "ops": "R"},
}


@dataclass
class User:
    id: str
    role: str
    patient_id: str | None = None
    staff_id: str | None = None
    token: str = field(default="", repr=False)
    source: str = ""

    def perms(self, resource: str) -> str:
        return MATRIX.get(self.role, {}).get(resource, "")

    def check_patient(self, patient_id: str, resource: str) -> None:
        """Deny when a role limited to its own records asks for somebody else's."""
        if "O" in self.perms(resource) and patient_id != self.patient_id:
            deny(self, resource, patient_id, "patient_scope")


def deny(user: User, resource: str, resource_id: str, reason: str) -> None:
    auth_failures.add(1, {"reason": "forbidden", "service": get_settings().service_name})
    log("access.denied", "WARNING", user_role=user.role, resource=resource, reason=reason,
        error_code="AUTH_FORBIDDEN", status=403, audit=True)
    with SessionLocal() as db:
        audit(db, user, "denied", resource, resource_id, purpose=reason, outcome="denied")
        db.commit()
    raise AppError(403, "AUTH_FORBIDDEN", "You do not have permission to do this")


@lru_cache
def _jwks() -> jwt.PyJWKClient:
    return jwt.PyJWKClient(get_settings().jwt_public_key_url, cache_keys=True, lifespan=3600, timeout=3)


def decode_token(token: str) -> dict:
    s = get_settings()
    try:
        key = _jwks().get_signing_key_from_jwt(token).key
        return jwt.decode(token, key, algorithms=["RS256"], audience=s.jwt_audience, issuer=s.jwt_issuer,
                          options={"require": ["exp", "iat", "sub", "role"]})
    except jwt.PyJWKClientConnectionError as exc:
        raise AppError(503, "DEP_UNAVAILABLE", "Sign-in service is unavailable") from exc
    except jwt.PyJWTError as exc:
        reason = "expired" if isinstance(exc, jwt.ExpiredSignatureError) else "invalid_token"
        auth_failures.add(1, {"reason": reason, "service": s.service_name})
        log("auth.failed", "WARNING", reason=reason, error_code="AUTH_INVALID", status=401, audit=True)
        raise AppError(401, "AUTH_INVALID", "Sign in again to continue") from exc


def current_user(request: Request) -> User:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        auth_failures.add(1, {"reason": "missing_token", "service": get_settings().service_name})
        log("auth.failed", "WARNING", reason="missing_token", error_code="AUTH_INVALID", status=401,
            audit=True)
        raise AppError(401, "AUTH_INVALID", "Sign in to continue")
    claims = decode_token(token)
    request.state.user_role = claims["role"]
    return User(id=claims["sub"], role=claims["role"], patient_id=claims.get("patient_id"),
                staff_id=claims.get("staff_id"), token=token,
                source=request.client.host if request.client else "")


def require(resource: str, permission: str):
    """Dependency: the caller's role must hold the permission on the resource."""
    def check(request: Request, user: User = Depends(current_user)) -> User:
        if permission not in user.perms(resource):
            deny(user, resource, request.url.path[:60], f"needs_{permission}")
        return user
    return check


def require_role(*roles: str):
    def check(request: Request, user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            deny(user, "role", request.url.path[:60], "role_not_allowed")
        return user
    return check
