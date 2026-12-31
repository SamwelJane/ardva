"""Validation testing: protocols, scripts, runs, steps, test deviations (db/sql/0029)."""

from migrations.sqlfile import run

revision = "0023_validation"
down_revision = "0022_kpi_indexes"


def upgrade() -> None:
    run("0029_validation.sql")


def downgrade() -> None:
    raise NotImplementedError("restore from backup under change control")
