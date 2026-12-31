"""Role sync for companies that switched modules on before a release added permissions or roles (db/sql/0024)."""

from migrations.sqlfile import run

revision = "0018_role_sync"
down_revision = "0017_reports"


def upgrade() -> None:
    run("0024_role_sync.sql")


def downgrade() -> None:
    raise NotImplementedError("restore from backup under change control")
