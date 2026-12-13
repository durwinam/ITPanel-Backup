# ITPanel-Backup 0.2.0 build report

## Implemented

- FastAPI backend and responsive dark web dashboard.
- Login with PBKDF2 password hash, random install-time session secret, secure SameSite cookies, 5-attempt/15-minute in-memory throttling and security headers.
- Manual backup launch, job status, encrypted archive history/download, settings editor and daily UTC schedule.
- Source-aware IDONT Panel path detection including installer's legacy path fallback.
- IDONT Node multi-instance discovery using systemd and `/opt/$NODE_NAME`, `/etc/$NODE_NAME`, `/var/lib/$NODE_NAME` layout.
- Remote Node collection over SSH with strict pinned host keys and safe Node-name validation.
- SQLite online snapshot; PostgreSQL `pg_dump -Fc`/`pg_restore -l`; MySQL/MariaDB `mysqldump` with explicit failures.
- TLS, WireGuard, MTG/Xray assets and extra configured paths captured where present.
- Chunked authenticated AES-256-GCM encryption with scrypt key derivation; SHA-256 manifest and read-back validation.
- Telegram document upload followed by a component health report; explicit size rejection above conservative 49 MiB Bot API cap.
- systemd installer, random free-port selection, root-only initial credentials and protected config.

## Automated checks executed

- `python3 -m compileall -q app backup_engine tests`: PASS
- `bash -n install.sh`: PASS
- `pytest -q`: 4 passed
- `node --check app/static/app.js`: PASS
- FastAPI TestClient: health endpoint, login, config endpoint and dashboard: PASS
- Isolated end-to-end backup smoke: SQLite fixture snapshotted, archive built, manifest read, AES-GCM decrypt round-trip verified. Health correctly returned INCOMPLETE because no Node or Docker environment was present.

## Not executed / not certified

- No installation on a real VPS was performed.
- No live IDONT database, real remote Node SSH endpoint or Telegram bot was available.
- No TLS reverse proxy deployment was performed.
- No full restore drill or disaster-recovery certification was performed.
- Remote Node capture requires SSH configuration per remote server; the Panel database's Node API key is not an SSH credential.
- The current web UI supports one administrator, not multi-user RBAC.
- Telegram Bot API upload is rejected over 49 MiB; resumable/multipart transport is not included.
- Cross-host quiescing is not implemented, so this is not an atomic distributed snapshot.

## Release classification

Functional development release / staging validation required. Do not treat this build as certified production disaster recovery until it has been tested against the actual Panel DB backend, every remote Node and a separate restore tool.
