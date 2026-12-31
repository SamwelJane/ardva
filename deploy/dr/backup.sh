#!/usr/bin/env bash
# Nightly base backup with a manifest (pg_verifybackup checks it), kept with the WAL archive.
#   PGHOST PGPORT PGUSER (a replication-capable DBA role), BACKUP_DIR
set -euo pipefail
: "${BACKUP_DIR:?set BACKUP_DIR}"
stamp="$(date -u +%Y%m%dT%H%M%SZ)"
dest="$BACKUP_DIR/base-$stamp"
pg_basebackup -D "$dest" -Fp -X stream -c fast --manifest-checksums=SHA256 -l "ardva $stamp"
pg_verifybackup "$dest"
echo "$dest"
