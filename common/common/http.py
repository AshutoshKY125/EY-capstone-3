"""Outgoing service calls: timeout, retry with backoff, circuit breaker, identity propagation."""
import random
import ssl
import threading
import time

import httpx

from .config import get_settings, service_url
from .context import correlation_id
from .errors import AppError
from .logging import log
from .telemetry import circuit_events

_local = threading.local()
_tls = ssl.create_default_context()  # loading the certificates takes time, so it is done once


def _client() -> httpx.Client:
    """One client per worker thread. A shared httpx pool is guarded by one lock, and under load most threads waited for it."""
    if not hasattr(_local, "client"):
        _local.client = httpx.Client(timeout=get_settings().http_timeout_seconds, verify=_tls)
    return _local.client


class CircuitBreaker:
    """Opens after repeated failures, then lets one trial call through after a pause."""

    def __init__(self, target: str, threshold: int = 5, reset_seconds: float = 15):
        self.target, self.threshold, self.reset_seconds = target, threshold, reset_seconds
        self.failures, self.opened_at = 0, 0.0
        self._lock = threading.Lock()

    def allow(self) -> bool:
        with self._lock:
            if self.failures < self.threshold:
                return True
            if time.monotonic() - self.opened_at >= self.reset_seconds:
                self.opened_at = time.monotonic()
                return True
            return False

    def record(self, ok: bool) -> None:
        with self._lock:
            was_open = self.failures >= self.threshold
            self.failures = 0 if ok else self.failures + 1
            is_open = self.failures >= self.threshold
            if is_open:
                self.opened_at = time.monotonic()
        if was_open != is_open:
            state = "opened" if is_open else "closed"
            circuit_events.add(1, {"target": self.target, "state": state})
            log(f"circuit.{state}", "WARNING" if is_open else "INFO", target=self.target)


_breakers: dict[str, CircuitBreaker] = {}
_service_token = {"value": "", "expires": 0.0}
_token_lock = threading.Lock()


def service_token() -> str:
    """Token for work that has no signed-in user, such as event handlers."""
    with _token_lock:
        if _service_token["expires"] < time.time() + 30:
            s = get_settings()
            response = _send("identity", "POST", "/v1/auth/token", None, {
                "client_id": s.service_name, "client_secret": s.service_client_secret}, None, True)
            data = response.json()
            _service_token.update(value=data["access_token"], expires=time.time() + data["expires_in"])
        return _service_token["value"]


def call(service: str, method: str, path: str, token: str | None = None, json=None, params=None,
         idempotent: bool | None = None):
    """Call another service and return its JSON. Uses the user's token when given."""
    retry = method == "GET" if idempotent is None else idempotent
    response = _send(service, method, path, token or service_token(), json, params, retry)
    if response.status_code >= 400:
        try:
            error = response.json()["error"]
        except (ValueError, KeyError):
            error = {"code": "DEP_ERROR", "message": f"{service} returned {response.status_code}"}
        raise AppError(response.status_code, error["code"], error["message"])
    return response.json()


def _send(service, method, path, token, json, params, retry) -> httpx.Response:
    breaker = _breakers.setdefault(service, CircuitBreaker(service))
    headers = {"x-correlation-id": correlation_id.get()} if correlation_id.get() else {}
    if token:
        headers["authorization"] = f"Bearer {token}"
    attempts, code = 3 if retry else 1, "DEP_UNAVAILABLE"
    for attempt in range(attempts):
        if not breaker.allow():
            break
        try:
            response = _client().request(method, service_url(service) + path, json=json, params=params,
                                       headers=headers)
            breaker.record(response.status_code < 500)
            if response.status_code < 500:
                return response
            code = "DEP_UNAVAILABLE"
        except httpx.TimeoutException:
            breaker.record(False)
            code = "DEP_TIMEOUT"
        except httpx.TransportError:
            breaker.record(False)
            code = "DEP_UNAVAILABLE"
        if attempt < attempts - 1:
            time.sleep(0.2 * 2 ** attempt + random.uniform(0, 0.1))
    log("dependency.failed", "ERROR", target=service, error_code=code)
    raise AppError(503, code, f"The {service.replace('_', ' ')} service is not responding. Try again shortly.")
