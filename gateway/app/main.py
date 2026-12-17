"""API gateway: the only public entry point.

Validates tokens, limits request rate and size, adds the correlation id and forwards to the owning
service. Azure API Management applies the same rules in front of it in the cloud.
"""
import asyncio
import os
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from common.auth import decode_token
from common.config import service_url
from common.context import correlation_id
from common.errors import AppError, error_response, install_error_handlers
from common.logging import log, setup_logging
from common.middleware import CorrelationIdMiddleware
from common.telemetry import auth_failures, setup_telemetry, start_at_zero, tracer

ROUTES = {
    "auth": "identity", "roles": "identity", "users": "identity",
    "patients": "patient",
    "departments": "doctor_staff", "doctors": "doctor_staff", "slots": "doctor_staff",
    "appointments": "appointment", "waiting-list": "appointment",
    "encounters": "emr", "prescriptions": "emr", "allergies": "emr", "documents": "emr",
    "lab": "lab",
    "pharmacy": "pharmacy", "dispense": "pharmacy", "stock": "pharmacy",
    "invoices": "billing", "claims": "billing", "charges": "billing",
    "wards": "bed_ward", "beds": "bed_ward", "admissions": "bed_ward",
    "notifications": "notification",
    "chat": "agents", "agent-tasks": "agents", "agent-results": "agents", "approvals": "agents",
    "preferences": "agents",
}
SERVICES = sorted(set(ROUTES.values()))
PUBLIC = {"/v1/auth/login"}
INTERNAL_ONLY = {"/v1/auth/token"}
MAX_BODY = int(os.environ.get("MAX_BODY_BYTES", "1048576"))
RATE_LIMIT = int(os.environ.get("RATE_LIMIT_PER_MINUTE", "600"))
LOGIN_LIMIT = int(os.environ.get("LOGIN_LIMIT_PER_MINUTE", "30"))
UPSTREAM_TIMEOUT = float(os.environ.get("UPSTREAM_TIMEOUT", "90"))
FORWARDED = ("authorization", "content-type", "accept")

client: httpx.AsyncClient


@asynccontextmanager
async def lifespan(_: FastAPI):
    global client
    client = httpx.AsyncClient(timeout=httpx.Timeout(UPSTREAM_TIMEOUT, connect=3),
                               limits=httpx.Limits(max_connections=400, max_keepalive_connections=100))
    yield
    await client.aclose()


setup_logging()
app = FastAPI(title="api-gateway", version="1.0.0", lifespan=lifespan, docs_url=None, openapi_url=None)
app.add_middleware(CorrelationIdMiddleware)
app.add_middleware(CORSMiddleware, allow_methods=["GET", "POST", "PUT"],
                   allow_origins=[o for o in os.environ.get("ALLOWED_ORIGINS", "").split(",") if o],
                   allow_headers=["authorization", "content-type", "x-correlation-id"],
                   expose_headers=["x-correlation-id"])
install_error_handlers(app)
_hits: dict[str, deque] = defaultdict(deque)


def check_rate(key: str, limit: int) -> None:
    """Sliding one-minute window, kept per gateway replica."""
    now = time.monotonic()
    if len(_hits) > 10000:
        for stale in [k for k, v in _hits.items() if not v or v[-1] < now - 60]:
            del _hits[stale]
    window = _hits[key]
    while window and window[0] < now - 60:
        window.popleft()
    if len(window) >= limit:
        raise AppError(429, "RATE_LIMITED", "Too many requests. Wait a minute and try again")
    window.append(now)


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/ready")
async def ready():
    # Booking needs these three; other services may be down without taking the gateway out.
    states = await asyncio.gather(*(_state(s, "/health") for s in ("identity", "doctor_staff", "appointment")))
    if "down" in states:
        raise AppError(503, "DEP_UNAVAILABLE", "A core service is not available")
    return {"status": "ready"}


async def _state(service: str, path: str) -> str:
    try:
        response = await client.get(service_url(service) + path, timeout=6)
        return "ready" if response.status_code == 200 else "degraded"
    except httpx.HTTPError:
        return "down"


async def authenticate(request: Request) -> dict:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        auth_failures.add(1, {"reason": "missing_token", "service": "api-gateway"})
        log("auth.failed", "WARNING", reason="missing_token", error_code="AUTH_INVALID", status=401, audit=True)
        raise AppError(401, "AUTH_INVALID", "Sign in to continue")
    claims = await asyncio.to_thread(decode_token, token)
    request.state.user_role = claims["role"]
    return claims


@app.get("/v1/platform/status")
async def platform_status(request: Request):
    claims = await authenticate(request)
    if claims["role"] not in ("administrator", "sre"):
        log("access.denied", "WARNING", user_role=claims["role"], resource="platform", audit=True, status=403)
        raise AppError(403, "AUTH_FORBIDDEN", "You do not have permission to do this")
    states = await asyncio.gather(*(_state(s, "/ready") for s in SERVICES))
    return {"items": [{"service": s, "status": state} for s, state in zip(SERVICES, states, strict=False)]}


@app.api_route("/v1/{path:path}", methods=["GET", "POST", "PUT"])
async def forward(path: str, request: Request):
    full = f"/v1/{path}"
    parts = path.split("/")
    if ".." in parts or full.rstrip("/") in INTERNAL_ONLY:
        raise AppError(404, "NOT_FOUND", "No such resource")

    source = request.client.host if request.client else "unknown"
    role = "anonymous"
    if full in PUBLIC:
        check_rate(f"login:{source}", LOGIN_LIMIT)
    else:
        claims = await authenticate(request)
        role = claims["role"]
        check_rate(f"user:{claims['sub']}", RATE_LIMIT)

    # /v1/operations/<service>/... reaches the operations API that every service has.
    if parts[0] == "operations" and len(parts) > 2 and parts[1] in SERVICES:
        service, full = parts[1], "/v1/ops/" + "/".join(parts[2:])
    elif parts[0] in ROUTES:
        service = ROUTES[parts[0]]
    else:
        raise AppError(404, "NOT_FOUND", "No such resource")

    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_BODY:
            raise AppError(413, "PAYLOAD_TOO_LARGE", "The request is too large")

    headers = {h: request.headers[h] for h in FORWARDED if h in request.headers}
    headers["x-correlation-id"] = correlation_id.get()
    with tracer.start_as_current_span("gateway.request", attributes={"route": parts[0], "role": role}) as span:
        try:
            upstream = await client.request(request.method, service_url(service) + full, content=bytes(body),
                                            params=request.query_params, headers=headers)
        except httpx.TimeoutException:
            span.set_attribute("status", 504)
            log("gateway.upstream_failed", "ERROR", target=service, error_code="DEP_TIMEOUT")
            return error_response(504, "DEP_TIMEOUT", "The service took too long to answer")
        except httpx.TransportError:
            span.set_attribute("status", 503)
            log("gateway.upstream_failed", "ERROR", target=service, error_code="DEP_UNAVAILABLE")
            return error_response(503, "DEP_UNAVAILABLE", "The service is not responding. Try again shortly")
        span.set_attribute("status", upstream.status_code)
    passed = {h: upstream.headers[h] for h in ("content-type", "content-disposition") if h in upstream.headers}
    return Response(upstream.content, upstream.status_code, passed)


setup_telemetry(app)
start_at_zero(auth_failures, *({"reason": r, "service": "api-gateway"} for r in ("invalid_token", "missing_token", "expired")))
