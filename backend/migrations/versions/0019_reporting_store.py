"""Read-only reporting store role grants (db/sql/0025)."""

from migrations.sqlfile import run

revision = "0019_reporting_store"
down_revision = "0018_role_sync"


def upgrade() -> None:
    run("0025_reporting_store.sql")


def downgrade() -> None:
    raise NotImplementedError("restore from backup under change control")
