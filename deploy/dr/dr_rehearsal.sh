#!/usr/bin/env bash
# Disaster recovery rehearsal on one machine, run monthly (and in the nightly CI job):
#   1. a primary with WAL archiving, migrated, with a company and records;
#   2. a base backup; more records; the target time T; records after T;
#   3. a restore to T into a new data directory, replayed from the archive;
#   4. the restored database: the audit trail of every company verifies, the counts at T match the source, and
#      nothing made after T is there. Prints the restore time against the 4-hour RTO and the archive interval
#      against the 15-minute RPO.
# Needs the PostgreSQL 16 server binaries (PGBIN) and runs them as the current user (not root).
set -euo pipefail
PGBIN="${PGBIN:-/usr/lib/postgresql/16/bin}"
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
WORK="${DR_WORK:-$(mktemp -d)}"
P1="${DR_PORT:-5440}"; P2=$((P1 + 1))
export PGHOST="$WORK" PGUSER="$(whoami)" PATH="$PGBIN:$PATH"
mkdir -p "$WORK/archive"
"$PGBIN/initdb" -D "$WORK/primary" -A trust -U "$PGUSER" >/dev/null
{ cat "$HERE/postgresql-wal.conf" | sed "s#/var/lib/ardva/wal-archive#$WORK/archive#g"; echo "listen_addresses = ''"; echo "unix_socket_directories = '$WORK'"; } >> "$WORK/primary/postgresql.conf"
"$PGBIN/pg_ctl" -D "$WORK/primary" -o "-p $P1" -l "$WORK/primary.log" -w start >/dev/null
trap '"$PGBIN/pg_ctl" -D "$WORK/primary" -m fast stop >/dev/null 2>&1 || true; "$PGBIN/pg_ctl" -D "$WORK/restored" -m fast stop >/dev/null 2>&1 || true' EXIT
export PGPORT=$P1
"$ROOT/db/apply.sh" ardva >/dev/null
q() { psql -X -q -At -d ardva -v ON_ERROR_STOP=1 -c "$1"; }
q "SET ROLE ardva_platform; SELECT core.provision_tenant('DEMO', 'Demo company (DR rehearsal)', 'on_premise', 'pharma', 'Africa/Nairobi', true, 'admin.demo', 'Demo Admin', 'admin@demo.test', 'scrypt\$x', 'DR rehearsal');" >/dev/null
TENANT=$(q "SELECT id FROM platform.tenant WHERE code = 'DEMO'")
ADMIN=$(q "SELECT id FROM core.app_user WHERE username = 'admin.demo'")
add() {  # $1 = how many departments, named with $2
  q "SET ROLE ardva_app; SELECT set_config('app.tenant_id', '$TENANT', false), set_config('app.user_id', '$ADMIN', false), set_config('app.reason', 'DR rehearsal', false);
     INSERT INTO core.department (code, name) SELECT '$2' || g, 'Department $2 ' || g || ' (demo)' FROM generate_series(1, $1) g;" >/dev/null
}
add 20 B
BACKUP_DIR="$WORK" "$HERE/backup.sh" > "$WORK/base.path"
BASE=$(tail -1 "$WORK/base.path")
add 15 C
sleep 2
T=$(q "SELECT to_char(clock_timestamp(), 'YYYY-MM-DD HH24:MI:SS.US TZH')")
EXPECTED_DEPTS=$(q "SELECT count(*) FROM core.department")
EXPECTED_EVENTS=$(q "SELECT count(*) FROM audit.audit_event")
sleep 2
add 7 D
q "SELECT pg_switch_wal()" >/dev/null
sleep 2
start=$(date +%s)
"$HERE/restore_pitr.sh" "$BASE" "$WORK/archive" "$WORK/restored" "$T" >/dev/null
sed -i "s#^archive_command.*#archive_command = ''#" "$WORK/restored/postgresql.conf"
"$PGBIN/pg_ctl" -D "$WORK/restored" -o "-p $P2" -l "$WORK/restored.log" -w start >/dev/null
for _ in $(seq 1 60); do [ "$(psql -X -At -p $P2 -d ardva -c 'SELECT pg_is_in_recovery()')" = "f" ] && break; sleep 1; done
took=$(( $(date +%s) - start ))
GOT_DEPTS=$(psql -X -At -p $P2 -d ardva -c "SELECT count(*) FROM core.department")
GOT_EVENTS=$(psql -X -At -p $P2 -d ardva -c "SELECT count(*) FROM audit.audit_event")
AFTER_T=$(psql -X -At -p $P2 -d ardva -c "SELECT count(*) FROM core.department WHERE code LIKE 'D%'")
CHAIN=$(psql -X -At -p $P2 -d ardva -f "$HERE/verify_restore.sql" | grep '^audit chain')
echo "target time        $T"
echo "departments        source at T $EXPECTED_DEPTS, restored $GOT_DEPTS, made after T $AFTER_T"
echo "audit events       source at T $EXPECTED_EVENTS, restored $GOT_EVENTS"
echo "$CHAIN"
echo "restore and replay ${took}s (RTO 4 h); WAL archived at least every 300 s (RPO 15 min)"
[ "$GOT_DEPTS" = "$EXPECTED_DEPTS" ] && [ "$GOT_EVENTS" = "$EXPECTED_EVENTS" ] && [ "$AFTER_T" = "0" ] && ! grep -q BROKEN <<<"$CHAIN" \
  && echo "RESULT DR rehearsal passed" || { echo "RESULT DR rehearsal FAILED"; exit 1; }
