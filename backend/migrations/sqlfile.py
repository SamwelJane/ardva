"""Runs one reviewed SQL file from db/sql inside the migration transaction.

The file is sent to the driver without parameters, so psycopg uses the simple
query protocol, which accepts several statements and PL/pgSQL bodies in one call.
"""

import os
from pathlib import Path
from typing import Any

from alembic import op

SQL_DIR = Path(os.environ.get("ARDVA_SQL_DIR", Path(__file__).resolve().parents[2] / "db" / "sql"))


def run(name: str) -> None:
    sql = (SQL_DIR / name).read_text(encoding="utf-8")
    raw: Any = op.get_bind().connection.driver_connection
    with raw.cursor() as cur:
        cur.execute(sql)
