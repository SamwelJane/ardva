"""Production and QC laboratory, third part: planning, in-process control, reconciliation, corrections, reagents (db/sql/0034)."""

from migrations.sqlfile import run

revision = "0028_production_lab_management"
down_revision = "0027_engineering_management"


def upgrade() -> None:
    run("0034_production_lab_management.sql")


def downgrade() -> None:
    raise NotImplementedError("restore from backup under change control")
