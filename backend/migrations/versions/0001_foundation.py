"""Platform foundation: schemas, tenancy, users, roles, sessions, settings,
numbering, files (db/sql/0002_foundation.sql)."""

from migrations.sqlfile import run

revision = "0001_foundation"
down_revision = None


def upgrade() -> None:
    run("0002_foundation.sql")


def downgrade() -> None:
    raise NotImplementedError("GMP schemas are not rolled back; restore from backup under change control")
