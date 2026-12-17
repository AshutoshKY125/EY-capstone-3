import json
import logging
from datetime import datetime, timezone

import pytest

from common import http
from common.auth import MATRIX
from common.catalogue import CATALOGUE, Envelope
from common.context import patient_ref
from common.errors import AppError
from common.http import CircuitBreaker
from common.logging import JsonFormatter, log

BOOKED = {"patient_id": "P-1", "appointment_id": "A-1", "doctor_id": "D-01", "slot_id": "S-1",
          "slot": "2026-12-18T10:30:00Z", "department": "dermatology", "channel": "agent"}


def envelope(**change) -> dict:
    return {"event_id": "f3b1aaaa", "event_type": "AppointmentBooked", "event_version": 1,
            "occurred_at": datetime.now(timezone.utc).isoformat(), "producer": "appointment-service",
            "correlation_id": "c-1", "data": BOOKED} | change


def test_consumer_accepts_the_booked_contract_and_added_fields():
    Envelope(**envelope()).validated()
    Envelope(**envelope(data=BOOKED | {"added_later": 1})).validated()


@pytest.mark.parametrize("change", [
    {"event_type": "Unknown"}, {"event_version": 2}, {"data": {"patient_id": "P-1"}}, {"event_id": ""}])
def test_invalid_events_are_refused(change):
    with pytest.raises(ValueError):
        Envelope(**envelope(**change)).validated()


def test_no_contract_names_personal_or_clinical_text():
    banned = {"name", "phone", "email", "address", "date_of_birth", "insurance_id", "note", "diagnosis"}
    for name, (_, model, _) in CATALOGUE.items():
        assert not banned & set(model.model_fields), name


def test_patient_ref_is_stable_and_hides_the_id():
    assert patient_ref("P-1001") == patient_ref("P-1001") != patient_ref("P-1002")
    assert "1001" not in patient_ref("P-1001")


def test_log_rejects_fields_outside_the_schema():
    with pytest.raises(ValueError):
        log("patient.read", name="A Person")


def test_log_never_contains_the_exception_message():
    try:
        raise RuntimeError("phone 9999999999")
    except RuntimeError:
        import sys
        record = logging.LogRecord("x", logging.ERROR, __file__, 1, "request.error", (), sys.exc_info())
    line = JsonFormatter().format(record)
    assert json.loads(line)["exception"] == "RuntimeError"
    assert "9999999999" not in line


def test_circuit_opens_after_failures_and_recovers():
    breaker = CircuitBreaker("lab", threshold=2, reset_seconds=0.05)
    breaker.record(False)
    assert breaker.allow()
    breaker.record(False)
    assert not breaker.allow()
    import time
    time.sleep(0.06)
    assert breaker.allow()  # one trial call
    breaker.record(True)
    assert breaker.allow()


def test_calls_retry_reads_but_not_writes(monkeypatch):
    attempts = []

    def fail(*_, **__):
        attempts.append(1)
        raise http.httpx.ConnectError("down")
    monkeypatch.setattr(http._client(), "request", fail)
    monkeypatch.setattr(http.time, "sleep", lambda _: None)
    for method, expected in (("GET", 3), ("POST", 1)):
        attempts.clear()
        http._breakers.clear()
        with pytest.raises(AppError) as error:
            http.call("lab", method, "/v1/x", token="t")  # noqa: S106
        assert (len(attempts), error.value.code) == (expected, "DEP_UNAVAILABLE")


def test_only_clinicians_write_clinical_records():
    assert {r for r, p in MATRIX.items() if "W" in p.get("emr", "")} == {"doctor"}
    assert "emr" not in MATRIX["sre"] and "patient" not in MATRIX["sre"]


def test_error_texts_never_leave_in_a_trace():
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    from common.telemetry import WithoutErrorTexts

    memory, provider = InMemorySpanExporter(), TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(WithoutErrorTexts(memory)))
    try:
        with provider.get_tracer("t").start_as_current_span("INSERT patient"):
            raise ValueError("Key (name, phone)=(asha verma, +919900000000) already exists")
    except ValueError:
        pass
    span = memory.get_finished_spans()[0]
    assert span.status.status_code.name == "ERROR"
    assert "verma" not in span.to_json() and "9900000000" not in span.to_json()
    assert span.events[0].attributes["exception.type"] == "ValueError"
