"""Standard logbook library and logbook headers (db/sql/0008, generated) and the
Training and personnel module (db/sql/0009)."""

from migrations.sqlfile import run

revision = "0006_library_training"
down_revision = "0005_documents_logbooks"


def upgrade() -> None:
    run("0008_logbook_library.sql")
    run("0009_training.sql")


def downgrade() -> None:
    raise NotImplementedError("GMP records are not rolled back; restore from backup under change control")
