"""Alembic runner shared by all services.

    python -m common.migrate upgrade
    python -m common.migrate revision "message"
"""
import sys
from pathlib import Path

from alembic import command
from alembic.config import Config

from .config import get_settings


def main() -> None:
    config = Config()
    config.set_main_option("script_location", str(Path.cwd() / "migrations"))
    config.set_main_option("sqlalchemy.url", get_settings().database_url.replace("%", "%%"))
    if sys.argv[1] == "revision":
        command.revision(config, sys.argv[2], autogenerate=True, rev_id=sys.argv[3])
    else:
        command.upgrade(config, "head")


if __name__ == "__main__":
    main()
