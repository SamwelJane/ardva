"""Single sign-on: the company's directory and linked accounts (db/sql/0030)."""

from migrations.sqlfile import run

revision = "0024_sso"
down_revision = "0023_validation"


def upgrade() -> None:
    run("0030_sso.sql")


def downgrade() -> None:
    raise NotImplementedError("restore from backup under change control")
