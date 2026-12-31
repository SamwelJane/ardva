"""Warehouse (db/sql/0016) and production with the QC laboratory (db/sql/0017)."""

from migrations.sqlfile import run

revision = "0012_warehouse_production"
down_revision = "0011_quality_records"


def upgrade() -> None:
    run("0016_warehouse.sql")
    run("0017_production_lab.sql")


def downgrade() -> None:
    raise NotImplementedError("restore from backup under change control")
