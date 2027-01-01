"""Warehouse, materials and sales, second part (db/sql/0031)."""

from migrations.sqlfile import run

revision = "0025_supply_chain"
down_revision = "0024_sso"


def upgrade() -> None:
    run("0031_supply_chain.sql")


def downgrade() -> None:
    raise NotImplementedError("restore from backup under change control")
