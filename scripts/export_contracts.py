"""Writes the API and event contracts, or with --check fails when they differ from the code.

A changed contract therefore has to be committed, where consumers can review it.
"""
import base64
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "common"))
DUMP = "import json; from {} import app; print('@@' + json.dumps(app.openapi()))"


def openapi(folder: Path, module: str = "app.main") -> dict:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(ROOT / "common"), str(ROOT)]), "PATIENT_REF_HMAC_KEY": "export",
           "JWT_PRIVATE_KEY_B64": base64.b64encode(key).decode()}
    result = subprocess.run([sys.executable, "-c", DUMP.format(module)], cwd=folder, env=env,
                            capture_output=True, text=True, check=True)
    return json.loads(result.stdout.split("@@", 1)[1])


def contracts() -> dict[Path, dict]:
    from common.catalogue import CATALOGUE, Envelope

    files = {p.parents[1] / "openapi.json": openapi(p.parents[1])
             for p in sorted((ROOT / "services").glob("*/app/main.py"))}
    files[ROOT / "agents/orchestrator/openapi.json"] = openapi(ROOT, "agents.orchestrator.main")
    files[ROOT / "events/schemas/envelope.json"] = Envelope.model_json_schema()
    catalogue = {}
    for name, (topic, model, consumers) in CATALOGUE.items():
        files[ROOT / f"events/schemas/{name}.json"] = model.model_json_schema()
        catalogue[name] = {"topic": topic, "version": 1, "consumers": list(consumers)}
    files[ROOT / "events/catalogue.json"] = catalogue
    return files


def main() -> None:
    changed = []
    for path, content in contracts().items():
        text = json.dumps(content, indent=2) + "\n"
        if "--check" in sys.argv:
            if not path.exists() or path.read_text("utf-8") != text:
                changed.append(str(path.relative_to(ROOT)))
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, "utf-8", newline="\n")
    if changed:
        raise SystemExit("Contracts differ; run scripts/export_contracts.py:\n  " + "\n  ".join(changed))
    print("Contracts are up to date" if "--check" in sys.argv else "Contracts written")


if __name__ == "__main__":
    main()
