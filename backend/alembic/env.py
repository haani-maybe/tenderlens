from alembic import context
from sqlalchemy import engine_from_config, pool

from app import models  # noqa: F401  (registers tables on Base.metadata)
from app.db import Base

config = context.config
target_metadata = Base.metadata

if context.is_offline_mode():
    raise SystemExit("Offline migrations are not supported; run against a database.")

connectable = engine_from_config(config.get_section(config.config_ini_section), prefix="sqlalchemy.",
                                 poolclass=pool.NullPool)
with connectable.connect() as connection:
    # render_as_batch lets later ALTER TABLE migrations work on SQLite (tests) as well as Postgres
    context.configure(connection=connection, target_metadata=target_metadata, render_as_batch=True,
                      compare_type=True)
    with context.begin_transaction():
        context.run_migrations()
