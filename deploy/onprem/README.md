# On-premise installation

One server or VM at the client site: Ubuntu 22.04 or 24.04 LTS, 4 vCPU, 16 GB memory, 200 GB SSD, Docker with
Compose v2, a TLS certificate for the site's address.

```bash
sudo ./install.sh --version 1.3.0 --tls-dir /etc/ardva/tls --url https://ardva.site.local [--images images.tar]
docker compose -f docker-compose.onprem.yml exec api python -m app.cli create-staff --email ops@site.example --name "Full Name"
```

`install.sh` checks the server, writes `.env` with new secrets (once; keep a copy in the site's safe), loads the
images (from `images.tar` without internet), starts the stack and runs the installation qualification:
`iq/iq_check.py` compares the deployment with `iq/approved-configuration.json` (written for each build by
`iq/make_manifest.py`) and keeps `iq-reports/iq-<time>.txt` and `.json` for the validation file.

The stack: PostgreSQL 16 with WAL archiving (`../dr/postgresql-wal.conf`), migrations, API, worker, web over
HTTPS (`nginx-tls.conf`), and a nightly base backup. Restore with `../dr/restore_pitr.sh`; rehearse monthly with
`../dr/dr_rehearsal.sh`. Copy the WAL archive and the base backups off the server with the site's backup.
