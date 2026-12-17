"""Reads the generated synthetic data files."""
import json
import os
from pathlib import Path


def load(name: str) -> list[dict]:
    return json.loads((Path(os.environ.get("SEED_DIR", "/srv/seed")) / f"{name}.json").read_text("utf-8"))
