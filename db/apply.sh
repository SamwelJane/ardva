#!/usr/bin/env bash
# Applies the SQL migrations to a database. Used by tests and local set-up;
# production runs the same files through Alembic (backend/migrations).
#   PGHOST, PGPORT, PGUSER (a superuser or the DBA role), and $1 = database name
set -euo pipefail
DB="${1:?database name}"
HERE="$(cd "$(dirname "$0")" && pwd)"
psql -v ON_ERROR_STOP=1 -q -d postgres -f "$HERE/sql/0001_roles.sql"
for f in "$HERE"/sql/cluster_*.sql; do psql -v ON_ERROR_STOP=1 -q -d postgres -f "$f"; done
psql -v ON_ERROR_STOP=1 -q -d postgres -c "DROP DATABASE IF EXISTS \"$DB\" WITH (FORCE)" -c "CREATE DATABASE \"$DB\" OWNER ardva_owner"
for f in "$HERE"/sql/0*.sql; do
  [ "$(basename "$f")" = "0001_roles.sql" ] && continue
  { echo "SET ROLE ardva_owner;"; cat "$f"; } | psql -v ON_ERROR_STOP=1 -q -d "$DB" -f -
done
echo "applied: $(ls "$HERE"/sql/0*.sql | wc -l) files to $DB"
