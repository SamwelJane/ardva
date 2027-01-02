"""Branding of a company's workspace (db/sql/0040_tenant_branding.sql)."""

from migrations.sqlfile import run

revision = "0034_tenant_branding"
down_revision = "0033_platform_console"


def upgrade() -> None:
    run("0040_tenant_branding.sql")


def downgrade() -> None:
    raise NotImplementedError("restore from backup under change control")
