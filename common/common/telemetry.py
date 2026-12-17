"""Traces and metrics. Exports to Application Insights or an OTLP collector, whichever is configured."""
import os
import socket

from opentelemetry import metrics, propagate, trace
from opentelemetry.sdk.trace.export import SpanExporter

from .config import get_settings

tracer = trace.get_tracer("smarthospital")
meter = metrics.get_meter("smarthospital")

# Metric names and dimensions are fixed by guide 7.3.
appointments_booked = meter.create_counter("sh.appointments.booked")
appointments_noshow = meter.create_counter("sh.appointments.noshow")
opd_wait_ms = meter.create_histogram("sh.opd.wait_ms", unit="ms")
lab_turnaround_ms = meter.create_histogram("sh.lab.turnaround_ms", unit="ms")
lab_critical_alerts = meter.create_counter("sh.lab.critical_alerts")
prescriptions_issued = meter.create_counter("sh.prescriptions.issued")
pharmacy_stock_low = meter.create_counter("sh.pharmacy.stock_low")
beds_occupancy_ratio = meter.create_gauge("sh.beds.occupancy_ratio")
invoices_generated = meter.create_counter("sh.invoices.generated")
events_published = meter.create_counter("sh.events.published")
events_consumed = meter.create_counter("sh.events.consumed")
events_dead_lettered = meter.create_counter("sh.events.dead_lettered")
events_latency_ms = meter.create_histogram("sh.events.latency_ms", unit="ms")
outbox_backlog = meter.create_gauge("sh.events.outbox_backlog")
circuit_events = meter.create_counter("sh.circuit.events")
auth_failures = meter.create_counter("sh.auth.failures")


def start_at_zero(counter, *label_sets: dict) -> None:
    """Creates the series before anything happens.

    A counter that first appears with the value 1 has no earlier sample, so Prometheus sees no increase
    and an alert on the first event after a restart would never fire.
    """
    for labels in label_sets:
        counter.add(0, labels)


def setup_telemetry(app=None, engine=None) -> None:
    settings = get_settings()
    os.environ.setdefault("OTEL_SERVICE_NAME", settings.service_name)
    # Tells replicas apart. Without it their counters would overwrite each other.
    replica = os.environ.get("CONTAINER_APP_REPLICA_NAME") or socket.gethostname()
    attributes = [os.environ.get("OTEL_RESOURCE_ATTRIBUTES", ""), f"service.instance.id={replica}-{os.getpid()}",
                  f"service.version={os.environ.get('CONTAINER_APP_REVISION') or os.environ.get('APP_REVISION', 'local')}"]
    os.environ["OTEL_RESOURCE_ATTRIBUTES"] = ",".join(a for a in attributes if a)
    if settings.applicationinsights_connection_string:
        from azure.monitor.opentelemetry import configure_azure_monitor

        configure_azure_monitor(
            connection_string=settings.applicationinsights_connection_string,
            logger_name="smarthospital",
            instrumentation_options={k: {"enabled": False} for k in (
                "fastapi", "django", "flask", "psycopg2", "requests", "urllib", "urllib3")},
        )
    elif settings.otel_exporter_otlp_endpoint:
        _setup_otlp()
    else:
        return

    from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
    from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
    from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor

    if app is not None:
        # The "send" and "receive" spans say nothing that the request span does not, and cost time on every request.
        FastAPIInstrumentor.instrument_app(app, excluded_urls="health,ready", exclude_spans=["send", "receive"])
    HTTPXClientInstrumentor().instrument()
    if engine is not None:
        SQLAlchemyInstrumentor().instrument(engine=engine)


class WithoutErrorTexts(SpanExporter):
    """Removes error messages from spans. PostgreSQL, for example, repeats the name, birth date and phone number
    of a patient in the message about a duplicate. The status, error type and code stay."""

    def __init__(self, exporter: SpanExporter):
        self.exporter = exporter

    def export(self, spans):
        for span in spans:
            span._status = trace.Status(span.status.status_code)
            for event in span.events:
                event._attributes = {k: v for k, v in (event.attributes or {}).items()
                                     if k not in ("exception.message", "exception.stacktrace")}
        return self.exporter.export(spans)

    def shutdown(self) -> None:
        self.exporter.shutdown()

    def force_flush(self, timeout_millis: int = 30000) -> bool:
        return self.exporter.force_flush(timeout_millis)


def _setup_otlp() -> None:
    from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.metrics import MeterProvider
    from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    provider = TracerProvider()
    provider.add_span_processor(BatchSpanProcessor(WithoutErrorTexts(OTLPSpanExporter())))
    trace.set_tracer_provider(provider)
    reader = PeriodicExportingMetricReader(OTLPMetricExporter(), export_interval_millis=15000)
    metrics.set_meter_provider(MeterProvider(metric_readers=[reader]))
    _export_logs()


def _export_logs() -> None:
    """Sends the structured log fields. Exception messages are left out because they can hold personal data."""
    import logging

    from opentelemetry.exporter.otlp.proto.http._log_exporter import OTLPLogExporter
    from opentelemetry.sdk._logs import LoggerProvider, LoggingHandler
    from opentelemetry.sdk._logs.export import BatchLogRecordProcessor

    class SafeHandler(LoggingHandler):
        def emit(self, record: logging.LogRecord) -> None:
            if record.exc_info:
                copy = logging.makeLogRecord(record.__dict__)
                copy.exception = record.exc_info[0].__name__
                copy.exc_info = copy.exc_text = None
                record = copy
            super().emit(record)

    provider = LoggerProvider()
    provider.add_log_record_processor(BatchLogRecordProcessor(OTLPLogExporter()))
    logging.getLogger("smarthospital").addHandler(SafeHandler(logger_provider=provider))


def current_traceparent() -> str:
    carrier: dict[str, str] = {}
    propagate.inject(carrier)
    return carrier.get("traceparent", "")


def context_from(traceparent: str):
    return propagate.extract({"traceparent": traceparent} if traceparent else {})
