"""Paths, defaults and tunables."""
import os


VERSION = "1.2.4"


NAME = "ITP-Backup"


CONF_DIR = os.environ.get("ITP_CONF_DIR", "/etc/itp-backup")


CONF_FILE = os.path.join(CONF_DIR, "config.json")


BACKUP_DIR = os.environ.get("ITP_BACKUP_DIR", "/var/backups/itp-backup")


STATE_DIR = os.environ.get("ITP_STATE_DIR", "/var/lib/itp-backup")


STATE_FILE = os.path.join(STATE_DIR, "state.json")


LOCK_FILE = os.path.join(STATE_DIR, "backup.lock")


INSTALL_DIR = "/opt/itp-backup"




BIN_LINK = "/usr/local/bin/itp-backup"


UNIT_NAME = "itp-backup"


UNIT_PATH = "/etc/systemd/system/itp-backup.service"


APP_DIR_CANDIDATES = ["/opt/idontpanel", "/opt/pasarguardpro"]


DATA_DIR_CANDIDATES = ["/var/lib/idontpanel", "/var/lib/pasarguardpro"]


# optional local node on the same server (official PasarGuard node layout)
NODE_APP_CANDIDATES = ["/opt/pg-node"]
NODE_DATA_CANDIDATES = ["/var/lib/pg-node"]


CONTAINER_DATA_DIR = "/var/lib/pasarguard"   # where data_dir is mounted inside the container


DEFAULT_API_BASE = "https://api.telegram.org"
TG_CHUNK = 49 * 1024 * 1024


ARCHIVE_PREFIX = "ITP-Backup_"


DB_DIR_NAMES = {"mysql", "mariadb", "postgres", "postgresql", "timescaledb"}


SKIP_DIR_NAMES = {".git", "__pycache__", "node_modules", ".cache"}




SKIP_SUFFIXES = (".log", ".pyc", ".sock", ".pid", ".tmp", ".partial")


DEFAULTS = {
    "bot_token": "",
    "chat_id": "",
    "thread_id": "",
    "proxy": "",
    "api_base": "",
    "title": "IDONT-PANEL",
    "interval_minutes": 60,
    "keep_local": 5,
    "app_dir": "",
    "data_dir": "",
    "include_data": True,
    # glob patterns (top-level name, relative path or *.ext) left out of the archive
    "exclude": ["source", "source.backup.*", "backups"],
    # PostgreSQL only: tables whose rows are not dumped (structure is kept)
    "db_skip_data": [],
    "send_telegram": True,
    # "migrator": ITP-Migrator compatible layout (db_dump/, .env, docker-compose.yml, pasarguard_data/)
    # "legacy": old ITP-Backup layout (config/, data/, db/, manifest.json)
    "layout": "migrator",
    # also back up a local node (/opt/pg-node + /var/lib/pg-node) as pg_node_opt/ + pg_node_data/
    # migrator layout: top-level files/dirs of the panel dir to archive (the rest is source code / leftovers)
    "app_include": [".env", "docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml",
                    "docker-compose.override.yml", "docker-compose.override.yaml"],
    "include_node": True,
    "node_app_dir": "",
    "node_data_dir": "",
}
