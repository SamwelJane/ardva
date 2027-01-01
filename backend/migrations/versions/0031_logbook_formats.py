"""Logbook formats (db/sql/0037_logbook_formats.sql)."""

from migrations.sqlfile import run

revision = "0031_logbook_formats"
down_revision = "0030_company_configuration"


def upgrade() -> None:
    run("0037_logbook_formats.sql")


def downgrade() -> None:
    raise NotImplementedError("restore from backup under change control")
