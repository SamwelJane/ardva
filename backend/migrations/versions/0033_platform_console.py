"""Platform console (db/sql/0039_platform_console.sql)."""

from migrations.sqlfile import run

revision = "0033_platform_console"
down_revision = "0032_sop_management"


def upgrade() -> None:
    run("0039_platform_console.sql")


def downgrade() -> None:
    raise NotImplementedError("restore from backup under change control")
