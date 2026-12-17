"""Configuration read from environment variables (guide, Appendix B)."""
import os
from functools import lru_cache

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    service_name: str = "unnamed-service"
    log_level: str = "INFO"
    database_url: str = "sqlite://"
    db_pool_size: int = 15

    broker_url: str = ""  # amqp://... for local development
    servicebus_namespace: str = ""  # <name>.servicebus.windows.net on Azure
    max_delivery_count: int = 5

    jwt_issuer: str = "smart-hospital-identity"
    jwt_audience: str = "smart-hospital"
    jwt_public_key_url: str = "http://identity-service:8000/.well-known/jwks.json"
    service_client_secret: str = ""

    patient_ref_hmac_key: str = ""
    field_encryption_key: str = ""

    applicationinsights_connection_string: str = ""
    otel_exporter_otlp_endpoint: str = ""

    http_timeout_seconds: float = 3.0


@lru_cache
def get_settings() -> Settings:
    return Settings()


def service_url(name: str) -> str:
    """Base URL of another service, for example PATIENT_URL."""
    return os.environ.get(f"{name.upper()}_URL", f"http://{name.replace('_', '-')}-service:8000")
