"""Field-level encryption for sensitive columns such as the insurance id."""
from cryptography.fernet import Fernet
from sqlalchemy import String
from sqlalchemy.types import TypeDecorator

from .config import get_settings


class Encrypted(TypeDecorator):
    impl = String
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return None if value is None else Fernet(get_settings().field_encryption_key).encrypt(
            value.encode()).decode()

    def process_result_value(self, value, dialect):
        return None if value is None else Fernet(get_settings().field_encryption_key).decrypt(
            value.encode()).decode()
