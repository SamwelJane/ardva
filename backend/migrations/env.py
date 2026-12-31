"""Alembic environment. Every migration runs as ardva_owner, so the owner of
every object is the same role, whatever account the deployment connects with.
Roles themselves (db/sql/0001_roles.sql) are created once per cluster by the DBA."""

import os

from alembic import context
from sqlalchemy import create_engine, text

url = os.environ["ARDVA_MIGRATION_DATABASE_URL"]


def run() -> None:
    engine = create_engine(url)
    with engine.connect() as conn:
        conn.execute(text("SET ROLE ardva_owner"))
        conn.commit()
        context.configure(connection=conn, version_table_schema="public", transaction_per_migration=True)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    raise SystemExit("offline mode is not used: migrations are reviewed as SQL in db/sql")
run()
