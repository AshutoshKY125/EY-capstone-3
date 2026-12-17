"""Deploys foundation.bicep. Cloud secrets are separate from the local ones and kept in .env.azure.

    python infra/deploy_foundation.py --what-if
    python infra/deploy_foundation.py
"""
import base64
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

ROOT = Path(__file__).parents[1]
ENV = ROOT / ".env.azure"
GROUP = os.environ.get("AZURE_GROUP", "Azure")
DATABASES = ("identity", "patient", "doctor-staff", "appointment", "emr", "lab", "pharmacy", "billing", "bed-ward",
             "notification", "agents")


def cloud_secrets() -> dict[str, str]:
    values = dict(line.split("=", 1) for line in ENV.read_text("utf-8").splitlines()) if ENV.exists() else new_secrets()
    for name in DATABASES:
        values.setdefault(f"db:{name}", secrets.token_hex(20))
    ENV.write_text("".join(f"{k}={v}\n" for k, v in values.items()), "utf-8")
    return values


def new_secrets() -> dict[str, str]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    return {
        "pg-password": "A1-" + secrets.token_hex(16),
        "service-client-secret": secrets.token_urlsafe(32),
        "patient-ref-hmac-key": secrets.token_hex(32),
        "field-encryption-key": Fernet.generate_key().decode(),
        "demo-password": "Care-" + secrets.token_urlsafe(12),
        "broker-password": secrets.token_hex(16),
        "jwt-private-key-b64": base64.b64encode(key).decode(),
    }


def main() -> None:
    values = cloud_secrets()
    password = values.pop("pg-password")
    databases = {name: values.pop(f"db:{name}") for name in DATABASES}
    flags = [a for a in sys.argv[1:] if "=" in a]  # for example deployServiceBus=true
    # Secrets go through a temporary file so that they never appear on a command line.
    with tempfile.TemporaryDirectory() as folder:
        parameters = Path(folder) / "parameters.json"
        parameters.write_text(json.dumps({"parameters": {
            "pgPassword": {"value": password}, "secrets": {"value": values},
            "databasePasswords": {"value": databases}}}), "utf-8")
        action = "what-if" if "--what-if" in sys.argv else "create"
        command = [shutil.which("az"), "deployment", "group", action, "-g", GROUP, "-n", "ashu-capstone3-foundation",
                   "-f", str(ROOT / "infra/foundation.bicep"), "--mode", "Incremental", "-p", f"@{parameters}", *flags]
        if action == "what-if":
            command[command.index("--mode"):command.index("--mode") + 2] = []
        if action == "create":
            command += ["--query", "properties.outputs", "-o", "json"]
        else:
            command += ["--result-format", "ResourceIdOnly", "--no-pretty-print", "--query",
                        "changes[?changeType!='Ignore'].[changeType,resourceId]", "-o", "tsv"]
        raise SystemExit(subprocess.run(command, check=False).returncode)


if __name__ == "__main__":
    main()
