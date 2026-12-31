"""Quality management, second part: change control, complaints, returns,
recalls, suppliers, audits and management review (db/sql/0015)."""

from migrations.sqlfile import run

revision = "0011_quality_records"
down_revision = "0010_quality"


def upgrade() -> None:
    run("0015_quality_records.sql")


def downgrade() -> None:
    raise NotImplementedError("restore from backup under change control")
