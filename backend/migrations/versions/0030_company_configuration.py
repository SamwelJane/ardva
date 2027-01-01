"""Company configuration under control (db/sql/0036_company_configuration.sql)."""

from migrations.sqlfile import run

revision = "0030_company_configuration"
down_revision = "0029_training_management"


def upgrade() -> None:
    run("0036_company_configuration.sql")


def downgrade() -> None:
    raise NotImplementedError("restore from backup under change control")
