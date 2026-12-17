"""Identity and Access service: sign-in, token issue, roles."""
import base64
import os
import secrets
import time
from datetime import timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from cryptography.hazmat.primitives import serialization
from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import select

from common.audit import audit
from common.auth import MATRIX, User, current_user, require
from common.config import get_settings
from common.context import utcnow
from common.db import get_db, paginate
from common.errors import AppError
from common.logging import log
from common.service import create_app
from common.telemetry import auth_failures

from .models import UserAccount

TOKEN_SECONDS = int(os.environ.get("TOKEN_SECONDS", "1800"))
MAX_ATTEMPTS, LOCK_MINUTES = 5, 5
hasher = PasswordHasher()
_DUMMY_HASH = hasher.hash(secrets.token_hex(16))  # keeps timing equal for unknown users

_private_key = serialization.load_pem_private_key(base64.b64decode(os.environ["JWT_PRIVATE_KEY_B64"]), None)
_jwk = jwt.algorithms.RSAAlgorithm.to_jwk(_private_key.public_key(), as_dict=True)
KEY_ID = _jwk["n"][:16]

router = APIRouter(prefix="/v1", tags=["identity"])
keys = APIRouter(tags=["identity"])


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=60)
    password: SecretStr = Field(min_length=1, max_length=200)


class ClientRequest(BaseModel):
    client_id: str = Field(pattern=r"^[a-z-]{3,60}$")
    client_secret: SecretStr


def issue(subject: str, role: str, **claims) -> dict:
    s, now = get_settings(), int(time.time())
    payload = {"iss": s.jwt_issuer, "aud": s.jwt_audience, "sub": subject, "role": role, "iat": now,
               "exp": now + TOKEN_SECONDS, **{k: v for k, v in claims.items() if v}}
    token = jwt.encode(payload, _private_key, algorithm="RS256", headers={"kid": KEY_ID})
    return {"access_token": token, "token_type": "bearer", "expires_in": TOKEN_SECONDS}


def _reject(reason: str):
    auth_failures.add(1, {"reason": reason, "service": get_settings().service_name})
    log("auth.login_failed", "WARNING", reason=reason, error_code="AUTH_INVALID", status=401, audit=True)
    raise AppError(401, "AUTH_INVALID", "The username or password is not correct")


@router.post("/auth/login")
def login(body: LoginRequest, request: Request, db=Depends(get_db)):
    account = db.scalar(select(UserAccount).where(UserAccount.username == body.username).with_for_update())
    try:
        hasher.verify(account.password_hash if account else _DUMMY_HASH, body.password.get_secret_value())
        matched = account is not None and account.active
    except VerifyMismatchError:
        matched = False
    source = request.client.host if request.client else ""
    if account and account.locked_until and account.locked_until > utcnow():
        _reject("locked")
    if not matched:
        if account:
            account.failed_attempts += 1
            if account.failed_attempts >= MAX_ATTEMPTS:
                account.locked_until = utcnow() + timedelta(minutes=LOCK_MINUTES)
                account.failed_attempts = 0
            audit(db, User(account.username, account.role, source=source), "sign_in", "session",
                  account.username, purpose="authentication", outcome="failed")
            db.commit()
        _reject("bad_credentials")
    account.failed_attempts, account.locked_until = 0, None
    audit(db, User(account.username, account.role, source=source), "sign_in", "session",
          account.username, purpose="authentication")
    db.commit()
    return issue(account.username, account.role, name=account.display_name,
                 patient_id=account.patient_id, staff_id=account.staff_id)


@router.post("/auth/token")
def client_token(body: ClientRequest):
    """Client credentials for event handlers and agents. Not routed by the gateway."""
    expected = get_settings().service_client_secret
    if not expected or not secrets.compare_digest(
            expected.encode(), body.client_secret.get_secret_value().encode()):
        _reject("bad_client")
    return issue(body.client_id, "service")


@router.get("/auth/me")
def me(user: User = Depends(current_user), db=Depends(get_db)):
    account = db.get(UserAccount, user.id)
    return {"username": user.id, "role": user.role, "patient_id": user.patient_id,
            "staff_id": user.staff_id, "name": account.display_name if account else user.id,
            "permissions": MATRIX.get(user.role, {})}


@router.get("/roles")
def roles(_: User = Depends(current_user)):
    return {"items": [{"role": r, "permissions": p} for r, p in MATRIX.items() if r != "service"]}


@router.get("/users")
def users(page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100),
          _: User = Depends(require("audit", "R")), db=Depends(get_db)):
    return paginate(db, select(UserAccount).order_by(UserAccount.username), page, size, lambda u: {
        "username": u.username, "role": u.role, "active": u.active})


@keys.get("/.well-known/jwks.json")
async def jwks():
    return {"keys": [{**_jwk, "kid": KEY_ID, "use": "sig", "alg": "RS256"}]}


app = create_app("identity", [router, keys])
