"""Facility and engineering, third part (db/sql/0033)."""

from migrations.sqlfile import run

revision = "0027_engineering_management"
down_revision = "0026_analytics_intelligence"


def upgrade() -> None:
    run("0033_engineering_management.sql")


def downgrade() -> None:
    raise NotImplementedError("restore from backup under change control")
