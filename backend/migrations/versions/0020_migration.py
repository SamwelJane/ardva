"""Import and migration tools: the history loader with rehearsal, reconciliation and QA approval (db/sql/0026).
Needs db/sql/cluster_0003_history_load.sql applied once per cluster by the DBA first."""

from migrations.sqlfile import run

revision = "0020_migration"
down_revision = "0019_reporting_store"


def upgrade() -> None:
    run("0026_migration.sql")


def downgrade() -> None:
    raise NotImplementedError("restore from backup under change control")
