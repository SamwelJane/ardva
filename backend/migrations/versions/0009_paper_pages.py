"""Pages of paper logbooks: scans, what the reader proposed, paper entries and
the signed check (db/sql/0013)."""

from migrations.sqlfile import run

revision = "0009_paper_pages"
down_revision = "0008_calc_personnel"


def upgrade() -> None:
    run("0013_paper_pages.sql")


def downgrade() -> None:
    raise NotImplementedError("restore from backup under change control")
