"""Correlation id and access logging, as plain ASGI so context variables reach the endpoint."""
import re
import time

from opentelemetry import trace

from .context import correlation_id, new_correlation_id
from .logging import log

_VALID = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")


class CorrelationIdMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        incoming = dict(scope["headers"]).get(b"x-correlation-id", b"").decode("latin-1")
        cid = incoming if _VALID.match(incoming) else new_correlation_id()
        token = correlation_id.set(cid)
        trace.get_current_span().set_attribute("correlation_id", cid)
        started, status = time.perf_counter(), 500

        async def send_with_header(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                message["headers"] = [*message["headers"], (b"x-correlation-id", cid.encode())]
            await send(message)

        try:
            await self.app(scope, receive, send_with_header)
        finally:
            if scope["path"] not in ("/health", "/ready"):
                route = scope.get("route")  # the template, so ids stay out of the log
                log("http.request", operation=f"{scope['method']} {getattr(route, 'path', 'unmatched')}",
                    duration_ms=round((time.perf_counter() - started) * 1000), status=status,
                    user_role=scope.get("state", {}).get("user_role"))
            correlation_id.reset(token)
