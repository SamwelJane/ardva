"""Sign-in helper and platform staff accounts (db/sql/0005)."""

from migrations.sqlfile import run

revision = "0004_auth_platform_staff"
down_revision = "0003_permissions_grants"


def upgrade() -> None:
    run("0005_auth_platform_staff.sql")


def downgrade() -> None:
    raise NotImplementedError("restore from backup under change control")
