"""Creates .env with fresh random secrets for local development. Never commit the result.

    pip install cryptography==44.0.3 && python scripts/init_env.py
"""
import base64
import secrets
from pathlib import Path

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

TARGET = Path(__file__).parents[1] / ".env"


def main() -> None:
    if TARGET.exists():
        raise SystemExit(".env already exists; delete it first to create new secrets")
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    values = {
        "PG_PASSWORD": secrets.token_urlsafe(18),
        "BROKER_PASSWORD": secrets.token_urlsafe(18),
        "SERVICE_CLIENT_SECRET": secrets.token_urlsafe(32),
        "PATIENT_REF_HMAC_KEY": secrets.token_hex(32),
        "FIELD_ENCRYPTION_KEY": Fernet.generate_key().decode(),
        "DEMO_PASSWORD": "Care-" + secrets.token_urlsafe(8),
        "JWT_PRIVATE_KEY_B64": base64.b64encode(key).decode(),
    }
    TARGET.write_text("".join(f"{k}={v}\n" for k, v in values.items()), "utf-8")
    print("Created .env. The demo users share the DEMO_PASSWORD value in that file.")


if __name__ == "__main__":
    main()
