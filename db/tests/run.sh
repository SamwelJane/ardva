#!/usr/bin/env bash
# Migrates a fresh database for each test file and runs it. Exit code 1 on any failure.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
status=0
for test in "$HERE"/test_*.sql; do
  name="$(basename "$test" .sql)"
  db="ardva_db_${name#test_}"
  "$HERE/../apply.sh" "$db" >/dev/null
  out="$(cd "$HERE" && psql -X -q -d "$db" -f "$test" 2>&1 | grep -E '^(PASS|FAIL|RESULT|psql:|ERROR)' || true)"
  echo "== $name"
  echo "$out"
  echo "$out" | grep -q '^RESULT .* 0 failed$' || status=1
done
exit $status
