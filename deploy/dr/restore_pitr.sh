#!/usr/bin/env bash
# Restores a base backup into a new data directory and replays the WAL archive up to a point in time.
#   restore_pitr.sh <base backup dir> <wal archive dir> <new data dir> <target time, e.g. "2026-12-30 10:15:00+03">
# Start the restored server with: pg_ctl -D <new data dir> -o "-p <port>" start ; it stops replaying at the target
# and is promoted (recovery_target_action = promote). Then run verify_restore.sql on every database.
set -euo pipefail
base="$1"; archive="$2"; data="$3"; target="$4"
[ -e "$data" ] && { echo "refusing to overwrite $data" >&2; exit 1; }
pg_verifybackup "$base"
cp -a "$base" "$data"
rm -f "$data/postmaster.pid" "$data/backup_manifest"
chmod 700 "$data"
cat >> "$data/postgresql.auto.conf" <<CONF
restore_command = 'cp $archive/%f %p'
recovery_target_time = '$target'
recovery_target_action = 'promote'
archive_mode = off
CONF
touch "$data/recovery.signal"
echo "restored to $data; start it to replay to $target"
