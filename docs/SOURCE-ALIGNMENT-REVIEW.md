# IDONT source alignment and risk review

Reviewed source snapshots supplied in this conversation on 2026-12-13:

- `IDONT-PANEL-0.6.1-SECURITY-HARDENED-2026-12-13.zip`
- `IDONT-NODE-0.2.1-SECURITY-HARDENED-2026-12-13.zip`

## Findings applied to the backup collector

1. **Panel paths:** the Panel installer declares `/opt/idontpanel` and `/var/lib/idontpanel`, with a legacy `/opt/pasarguardpro` and `/var/lib/pasarguardpro` fallback when the IDONT path does not exist. The collector follows that fallback rather than assuming a single hard-coded installation.
2. **Panel SQLite path:** the Panel installer uses a Docker bind mount from host persistent data into container `/var/lib/pasarguard`; it can set an absolute SQLite URL such as `/var/lib/pasarguard/db.sqlite3`. The collector maps this container path back to the host Panel data directory and refuses to mark a database backup successful if the mapping is not found.
3. **Database engine:** the Panel installer supports SQLite, PostgreSQL and MySQL/MariaDB URL schemes. The collector attempts SQLite online backup, PostgreSQL `pg_dump -Fc` plus `pg_restore -l`, or MySQL/MariaDB `mysqldump`; missing client binaries, unsupported paths and dump errors are FAIL, not healthy.
4. **Node instances:** IDONT-NODE derives paths from `NODE_INSTANCE_NAME` and installs each instance under `/opt/$NODE_NAME`, `/etc/$NODE_NAME`, `/var/lib/$NODE_NAME`, with a matching `${NODE_NAME}.service`. Discovery follows this model and does not rely only on `itp-node*` glob patterns.
5. **Node runtime state:** Node app, config and data directories are captured. Additional system-wide assets such as WireGuard config, MTG/Xray binaries and Xray data are included when present. Runtime kernel state and live network sessions are not snapshots and are not represented as restorable data.
6. **Remote Nodes:** Panel database Node records contain connection address/ports and an API key, not SSH private credentials. A database record alone is insufficient to copy the remote host filesystem. Therefore remote filesystem collection requires explicit SSH identity and pinned `known_hosts` entries; it will never silently disable host-key verification.

## Safety decisions

- No restore or destructive host mutation is implemented.
- Backups are encrypted before persistence and Telegram upload.
- Archive members are path-checked and every manifest payload hash is verified after tar read-back.
- Database snapshot errors and missing DB configuration prevent a HEALTHY result.
- Remote Node names are validated before they are inserted into the remote tar command.
- SSH requires BatchMode and StrictHostKeyChecking with a supplied pinned known_hosts file.
- Web sessions use a random install-time secret, Secure/SameSite cookies, login throttling and security response headers.

## Not yet certified

No live IDONT server, actual production DB, actual remote Node SSH endpoint, Telegram bot, TLS reverse proxy, or full restore drill was available in this build environment. The build tests use isolated fixtures and do not prove disaster recovery. The SSH collection path should be verified on a staging Node before production use.
