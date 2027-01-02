#!/usr/bin/env bash
# Ardva Solutions on-premise installer.
#   sudo ./install.sh --version 1.3.0 --tls-dir /etc/ardva/tls [--images images.tar] [--url https://ardva.site.local]
# 1. checks the server (Docker, Compose, disk, memory, port 443, the TLS files);
# 2. writes .env with new random secrets (once; an existing .env is kept);
# 3. loads the images (from images.tar for a server without internet) and starts the stack;
# 4. waits for the application and runs the installation qualification (iq/iq_check.py), keeping its report.
# The first Ardva staff member is then added with: docker compose exec api python -m app.cli create-staff --email ... --name ...
set -euo pipefail
cd "$(dirname "$0")"
VERSION=""; TLS=""; IMAGES=""; URL=""
while [ $# -gt 0 ]; do
  case "$1" in
    --version) VERSION="$2"; shift 2 ;;
    --tls-dir) TLS="$2"; shift 2 ;;
    --images) IMAGES="$2"; shift 2 ;;
    --url) URL="$2"; shift 2 ;;
    *) echo "unknown option $1" >&2; exit 2 ;;
  esac
done
[ -n "$VERSION" ] && [ -n "$TLS" ] || { echo "usage: install.sh --version X --tls-dir DIR [--images FILE] [--url URL]" >&2; exit 2; }
fail() { echo "STOP: $*" >&2; exit 1; }
command -v docker >/dev/null || fail "Docker is not installed"
docker compose version >/dev/null 2>&1 || fail "Docker Compose v2 is not installed"
[ -f "$TLS/server.crt" ] && [ -f "$TLS/server.key" ] || fail "put server.crt and server.key in $TLS"
free_gb=$(df -Pk /var/lib/docker 2>/dev/null | awk 'NR==2 {print int($4/1024/1024)}')
[ "${free_gb:-0}" -ge 50 ] || fail "at least 50 GB free is needed under /var/lib/docker (found ${free_gb:-0} GB)"
mem_gb=$(awk '/MemTotal/ {print int($2/1024/1024)}' /proc/meminfo)
[ "$mem_gb" -ge 8 ] || fail "at least 8 GB of memory is needed (found $mem_gb GB)"
if command -v ss >/dev/null && ss -ltn | awk '{print $4}' | grep -q ':443$'; then fail "port 443 is in use"; fi
rnd() { head -c 32 /dev/urandom | base64 | tr -d '\n'; }
pw() { head -c 24 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 32; }
if [ ! -f .env ]; then
  umask 077
  cat > .env <<ENV
ARDVA_VERSION=$VERSION
ARDVA_TLS_DIR=$TLS
POSTGRES_PASSWORD=$(pw)
ARDVA_APP_PASSWORD=$(pw)
ARDVA_PLATFORM_PASSWORD=$(pw)
ARDVA_REPORTING_PASSWORD=$(pw)
ARDVA_SECRET_BOX_KEY=$(rnd)
ARDVA_BADGE_PEPPER=$(rnd)
ENV
  [ -n "$URL" ] && echo "ARDVA_PUBLIC_URL=$URL" >> .env
  echo "wrote .env (keep a copy in the site's safe: the secret box key opens stored authenticator and webhook secrets)"
else
  sed -i "s/^ARDVA_VERSION=.*/ARDVA_VERSION=$VERSION/" .env
fi
[ -n "$IMAGES" ] && docker load -i "$IMAGES"
docker compose -f docker-compose.onprem.yml --env-file .env up -d
for _ in $(seq 1 60); do
  docker compose -f docker-compose.onprem.yml exec -T api python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health')" 2>/dev/null && break
  sleep 5
done
set -a; . ./.env; set +a
mkdir -p iq-reports
stamp=$(date -u +%Y%m%dT%H%M%SZ)
docker compose -f docker-compose.onprem.yml run --rm --no-deps -v "$PWD/iq:/iq:ro" -v "$PWD/iq-reports:/iq-reports" -v "$PWD/../../db/sql:/sql:ro" \
  -e IQ_DATABASE_URL="postgresql://postgres:${POSTGRES_PASSWORD}@db:5432/ardva" migrate \
  python /iq/iq_check.py --manifest /iq/approved-configuration.json --sql-dir /sql ${URL:+--url "$URL"} --out "/iq-reports/iq-$stamp" --by "${SUDO_USER:-$USER}" \
  || echo "The IQ check found differences: see iq-reports/iq-$stamp.txt before the system is used."
echo "Installed Ardva Solutions $VERSION. IQ report: iq-reports/iq-$stamp.txt"
