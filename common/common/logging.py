"""Structured JSON logging (guide 7.4). Callers pass identifiers only, never personal data."""
import json
import logging
import sys
import traceback
from datetime import datetime, timezone

from opentelemetry import trace

from .config import get_settings
from .context import correlation_id

FIELDS = (
    "correlation_id", "patient_ref", "user_role", "operation", "duration_ms", "status",
    "error_code", "audit", "event_type", "event_id", "reason", "resource", "action", "target",
)
logger = logging.getLogger("smarthospital")


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        span = trace.get_current_span().get_span_context()
        entry = {
            "ts": datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
            "level": record.levelname,
            "service": get_settings().service_name,
            "event": record.getMessage(),
            "trace_id": format(span.trace_id, "032x") if span.is_valid else None,
        }
        entry.update({f: getattr(record, f) for f in FIELDS if getattr(record, f, None) is not None})
        if record.exc_info:
            # Type and location only: exception messages can contain personal data.
            entry["exception"] = record.exc_info[0].__name__
            entry["stack"] = [f"{f.filename}:{f.lineno} {f.name}" for f in
                              traceback.extract_tb(record.exc_info[2])[-6:]]
        return json.dumps(entry, default=str)


def setup_logging() -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    logger.handlers = [handler]
    logger.setLevel(get_settings().log_level)
    logger.propagate = False
    logging.getLogger("uvicorn.access").disabled = True


def log(event: str, level: str = "INFO", exc_info=None, **fields) -> None:
    unknown = set(fields) - set(FIELDS)
    if unknown:
        raise ValueError(f"Log fields not in the schema: {sorted(unknown)}")
    fields.setdefault("correlation_id", correlation_id.get() or None)
    extra = {k: v for k, v in fields.items() if v is not None}
    logger.log(logging.getLevelName(level), event, extra=extra, exc_info=exc_info)
