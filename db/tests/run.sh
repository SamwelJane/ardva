#!/usr/bin/env bash
# Applies the migrations once, copies that database for each test file and runs it. Exit code 1 on any failure.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
status=0
"$HERE/../apply.sh" ardva_db_template >/dev/null
for test in "$HERE"/test_*.sql; do
  name="$(basename "$test" .sql)"
  db="ardva_db_${name#test_}"
  psql -X -q -d postgres -v ON_ERROR_STOP=1 -c "DROP DATABASE IF EXISTS \"$db\" WITH (FORCE)" \
    -c "CREATE DATABASE \"$db\" TEMPLATE ardva_db_template OWNER ardva_owner" 2>/dev/null
  out="$(cd "$HERE" && psql -X -q -d "$db" -f "$test" 2>&1 | grep -E '^(PASS|FAIL|RESULT|psql:|ERROR)' || true)"
  echo "== $name"
  echo "$out"
  echo "$out" | grep -q '^RESULT .* 0 failed$' || status=1
done
exit $status
