"""SOP coverage decisions, regulations and their impact (db/sql/0041_sop_experience.sql)."""

from migrations.sqlfile import run

revision = "0035_sop_experience"
down_revision = "0034_tenant_branding"


def upgrade() -> None:
    run("0041_sop_experience.sql")


def downgrade() -> None:
    raise NotImplementedError("restore from backup under change control")
