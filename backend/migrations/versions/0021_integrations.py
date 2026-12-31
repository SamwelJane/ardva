"""Outbound API keys, webhooks, email and SMS notification rules and the outbox (db/sql/0027)."""

from migrations.sqlfile import run

revision = "0021_integrations"
down_revision = "0020_migration"


def upgrade() -> None:
    run("0027_integrations.sql")


def downgrade() -> None:
    raise NotImplementedError("restore from backup under change control")
