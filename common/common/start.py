"""Container entry point. Runs migrations and seed data first when RUN_MIGRATIONS is true."""
import os
import subprocess
import sys
from pathlib import Path


def main() -> None:
    if os.environ.get("RUN_MIGRATIONS", "").lower() == "true":
        subprocess.run([sys.executable, "-m", "common.migrate", "upgrade"], check=True)
        if Path("app/seed.py").exists():
            subprocess.run([sys.executable, "-m", "app.seed"], check=True)
    if "--migrate-only" in sys.argv:
        return
    os.execvp("uvicorn", ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"])


if __name__ == "__main__":
    main()
