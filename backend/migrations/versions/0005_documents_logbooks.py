"""Document management module: documents, versions, controlled copies (db/sql/0006)
and e-logbooks (db/sql/0007)."""

from migrations.sqlfile import run

revision = "0005_documents_logbooks"
down_revision = "0004_auth_platform_staff"


def upgrade() -> None:
    run("0006_documents.sql")
    run("0007_logbooks.sql")


def downgrade() -> None:
    raise NotImplementedError("GMP records are not rolled back; restore from backup under change control")
