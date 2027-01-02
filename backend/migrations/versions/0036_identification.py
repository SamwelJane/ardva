"""Codes on records, label templates, print and scan records (db/sql/0042_identification.sql)."""

from migrations.sqlfile import run

revision = "0036_identification"
down_revision = "0035_sop_experience"


def upgrade() -> None:
    run("0042_identification.sql")


def downgrade() -> None:
    raise NotImplementedError("restore from backup under change control")
