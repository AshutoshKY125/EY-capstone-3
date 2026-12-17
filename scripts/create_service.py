"""Creates the folder skeleton of a service from the shared template. Existing files are kept.

    python scripts/create_service.py billing
"""
import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]

ENV_PY = '''from alembic import context
from app import models  # noqa: F401  registers this service's tables
from common.db import Base, engine

with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
'''

MAKO = '''"""${message}"""
import common.crypto
import sqlalchemy as sa
from alembic import op
${imports if imports else ""}
revision = ${repr(up_revision)}
down_revision = ${repr(down_revision)}
branch_labels = None
depends_on = None


def upgrade() -> None:
    ${upgrades if upgrades else "pass"}


def downgrade() -> None:
    ${downgrades if downgrades else "pass"}
'''

DOCKERFILE = '''# Build from the repository root: docker build -f services/NAME/Dockerfile .
FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/srv/common SEED_DIR=/srv/seed
WORKDIR /srv/service
COPY common/requirements.txt /tmp/common.txt
RUN pip install --no-cache-dir -r /tmp/common.txt
COPY services/NAME/requirements.txt /tmp/service.txt
RUN pip install --no-cache-dir -r /tmp/service.txt && useradd --uid 10001 --no-create-home app
COPY common/common /srv/common/common
COPY data/seed /srv/seed
COPY services/NAME/ /srv/service/
USER app
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --start-period=20s --retries=5 \\
    CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/health', timeout=2)"]
CMD ["python", "-m", "common.start"]
'''

MAIN = '''"""NAME service."""
from common.service import create_app

app = create_app("SUBSCRIPTION", [])
'''


def create(name: str) -> None:
    base = ROOT / "services" / name
    files = {
        "app/__init__.py": "", "app/main.py": MAIN.replace("SUBSCRIPTION", name.replace("_", "-")),
        "app/models.py": "from common.db import Base  # noqa: F401\n",
        "migrations/env.py": ENV_PY, "migrations/script.py.mako": MAKO, "migrations/versions/.gitkeep": "",
        "Dockerfile": DOCKERFILE, "requirements.txt": "", "tests/.gitkeep": "",
    }
    for path, content in files.items():
        target = base / path
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content.replace("NAME", name), "utf-8", newline="\n")


if __name__ == "__main__":
    for service in sys.argv[1:]:
        create(service)
