#!/usr/bin/env bash
# First start of the development database: roles with passwords from the environment.
set -euo pipefail
psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d postgres -f /sql/0001_roles.sql
for f in /sql/cluster_*.sql; do psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d postgres -f "$f"; done
psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d postgres \
  -c "ALTER ROLE ardva_app PASSWORD '${ARDVA_APP_PASSWORD}'" \
  -c "ALTER ROLE ardva_platform PASSWORD '${ARDVA_PLATFORM_PASSWORD}'" \
  -c "ALTER ROLE ardva_worker PASSWORD '${ARDVA_APP_PASSWORD}'" \
  -c "CREATE DATABASE ardva OWNER ardva_owner"
