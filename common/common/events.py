"""Outbox relay and idempotent consumer (guide 4.3)."""
import asyncio
import json
import uuid
from collections.abc import Callable

from opentelemetry import trace
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from .catalogue import CATALOGUE, Envelope
from .config import get_settings
from .context import correlation_id, new_correlation_id, patient_ref, utcnow
from .db import FailedWork, OutboxEvent, ProcessedEvent, SessionLocal
from .logging import log
from .telemetry import (
    context_from,
    current_traceparent,
    events_consumed,
    events_dead_lettered,
    events_latency_ms,
    events_published,
    outbox_backlog,
    start_at_zero,
    tracer,
)

EventHandler = Callable[[Session, dict, Envelope], None]


def publish(db: Session, event_type: str, data: dict) -> str:
    """Store an event in the caller's transaction; the relay sends it after the commit."""
    envelope = Envelope(
        event_id=str(uuid.uuid4()), event_type=event_type, event_version=1, occurred_at=utcnow(),
        producer=get_settings().service_name, correlation_id=correlation_id.get() or new_correlation_id(),
        traceparent=current_traceparent(),
        patient_ref=patient_ref(data["patient_id"]) if data.get("patient_id") else None,
        data=json.loads(json.dumps(data, default=lambda v: v.isoformat())),
    ).validated()
    db.add(OutboxEvent(event_id=envelope.event_id, event_type=event_type,
                       payload=envelope.model_dump(mode="json")))
    return envelope.event_id


class OutboxRelay:
    def __init__(self, transport, interval: float = 0.5):
        self.transport, self.interval = transport, interval

    async def run(self) -> None:
        while True:
            try:
                sent = await self.relay_once()
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # broker or database down: rows stay pending
                log("outbox.relay_failed", "ERROR", error_code="EVENT_PUBLISH_FAILED",
                    exc_info=(type(exc), exc, exc.__traceback__))
                sent = 0
                await asyncio.sleep(3)
            if not sent:
                await asyncio.sleep(self.interval)

    async def relay_once(self) -> int:
        db = SessionLocal()
        try:
            rows = await asyncio.to_thread(lambda: db.scalars(
                select(OutboxEvent).where(OutboxEvent.status == "pending").order_by(OutboxEvent.created_at)
                .limit(50).with_for_update(skip_locked=True)).all())
            for row in rows:
                with tracer.start_as_current_span(
                        "event.publish", context=context_from(row.payload["traceparent"]),
                        attributes={"event_type": row.event_type, "event_id": row.event_id}):
                    body = {**row.payload, "traceparent": current_traceparent() or row.payload["traceparent"]}
                    await self.transport.publish(CATALOGUE[row.event_type][0], json.dumps(body).encode(),
                                                 row.event_id, row.event_type)
                row.status, row.sent_at = "sent", utcnow()
                events_published.add(1, {"event_type": row.event_type,
                                         "service": get_settings().service_name})
                log("event.published", event_type=row.event_type, event_id=row.event_id,
                    correlation_id=row.payload["correlation_id"])
            backlog = await asyncio.to_thread(lambda: db.scalar(
                select(func.count()).select_from(OutboxEvent).where(OutboxEvent.status == "pending")))
            outbox_backlog.set(backlog, {"service": get_settings().service_name})
            return len(rows)
        finally:
            # Rows already sent are kept as sent even if a later one failed.
            await asyncio.to_thread(db.commit)
            await asyncio.to_thread(db.close)


class EventConsumer:
    def __init__(self, transport, subscription: str, handlers: dict[str, EventHandler]):
        self.transport, self.subscription, self.handlers = transport, subscription, handlers
        for event_type in handlers:
            if subscription not in CATALOGUE[event_type][2]:
                raise ValueError(f"{subscription} is not a catalogued subscriber of {event_type}")
        service = get_settings().service_name
        start_at_zero(events_dead_lettered, *({"event_type": e, "service": service} for e in (*handlers, "unknown")))

    async def run(self) -> None:
        topics = sorted({CATALOGUE[e][0] for e in self.handlers})
        await asyncio.gather(*(self._consume(t) for t in topics))

    async def _consume(self, topic: str) -> None:
        while True:
            try:
                await self.transport.consume(topic, self.subscription, self.on_message)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log("event.consumer_failed", "ERROR", error_code="DEP_UNAVAILABLE",
                    exc_info=(type(exc), exc, exc.__traceback__))
                await asyncio.sleep(3)

    async def on_message(self, body: bytes, delivery_count: int) -> str:
        outcome = await asyncio.to_thread(self.process, body, delivery_count)
        if outcome == "retry":
            await asyncio.sleep(min(2 ** (delivery_count - 1), 10))
        return outcome

    def process(self, body: bytes, delivery_count: int = 1) -> str:
        try:
            envelope = Envelope.model_validate_json(body).validated()
        except (ValidationError, ValueError):
            # No trace can be continued, because the message that would carry it is unreadable. This starts a new one.
            unreadable = {"event_type": "unknown", "error_code": "VALIDATION_ERROR"}
            with tracer.start_as_current_span("event.consume", attributes=unreadable) as span:
                span.set_status(trace.Status(trace.StatusCode.ERROR))
                self._dead_letter("unknown", "unparsed", "VALIDATION_ERROR", None)
            return "dead"

        token = correlation_id.set(envelope.correlation_id)
        labels = {"event_type": envelope.event_type, "service": get_settings().service_name}
        try:
            handler = self.handlers.get(envelope.event_type)
            if handler is None:
                return "ack"
            with tracer.start_as_current_span(
                    "event.consume", context=context_from(envelope.traceparent),
                    attributes={"event_type": envelope.event_type, "event_id": envelope.event_id,
                                "delivery_count": delivery_count, "correlation_id": envelope.correlation_id}):
                with SessionLocal() as db:
                    # The marker and the effect commit together, so a duplicate has no second effect.
                    new = db.execute(insert(ProcessedEvent).values(
                        event_id=envelope.event_id, event_type=envelope.event_type, processed_at=utcnow(),
                    ).on_conflict_do_nothing()).rowcount
                    if not new:
                        log("event.duplicate_ignored", event_type=envelope.event_type,
                            event_id=envelope.event_id)
                        return "ack"
                    handler(db, envelope.data, envelope)
                    db.commit()
            latency = (utcnow() - envelope.occurred_at).total_seconds() * 1000
            events_consumed.add(1, labels)
            events_latency_ms.record(max(latency, 0), {"event_type": envelope.event_type})
            log("event.consumed", event_type=envelope.event_type, event_id=envelope.event_id,
                duration_ms=round(latency), patient_ref=envelope.patient_ref)
            return "ack"
        except Exception as exc:
            log("event.handler_failed", "ERROR", event_type=envelope.event_type, event_id=envelope.event_id,
                error_code=getattr(exc, "code", None) or "EVENT_HANDLER_ERROR",
                exc_info=(type(exc), exc, exc.__traceback__))
            if delivery_count < get_settings().max_delivery_count:
                return "retry"
            self._dead_letter(envelope.event_type, envelope.event_id, "EVENT_DEAD_LETTER",
                              envelope.model_dump(mode="json"))
            return "dead"
        finally:
            correlation_id.reset(token)

    def _dead_letter(self, event_type: str, event_id: str, code: str, payload: dict | None) -> None:
        events_dead_lettered.add(1, {"event_type": event_type, "service": get_settings().service_name})
        log("event.dead_lettered", "ERROR", event_type=event_type, event_id=event_id, error_code=code)
        with SessionLocal() as db:
            db.add(FailedWork(kind="dead_letter", reference=event_id, error_code=code, payload=payload))
            db.commit()
