"""Numbered management reports with three signatures (db/sql/0023)."""

from migrations.sqlfile import run

revision = "0017_reports"
down_revision = "0016_governance"


def upgrade() -> None:
    run("0023_reports.sql")


def downgrade() -> None:
    raise NotImplementedError("restore from backup under change control")
