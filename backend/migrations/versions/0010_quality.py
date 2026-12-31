"""Quality management, first part: deviations and CAPA (db/sql/0014)."""

from migrations.sqlfile import run

revision = "0010_quality"
down_revision = "0009_paper_pages"


def upgrade() -> None:
    run("0014_quality.sql")


def downgrade() -> None:
    raise NotImplementedError("restore from backup under change control")
