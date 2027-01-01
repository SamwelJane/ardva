"""Data analytics, second part: KPI governance, data source owners and saved views (db/sql/0032)."""

from migrations.sqlfile import run

revision = "0026_analytics_intelligence"
down_revision = "0025_supply_chain"


def upgrade() -> None:
    run("0032_analytics_intelligence.sql")


def downgrade() -> None:
    raise NotImplementedError("restore from backup under change control")
