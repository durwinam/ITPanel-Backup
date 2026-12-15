# Changelog

## Installer upgrade (for package 1.2.4)
- Replaced the minimal installer with a guided, idempotent installer for Ubuntu/Debian and RHEL-like VPSs.
- Added staged package validation and rollback copy for upgrades; existing configuration is preserved.
- Added hidden Telegram token prompt, chat/topic/proxy settings, backup interval, retention and panel-path setup.
- Installs and enables the systemd scheduler automatically when Telegram credentials are configured.
- Added a one-command GitHub bootstrap installer (`quick-install.sh`) with commit-pinned source download and archive path checks.
- Added final CLI/service verification and protected configuration directory permissions.

## 1.2.4
- Fix: leftovers in the panel dir (e.g. a stale `db_dump/` from an earlier restore) were archived next to the fresh dump and could overwrite it on extraction. The migrator layout now archives only `app_include` (default: `.env` + compose files) from the panel dir.

## 1.2.3
- The DB compose service is checked before dumping: waits up to 90 s if it is restarting, then fails with the service state and its last log lines instead of a raw docker error.

## 1.2.2
- Fix: `itp-backup test` crashed with a NameError when a proxy was configured (missing `info` import).

## 1.2.1
- Fix: old archives are pruned before the Telegram upload, so repeated send failures can no longer fill the disk.
- IDONT-only auto-detection (original PasarGuard paths must be set explicitly with `config set app_dir/data_dir`).
- Certificates/keys referenced in `.env` are always archived: inside the data dir -> `pasarguard_data/...`, outside (e.g. Let's Encrypt) -> `external_files/<abs path>` + `external_files.json`; a missing file logs a warning.
- Local node (`/opt/pg-node`, `/var/lib/pg-node`) is archived as `pg_node_opt/` + `pg_node_data/` (`include_node`, `node_app_dir`, `node_data_dir`).

## 1.1.0
- New default `layout=migrator`: archives use the ITP-Migrator layout (`db_dump/{globals.sql,manifest.tsv,db-001.sql}`, `.env`, `docker-compose.yml`, `pasarguard_data/`; sqlite -> `pasarguard_data/db.sqlite3`; mysql -> `db_backup.sql`).
- `itp-backup config set layout legacy` keeps the old format; `restore` of a migrator archive points to ITP-Migrator.


## 1.0.2
- Fix oversized backups: the panel's `source/` tree and every `source.backup.*` copy are no longer archived (configurable `exclude` globs).
- New `itp-backup scan` (and menu item 9): per-folder sizes, what is excluded, largest DB tables.
- New `db_skip_data` option (PostgreSQL): dump structure but skip rows of huge usage-history tables.
- A warning with the largest items is printed when a backup contains big folders.

## 1.0.1
- Fix `HTTP 400` on Telegram calls: non-file requests (getMe, sendMessage, getChat) now use JSON instead of an empty multipart body.
- Clear error messages (method, HTTP code, Telegram description; hint when the reply is not from Telegram).
- `itp-backup test` now runs diagnostics: DNS, token, chat access, delivery.
- New `api_base` option for a custom/reverse-proxied Telegram API URL; token is cleaned (quotes, `bot` prefix).
- Tests against a fake Bot API server (JSON, multipart upload, topics, split parts).

## 1.0.0
- Modular package layout (`src/itp_backup`), `python -m itp_backup` and `itp-backup` entry points.
- Backup of database (sqlite, postgresql, timescaledb, mysql, mariadb), panel config dir and data dir.
- Telegram delivery (group, topic, proxy, auto-split above 49 MB), failure alerts.
- Built-in scheduler + systemd service, local retention, safe restore with pre-restore snapshot.
- Unit and round-trip tests, CI workflow.
