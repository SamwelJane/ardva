"""Calculated columns in the standard logbooks (db/sql/0011) and qualifications,
visitors and training effectiveness (db/sql/0012)."""

from migrations.sqlfile import run

revision = "0008_calc_personnel"
down_revision = "0007_output_worker"


def upgrade() -> None:
    run("0011_logbook_calc.sql")
    run("0012_personnel.sql")


def downgrade() -> None:
    raise NotImplementedError("restore from backup under change control")
