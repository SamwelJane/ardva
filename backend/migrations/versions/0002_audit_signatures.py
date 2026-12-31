"""Append-only hash-chained audit trail and electronic signatures (db/sql/0003)."""

from migrations.sqlfile import run

revision = "0002_audit_signatures"
down_revision = "0001_foundation"


def upgrade() -> None:
    run("0003_audit_signatures.sql")


def downgrade() -> None:
    raise NotImplementedError("the audit trail is never rolled back")
