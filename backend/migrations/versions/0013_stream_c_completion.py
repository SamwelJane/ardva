"""Methods register, stability studies, out-of-trend records and serial numbers (db/sql/0018)."""

from migrations.sqlfile import run

revision = "0013_stream_c_completion"
down_revision = "0012_warehouse_production"


def upgrade() -> None:
    run("0018_stream_c_completion.sql")


def downgrade() -> None:
    raise NotImplementedError("restore from backup under change control")
