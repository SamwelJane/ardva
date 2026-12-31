"""Company document layout and the worker's company list (db/sql/0010).
Needs the ardva_worker role (db/sql/cluster_0002_worker_role.sql, run by the DBA)."""

from migrations.sqlfile import run

revision = "0007_output_worker"
down_revision = "0006_library_training"


def upgrade() -> None:
    run("0010_output_worker.sql")


def downgrade() -> None:
    raise NotImplementedError("restore from backup under change control")
