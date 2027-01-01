"""Training and personnel, third part (db/sql/0035)."""

from migrations.sqlfile import run

revision = "0029_training_management"
down_revision = "0028_production_lab_management"


def upgrade() -> None:
    run("0035_training_management.sql")


def downgrade() -> None:
    raise NotImplementedError("restore from backup under change control")
