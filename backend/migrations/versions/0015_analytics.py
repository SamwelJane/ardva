"""Data analytics: KPI targets and saved month-end values (db/sql/0021)."""

from migrations.sqlfile import run

revision = "0015_analytics"
down_revision = "0014_engineering"


def upgrade() -> None:
    run("0021_analytics.sql")


def downgrade() -> None:
    raise NotImplementedError("restore from backup under change control")
