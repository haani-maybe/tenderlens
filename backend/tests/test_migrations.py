import os
import subprocess
import sys
import tempfile
import textwrap


def run_py(code: str, db_url: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "DATABASE_URL": db_url, "UPLOAD_DIR": tempfile.mkdtemp()}
    return subprocess.run([sys.executable, "-c", textwrap.dedent(code)], env=env, cwd=os.getcwd(),
                          capture_output=True, text=True)


def new_db() -> str:
    return f"sqlite:///{tempfile.mkdtemp()}/m.db"


def test_fresh_database_matches_models():
    """After upgrading to head, the models and the migrated schema must not differ.
    If this fails, a model changed without a new migration: run `alembic revision --autogenerate`."""
    r = run_py("""
        from alembic.autogenerate import compare_metadata
        from alembic.migration import MigrationContext
        from app.db import Base, engine
        from app.migrate import run_migrations
        run_migrations()
        with engine.connect() as c:
            diff = compare_metadata(MigrationContext.configure(c, opts={"compare_type": True}), Base.metadata)
        print("DIFF", diff)
        assert diff == [], diff
    """, new_db())
    assert r.returncode == 0, r.stdout + r.stderr


def test_legacy_database_is_adopted_not_recreated():
    """A database made by the old create_all() (tables, no alembic_version) keeps its data."""
    url = new_db()
    # The old create_all() schema equals revision 0001; build it that way, then drop the version table.
    r = run_py("""
        from alembic import command
        from sqlalchemy import text
        from app.db import SessionLocal, engine
        from app.migrate import alembic_config
        command.upgrade(alembic_config(), "0001")
        with engine.begin() as c:
            c.execute(text("DROP TABLE alembic_version"))
            c.execute(text("INSERT INTO firms (name, sectors, ntn, epads_registered, atl_active, years_experience,"
                           " turnover, past_contracts) VALUES ('Legacy Co', '[]', '', 0, 0, 0, '{}', '[]')"))
    """, url)
    assert r.returncode == 0, r.stderr
    r = run_py("""
        from sqlalchemy import inspect
        from app.db import SessionLocal, engine
        from app.migrate import run_migrations
        from app.models import Firm
        run_migrations()
        run_migrations()  # running twice is harmless
        assert "alembic_version" in inspect(engine).get_table_names()
        assert [f.name for f in SessionLocal().query(Firm).all()] == ["Legacy Co"]
    """, url)
    assert r.returncode == 0, r.stdout + r.stderr


def test_downgrade_and_upgrade_again():
    r = run_py("""
        from alembic import command
        from sqlalchemy import inspect
        from app.db import engine
        from app.migrate import alembic_config, run_migrations
        run_migrations()
        command.downgrade(alembic_config(), "base")
        assert "tenders" not in inspect(engine).get_table_names()
        command.upgrade(alembic_config(), "head")
        assert "tenders" in inspect(engine).get_table_names()
    """, new_db())
    assert r.returncode == 0, r.stdout + r.stderr
