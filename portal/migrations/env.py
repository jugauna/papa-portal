"""Alembic corre desde init_db al arrancar; no hace falta el CLI en producción."""

from alembic import context

from portal import models  # noqa: F401  registra las tablas en Base.metadata
from portal.db import Base, engine


def _run(connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        # SQLite no tiene ALTER COLUMN: batch rearma la tabla cuando hace falta.
        render_as_batch=True,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


connection = context.config.attributes.get("connection")
if connection is None:
    with engine.connect() as conn:
        _run(conn)
else:
    _run(connection)
