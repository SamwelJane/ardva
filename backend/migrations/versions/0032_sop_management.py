"""SOP management (db/sql/0038_sop_management.sql)."""

from migrations.sqlfile import run

revision = "0032_sop_management"
down_revision = "0031_logbook_formats"


def upgrade() -> None:
    run("0038_sop_management.sql")


def downgrade() -> None:
    raise NotImplementedError("restore from backup under change control")
