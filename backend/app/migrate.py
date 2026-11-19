from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect

from .config import settings
from .db import engine

ROOT = Path(__file__).resolve().parent.parent
BASELINE = "0001"  # first migration; matches databases created by the old create_all()


def alembic_config() -> Config:
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "alembic"))
    cfg.set_main_option("sqlalchemy.url", settings.database_url.replace("%", "%%"))
    return cfg


def run_migrations() -> None:
    cfg = alembic_config()
    tables = set(inspect(engine).get_table_names())
    if "firms" in tables and "alembic_version" not in tables:
        command.stamp(cfg, BASELINE)  # adopt a pre-migration database without recreating its tables
    command.upgrade(cfg, "head")
