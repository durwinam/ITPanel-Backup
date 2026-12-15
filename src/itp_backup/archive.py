"""Backup archive creation, retention and extraction."""
import contextlib
import datetime as dt
import fnmatch
import glob
import hashlib
import json
import os
import re
import shutil
import socket
import tempfile
import time
import zipfile

from .constants import (ARCHIVE_PREFIX, BACKUP_DIR, CONTAINER_DATA_DIR, DB_DIR_NAMES, NAME, NODE_APP_CANDIDATES,
                        NODE_DATA_CANDIDATES, SKIP_DIR_NAMES, SKIP_SUFFIXES, VERSION)
from .ui import human, info, ok, warn
from .config import detect_dirs
from .database import dump_database, dump_migrator
from .panel import read_env


def is_excluded(rel, patterns):
    """True if a relative path matches one of the exclude globs (full path, top-level name, or *.ext basename)."""
    top = rel.split("/", 1)[0]
    base = rel.rsplit("/", 1)[-1]
    return any(fnmatch.fnmatch(rel, p) or fnmatch.fnmatch(top, p) or (p.startswith("*") and fnmatch.fnmatch(base, p))
               for p in patterns)


def add_tree(zf, root, prefix, skip_files, stats, exclude=()):
    root = os.path.abspath(root)
    for dp, dns, fns in os.walk(root):
        reld = os.path.relpath(dp, root)
        top = reld == "."
        dns[:] = [d for d in dns if d not in SKIP_DIR_NAMES
                  and not (top and d.lower() in DB_DIR_NAMES)
                  and not is_excluded(d if top else f"{reld}/{d}", exclude)]
        for fn in fns:
            full = os.path.join(dp, fn)
            rel = fn if top else f"{reld}/{fn}"
            if fn.endswith(SKIP_SUFFIXES) or os.path.abspath(full) in skip_files or is_excluded(rel, exclude):
                continue
            if not os.path.isfile(full):           # sockets, fifos, broken symlinks
                continue
            try:
                zf.write(full, f"{prefix}/{rel}" if prefix else rel)
                stats["files"] += 1
                key = f"{prefix}/{rel.split('/')[0]}" if prefix else rel.split("/")[0]
                stats["sizes"][key] = stats["sizes"].get(key, 0) + os.path.getsize(full)
            except (PermissionError, OSError) as e:
                stats["skipped"] += 1
                warn(f"skipped {full}: {e}")


CERT_EXT = (".pem", ".crt", ".key", ".cer", ".cert", ".p12", ".pfx")


def collect_env_files(app_dir, data_dir, written):
    """Certificate/key files referenced by .env values (inside or outside the data dir).

    Returns ([(host_path, name_in_zip)], [(ENV_KEY, missing_path)]). Files outside the data dir go to
    external_files/<original absolute path>; they are always included, even when `exclude` would skip them.
    """
    out, missing = [], []
    for k, v in read_env(os.path.join(app_dir, ".env")).items():
        if not (v.startswith("/") and v.lower().endswith(CERT_EXT)):
            continue
        cands = []
        if data_dir and v.startswith(CONTAINER_DATA_DIR + "/"):
            cands.append(os.path.join(data_dir, v[len(CONTAINER_DATA_DIR) + 1:]))
        cands.append(v)
        host = next((c for c in cands if os.path.isfile(c)), None)
        if not host:
            missing.append((k, v))
            continue
        inside = data_dir and os.path.abspath(host).startswith(os.path.abspath(data_dir) + os.sep)
        arc = "pasarguard_data/" + os.path.relpath(host, data_dir) if inside else "external_files/" + host.lstrip("/")
        if arc not in written and arc not in [a for _, a in out]:
            out.append((host, arc))
    return out, missing


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def list_backups():
    files = glob.glob(os.path.join(BACKUP_DIR, ARCHIVE_PREFIX + "*.zip"))
    return sorted(files, key=os.path.getmtime, reverse=True)


def create_archive(cfg, label=""):
    app_dir, data_dir = detect_dirs(cfg)
    if not app_dir or not os.path.isdir(app_dir):
        raise RuntimeError("Panel directory not found (set it with: itp-backup config set app_dir /opt/idontpanel)")
    os.makedirs(BACKUP_DIR, mode=0o700, exist_ok=True)
    stage = tempfile.mkdtemp(prefix=".stage-", dir=BACKUP_DIR)
    try:
        t0 = time.time()
        info("Dumping database ...")
        migr = cfg.get("layout", "migrator") == "migrator"
        if migr:
            dbmeta = dump_migrator(app_dir, data_dir, stage, cfg.get("db_skip_data") or [])
            dbmeta["file"] = dbmeta["entries"][-1][1]
            dbsrc = dbmeta["entries"][-1][0]
            dbsize = sum(os.path.getsize(p) for p, _ in dbmeta["entries"])
        else:
            dbmeta = dump_database(app_dir, data_dir, stage, cfg.get("db_skip_data") or [])
            dbsrc = os.path.join(stage, dbmeta["file"])
            dbsize = os.path.getsize(dbsrc)
        ok(f"Database: {dbmeta['flavor']}"
           + (f" ({dbmeta['name']})" if dbmeta.get("name") else "")
           + f"  {human(dbsize)}")

        slug = re.sub(r"[^A-Za-z0-9_-]+", "-", cfg.get("title") or "panel").strip("-") or "panel"
        host = re.sub(r"[^A-Za-z0-9_-]+", "-", socket.gethostname()) or "host"
        stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        base = f"{ARCHIVE_PREFIX}{slug}_{host}_{stamp}{('_' + label) if label else ''}.zip"
        final = os.path.join(BACKUP_DIR, base)
        part = final + ".partial"

        stats = {"files": 0, "skipped": 0, "sizes": {}}
        exclude = cfg.get("exclude") or []
        skip = set()
        if dbmeta["type"] == "sqlite" and dbmeta.get("source"):
            for sfx in ("", "-wal", "-shm", "-journal"):
                skip.add(os.path.abspath(dbmeta["source"] + sfx))
        info("Packing panel files ...")
        with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            if migr:
                for p, arc in dbmeta["entries"]:
                    zf.write(p, arc)
                for name in cfg.get("app_include") or []:
                    full = os.path.join(app_dir, name)
                    if os.path.isfile(full):
                        zf.write(full, name)
                        stats["files"] += 1
                    elif os.path.isdir(full):
                        add_tree(zf, full, name, skip, stats, exclude)
                if cfg.get("include_data", True) and data_dir and os.path.isdir(data_dir):
                    add_tree(zf, data_dir, "pasarguard_data", skip, stats, exclude)
                if cfg.get("include_node", True):
                    for key, cands, pre in (("node_app_dir", NODE_APP_CANDIDATES, "pg_node_opt"),
                                            ("node_data_dir", NODE_DATA_CANDIDATES, "pg_node_data")):
                        nd = cfg.get(key) or next((c for c in cands if os.path.isdir(c)), "")
                        if nd and os.path.isdir(nd):
                            add_tree(zf, nd, pre, skip, stats, exclude)
                            info(f"Local node included: {nd}")
                extra, missing = collect_env_files(app_dir, data_dir, set(zf.namelist()))
                for host, arc in extra:
                    zf.write(host, arc)
                    stats["files"] += 1
                ext = {a: "/" + a.split("/", 1)[1] for _, a in extra if a.startswith("external_files/")}
                if ext:
                    zf.writestr("external_files.json", json.dumps(ext, indent=2))
                for k, v in missing:
                    warn(f".env {k} points to {v} but that file was not found - not in the backup")
            else:
                zf.write(dbsrc, dbmeta["file"])
                add_tree(zf, app_dir, "config", skip, stats, exclude)
                if cfg.get("include_data", True) and data_dir and os.path.isdir(data_dir):
                    add_tree(zf, data_dir, "data", skip, stats, exclude)
            manifest = {
                "tool": NAME, "version": VERSION, "created": dt.datetime.now(dt.timezone.utc).isoformat(),
                "hostname": socket.gethostname(), "title": cfg.get("title"),
                "app_dir": app_dir, "data_dir": data_dir, "include_data": bool(cfg.get("include_data", True)),
                "db": {k: v for k, v in dbmeta.items() if k != "entries"}, "db_sha256": sha256_file(dbsrc),
                "files": stats["files"],
            }
            if not migr:
                zf.writestr("manifest.json", json.dumps(manifest, indent=2))
        os.chmod(part, 0o600)
        os.replace(part, final)
        ok(f"Archive: {os.path.basename(final)}  {human(os.path.getsize(final))}"
           f"  ({stats['files']} files, {time.time() - t0:.1f}s)")
        big = sorted(stats["sizes"].items(), key=lambda kv: kv[1], reverse=True)[:3]
        if big and big[0][1] > 20 * 1024 * 1024:
            warn("Largest items: " + ", ".join(f"{k} ({human(v)})" for k, v in big)
                 + "  - run `itp-backup scan` to review, `itp-backup config set exclude ...` to trim")
        return final, manifest
    finally:
        shutil.rmtree(stage, ignore_errors=True)
        for p in glob.glob(os.path.join(BACKUP_DIR, "*.partial")):
            with contextlib.suppress(OSError):
                os.remove(p)


def apply_retention(keep):
    for old in list_backups()[max(1, int(keep)):]:
        with contextlib.suppress(OSError):
            os.remove(old)
            info(f"Removed old backup {os.path.basename(old)}")
