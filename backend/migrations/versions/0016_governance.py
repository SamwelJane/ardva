"""Computerised systems, data integrity programme, validation master plan, AI register and imports (db/sql/0022)."""

from migrations.sqlfile import run

revision = "0016_governance"
down_revision = "0015_analytics"


def upgrade() -> None:
    run("0022_governance.sql")


def downgrade() -> None:
    raise NotImplementedError("restore from backup under change control")
