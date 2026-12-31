"""Facility and engineering: assets, calibration, qualification, maintenance,
monitoring, cleaning, pest control and waste (db/sql/0019, 0020)."""

from migrations.sqlfile import run

revision = "0014_engineering"
down_revision = "0013_stream_c_completion"


def upgrade() -> None:
    run("0019_engineering.sql")
    run("0020_facility.sql")


def downgrade() -> None:
    raise NotImplementedError("restore from backup under change control")
