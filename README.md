# ITP-Backup

Backup, restore and scheduling toolkit for **IDONT-PANEL** (PasarGuard-based). Backups are delivered to a Telegram group through a bot. The application is written in Python and uses the standard library by default.

## Quick Install (one command)

After this `itp-backup/` directory has been published in the `main` branch of the official repository, install it on a fresh Ubuntu/Debian VPS with:

```bash
curl -fsSL https://raw.githubusercontent.com/durwinam/ITPanel-Backup/main/itp-backup/quick-install.sh | sudo bash
```

The bootstrap downloads a fixed GitHub commit snapshot, checks the archive paths, finds the ITP-Backup package and launches the guided installer. The command above is tied to this repository; it becomes live once `itp-backup/quick-install.sh` is committed to `main`.

## What the installer does

`install.sh` is an idempotent guided installer for Debian/Ubuntu and RHEL-like systems. It:

- Checks root privileges, Python 3.8+ and systemd availability.
- Installs Python 3 and basic OS certificates only when Python is missing. No `pip` packages are required for the core application.
- Validates the Python package before activation and stages the upgrade before swapping the installed package. A previous package copy is retained at `/opt/itp-backup/itp_backup.previous`.
- Installs the CLI at `/usr/local/bin/itp-backup`.
- Creates protected config/state/backup directories and stores Telegram credentials in `/etc/itp-backup/config.json` with mode `0600`.
- Detects common IDONT-PANEL installation/data paths and offers a guided configuration for Telegram token, chat ID, topic, proxy, backup interval, retention and panel paths. Token input is hidden. Existing settings are preserved on upgrades.
- Installs the systemd scheduler. It starts automatically only when Telegram is configured; otherwise it leaves the service installed but stopped and prints the exact activation command.
- Runs a final CLI/version and service check.

The installer does not install or modify the panel's database engine or Docker stack. It uses the panel's existing services for database dumps.

## Manual install from a source archive

```bash
unzip itp-backup-1.2.4.zip
cd itp-backup
sudo ./install.sh
```

For a non-interactive install, run the installer as root; it creates the default config and leaves the scheduler stopped until Telegram is configured:

```bash
sudo ./install.sh
sudo itp-backup setup
sudo systemctl enable --now itp-backup
```

## What is backed up

| Part | Source |
|---|---|
| Database (users, hosts, groups, inbounds, nodes, traffic, routes…) | sqlite / postgresql / timescaledb / mysql / mariadb, auto-detected from `.env` + compose |
| Panel config | `/opt/idontpanel` (or legacy `/opt/pasarguardpro`): `.env`, `docker-compose.yml` … |
| Panel data | `/var/lib/idontpanel` (or legacy `/var/lib/pasarguardpro`): certs, templates … |

Archives are `ITP-Backup_<title>_<host>_<timestamp>.zip`, mode `0600`. Files above 49 MB are split into `.zip.001`, `.zip.002` … for Telegram; `restore` accepts the first part.

### Why not the whole `/opt/idontpanel`?

The panel installer keeps its full source in `/opt/idontpanel/source` and a copy `source.backup.<timestamp>` on every update. Those are excluded by default (`exclude = source, source.backup.*, backups`), as are the database engine's own data folders (`mysql/`, `postgresql/`). The database itself is backed up as a compressed dump. Run `itp-backup scan`, then trim further, e.g. `itp-backup config set exclude "source,source.backup.*,backups,*.dat"`. For a huge PostgreSQL usage history: `itp-backup config set db_skip_data node_user_usages,node_usages,node_stats` (table structure is kept, rows are skipped).

Also archived: certificates referenced by `.env` wherever they live, and a local node (`/opt/pg-node`, `/var/lib/pg-node`).

## Commands

| Command | Description |
|---|---|
| `itp-backup` | interactive menu |
| `itp-backup backup [--no-send]` | run a backup now |
| `itp-backup restore FILE [-y] [--no-safety]` | restore (takes a safety snapshot first) |
| `itp-backup list` / `status` | local backups / state |
| `itp-backup scan` | size report: what is big, what is excluded, largest DB tables |
| `itp-backup test` | step-by-step Telegram diagnostics (DNS, token, chat, delivery) |
| `itp-backup setup` | configure Telegram, schedule and paths |
| `itp-backup config show` / `config set KEY VALUE` | read or change settings (applied without restart) |
| `systemctl status itp-backup` | scheduler status |
| `journalctl -u itp-backup -f` | live scheduler logs |

Settings (`/etc/itp-backup/config.json`, mode 0600): `bot_token`, `chat_id`, `thread_id`, `proxy`, `api_base`, `title`, `interval_minutes`, `keep_local`, `app_dir`, `data_dir`, `include_data`, `exclude`, `db_skip_data`, `send_telegram`.

## Layout

```
src/itp_backup/
  constants.py   paths, defaults          ui.py         terminal helpers
  config.py      config + state files     shell.py      subprocess / docker compose
  panel.py       .env, compose, DB detect database.py   dump per backend
  archive.py     zip creation, retention  telegram.py   Bot API client
  backup.py      backup orchestration     restore.py    restore orchestration
  scan.py        size report              scheduler.py  daemon loop
  service.py     systemd + self-install   cli.py        commands and interactive menu
tests/           unittest suite (no external deps)
```

## Telegram blocked or filtered?

Set a `proxy` (`http://`, `socks5://`) or a custom `api_base` (a reverse proxy of `https://api.telegram.org`) in `itp-backup setup`, then verify with `itp-backup test`.

## Development

```bash
make test        # python -m unittest
make lint        # ruff
```

Environment overrides for testing: `ITP_CONF_DIR`, `ITP_BACKUP_DIR`, `ITP_STATE_DIR`, `ITP_ALLOW_NONROOT=1`.

## Security notes

Archives contain `.env` secrets: use a private Telegram group. Config is stored with permissions `0600`. Restore refuses path-traversal entries in archives. SOCKS proxy support may require an additional Python SOCKS module on the host.

---

## فارسی (خلاصه)

ابزار بکاپ و ریستور برای IDONT-PANEL با ارسال خودکار به گروه تلگرام و زمان‌بندی systemd. نصب سریع پس از انتشار پوشه `itp-backup/` در مخزن رسمی:

```bash
curl -fsSL https://raw.githubusercontent.com/durwinam/ITPanel-Backup/main/itp-backup/quick-install.sh | sudo bash
```

اینستالر پایتون، مسیرهای پنل، تنظیمات ربات و زمان‌بندی بکاپ را آماده می‌کند. توکن ربات هنگام ورود نمایش داده نمی‌شود و فایل تنظیمات با دسترسی محدود ذخیره می‌شود.
