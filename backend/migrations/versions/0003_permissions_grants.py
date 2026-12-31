"""Permission catalogue, standard roles, provisioning, privileges (db/sql/0004)."""

from migrations.sqlfile import run

revision = "0003_permissions_grants"
down_revision = "0002_audit_signatures"


def upgrade() -> None:
    run("0004_permissions_provisioning_grants.sql")


def downgrade() -> None:
    raise NotImplementedError("restore from backup under change control")
