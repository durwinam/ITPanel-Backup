"""Test environment: isolates every ITP-Backup path into a temp dir *before* the package is imported."""
import json
import os
import sqlite3
import sys
import tempfile

ROOT = tempfile.mkdtemp(prefix="itp-test-")
os.environ.update(
    ITP_ALLOW_NONROOT="1",
    ITP_CONF_DIR=os.path.join(ROOT, "conf"),
    ITP_BACKUP_DIR=os.path.join(ROOT, "backups"),
    ITP_STATE_DIR=os.path.join(ROOT, "state"),
    NO_COLOR="1",
)
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))


def make_panel(name="panel"):
    """Create a fake sqlite-based panel (config dir + data dir) and write the ITP config for it."""
    base = os.path.join(ROOT, name)
    app, data = os.path.join(base, "app"), os.path.join(base, "data")
    os.makedirs(os.path.join(data, "certs"))
    os.makedirs(app)
    with open(os.path.join(app, ".env"), "w") as f:
        f.write('SQLALCHEMY_DATABASE_URL = "sqlite+aiosqlite:////var/lib/pasarguard/db.sqlite3"\n')
    with open(os.path.join(app, "docker-compose.yml"), "w") as f:
        f.write("services: {}\n")
    with open(os.path.join(data, "certs", "a.pem"), "w") as f:
        f.write("cert")
    con = sqlite3.connect(os.path.join(data, "db.sqlite3"))
    con.execute("create table users(id integer, name text)")
    con.execute("insert into users values (1, 'ali')")
    con.commit()
    con.close()
    os.makedirs(os.environ["ITP_CONF_DIR"], exist_ok=True)
    with open(os.path.join(os.environ["ITP_CONF_DIR"], "config.json"), "w") as f:
        json.dump({"app_dir": app, "data_dir": data, "send_telegram": False, "title": "Test", "layout": "legacy"}, f)
    return app, data
