"""Indexes for the KPI engine and dashboards at volume (db/sql/0028)."""

from migrations.sqlfile import run

revision = "0022_kpi_indexes"
down_revision = "0021_integrations"


def upgrade() -> None:
    run("0028_kpi_indexes.sql")


def downgrade() -> None:
    raise NotImplementedError("restore from backup under change control")
