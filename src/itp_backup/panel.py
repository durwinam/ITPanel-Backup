"""Panel introspection: .env, compose services and database backend detection."""
import contextlib
import glob
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request

from .constants import CONTAINER_DATA_DIR
from .shell import compose


def compose_services(app_dir):
    """Return {service: image} from the panel compose file."""
    out = {}
    rc, so, _ = compose(app_dir, "config", "--format", "json", timeout=60)
    if rc == 0:
        with contextlib.suppress(json.JSONDecodeError):
            for name, s in (json.loads(so).get("services") or {}).items():
                out[name] = s.get("image", "") or ""
            return out
    for fn in ("docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml"):
        p = os.path.join(app_dir, fn)
        if os.path.isfile(p):
            cur, in_services = None, False
            for line in open(p, errors="replace"):
                if re.match(r"^services:\s*$", line):
                    in_services = True
                    continue
                if in_services and re.match(r"^\S", line):
                    in_services = False
                m = re.match(r"^  ([A-Za-z0-9_.-]+):\s*$", line)
                if in_services and m:
                    cur = m.group(1)
                    out[cur] = ""
                    continue
                m = re.match(r"^\s+image:\s*['\"]?([^'\"\s#]+)", line)
                if in_services and cur and m:
                    out[cur] = m.group(1)
            break
    return out


def read_env(path):
    out = {}
    try:
        for raw in open(path, errors="replace"):
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k, v = k.strip(), v.strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
                v = v[1:-1]
            out[k] = v
    except FileNotFoundError:
        pass
    return out


def parse_db_url(url):
    """SQLAlchemy URL -> dict(scheme,user,password,host,port,name,path)."""
    r = dict(scheme="sqlite", user=None, password=None, host=None, port=None, name=None, path=None)
    if not url or "://" not in url:
        return r
    scheme_full, rest = url.split("://", 1)
    r["scheme"] = scheme_full.split("+", 1)[0].lower()
    if r["scheme"] == "sqlite":
        r["path"] = rest[1:] if rest.startswith("/") else rest   # '//abs' -> '/abs', '/rel' -> 'rel'
        return r
    rest = rest.split("?", 1)[0]
    creds, _, hostpart = rest.rpartition("@")
    if creds:
        u, _, p = creds.partition(":")
        r["user"], r["password"] = urllib.parse.unquote(u), urllib.parse.unquote(p)
    hp, _, name = hostpart.partition("/")
    r["name"] = urllib.parse.unquote(name)
    host, _, port = hp.partition(":")
    r["host"] = host or None
    r["port"] = int(port) if port.isdigit() else None
    return r


def detect_backend(app_dir):
    """Inspect .env + compose file and describe how to dump the database."""
    env = read_env(os.path.join(app_dir, ".env"))
    url = env.get("SQLALCHEMY_DATABASE_URL", "sqlite+aiosqlite:///db.sqlite3")
    db = parse_db_url(url)
    services = compose_services(app_dir) if app_dir else {}
    flavor, svc = db["scheme"], None
    if db["scheme"] in ("postgresql", "postgres"):
        db["scheme"] = "postgresql"
        for n, img in services.items():
            if "timescale" in (img + n).lower():
                svc, flavor = n, "timescaledb"
                break
            if "postgres" in (img + n).lower() and svc is None:
                svc, flavor = n, "postgresql"
        if svc is None:
            flavor = "postgresql"
    elif db["scheme"] in ("mysql", "mariadb"):
        for n, img in services.items():
            low = (img + n).lower()
            if "mariadb" in low:
                svc, flavor = n, "mariadb"
                break
            if "mysql" in low and svc is None:
                svc, flavor = n, "mysql"
        if svc is None:
            flavor = db["scheme"]
        if not db["password"]:
            db["password"] = env.get("MYSQL_ROOT_PASSWORD") or env.get("DB_PASSWORD")
        db["user"] = db["user"] or "root"
    return db, flavor, svc, env


def resolve_sqlite(db, app_dir, data_dir):
    p = db["path"] or "db.sqlite3"
    cands = []
    if os.path.isabs(p):
        if p.startswith(CONTAINER_DATA_DIR + "/") and data_dir:
            cands.append(os.path.join(data_dir, p[len(CONTAINER_DATA_DIR) + 1:]))
        cands.append(p)
        if data_dir:
            cands.append(os.path.join(data_dir, os.path.basename(p)))
    else:
        if data_dir:
            cands.append(os.path.join(data_dir, p))
        if app_dir:
            cands.append(os.path.join(app_dir, p))
    for c in cands:
        if os.path.isfile(c):
            return c
    if data_dir:
        g = sorted(glob.glob(os.path.join(data_dir, "*.sqlite3")))
        if g:
            return g[0]
    return None
