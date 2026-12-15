"""Restore orchestration."""
import contextlib
import glob
import json
import os
import re
import shutil
import tempfile
import zipfile

from .ui import C, ask, err, info, ok, warn
from .config import detect_dirs, load_config, need_root
from .shell import compose, compose_base, run
from .panel import detect_backend
from .database import stream_gzip_to_cmd, wait_db, wrap_db_cmd
from .backup import do_backup


def resolve_archive(path):
    """Accept .zip or numbered parts (.zip.001); join parts into a temp file."""
    m = re.match(r"^(.*\.zip)\.\d{3}$", path)
    if m:
        parts = sorted(glob.glob(m.group(1) + ".[0-9][0-9][0-9]"))
        tmp = tempfile.NamedTemporaryFile(prefix="itp-join-", suffix=".zip", delete=False)
        for p in parts:
            with open(p, "rb") as f:
                shutil.copyfileobj(f, tmp)
        tmp.close()
        info(f"Joined {len(parts)} parts")
        return tmp.name, True
    return path, False


def safe_target(root, name):
    t = os.path.normpath(os.path.join(root, name))
    if not (t == root or t.startswith(root + os.sep)):
        raise RuntimeError(f"Unsafe path in archive: {name}")
    return t


def extract_prefix(zf, prefix, dest):
    dest = os.path.abspath(dest)
    os.makedirs(dest, exist_ok=True)
    n = 0
    for zi in zf.infolist():
        if not zi.filename.startswith(prefix + "/") or zi.is_dir():
            continue
        t = safe_target(dest, zi.filename[len(prefix) + 1:])
        os.makedirs(os.path.dirname(t), exist_ok=True)
        with zf.open(zi) as s, open(t, "wb") as d:
            shutil.copyfileobj(s, d)
        mode = (zi.external_attr >> 16) & 0o777
        if mode:
            os.chmod(t, mode)
        n += 1
    return n


def restore_database(app_dir, data_dir, man, tmp_root, zf):
    meta = man["db"]
    extract_prefix(zf, "db", os.path.join(tmp_root, "db"))
    dump = os.path.join(tmp_root, "db", os.path.basename(meta["file"]))
    if meta["type"] == "sqlite":
        rel = meta.get("rel_in_data")
        target = os.path.join(data_dir, rel) if rel else meta.get("source")
        os.makedirs(os.path.dirname(target), exist_ok=True)
        for sfx in ("-wal", "-shm", "-journal"):
            with contextlib.suppress(FileNotFoundError):
                os.remove(target + sfx)
        shutil.copy2(dump, target)
        os.chmod(target, 0o600)
        ok(f"SQLite database restored -> {target}")
        return

    db, flavor, svc, _ = detect_backend(app_dir)   # re-read the (restored) .env
    if svc:
        rc, _, e = compose(app_dir, "up", "-d", svc)
        if rc != 0:
            raise RuntimeError(f"Could not start DB service: {e.strip()[-300:]}")
    info("Waiting for database ...")
    if not wait_db(app_dir, svc, db, flavor):
        raise RuntimeError("Database did not become ready")

    if db["scheme"] == "postgresql":
        hf = ["-h", db["host"] or "127.0.0.1", "-p", str(db["port"] or 5432)]
        pw = {"PGPASSWORD": db["password"] or ""}

        def psql(dbname, sql=None, stdin_gz=None):
            argv = ["psql", "-U", db["user"], "-d", dbname, "-v", "ON_ERROR_STOP=0"] + (["-c", sql] if sql else [])
            cmd, env, cwd = wrap_db_cmd(app_dir, svc, db, argv, pw, hf)
            if stdin_gz:
                return stream_gzip_to_cmd(stdin_gz, cmd, env, cwd)
            return run(cmd, env=env, cwd=cwd)

        name = db["name"]
        if meta.get("flavor") == "timescaledb":
            psql("postgres", f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
            rc, _, e = psql("postgres", f'CREATE DATABASE "{name}"')
            if rc != 0:
                raise RuntimeError(f"CREATE DATABASE failed: {e.strip()[-300:]}")
            psql(name, "CREATE EXTENSION IF NOT EXISTS timescaledb")
            psql(name, "SELECT timescaledb_pre_restore()")
            rc, _, e = psql(name, stdin_gz=dump)
            psql(name, "SELECT timescaledb_post_restore()")
        else:
            psql("postgres", f'CREATE DATABASE "{name}"')   # ignored if it already exists
            rc, _, e = psql(name, stdin_gz=dump)
        errs = e.count("ERROR")
        (warn if errs else ok)(f"PostgreSQL restored" + (f" ({errs} non-fatal errors)" if errs else ""))
        return

    last = ""
    for b in ("mysql", "mariadb"):
        cmd, env, cwd = wrap_db_cmd(app_dir, svc, db, [b, "-u", db["user"]],
                                    {"MYSQL_PWD": db["password"] or ""}, ["-h", db["host"] or "127.0.0.1", "-P", str(db["port"] or 3306)])
        rc, _, e = stream_gzip_to_cmd(dump, cmd, env, cwd)
        if rc == 0:
            ok("MySQL/MariaDB restored")
            return
        last = e.strip()[-300:]
    raise RuntimeError(f"MySQL restore failed: {last}")


def do_restore(archive, assume_yes=False, skip_safety=False):
    need_root()
    cfg = load_config()
    path, joined = resolve_archive(archive)
    tmp_root = tempfile.mkdtemp(prefix="itp-restore-")
    try:
        with zipfile.ZipFile(path) as zf:
            names = zf.namelist()
            if "manifest.json" not in names:
                if any(n.startswith(("db_dump/", "pasarguard_data/")) or n == "db_backup.sql" for n in names):
                    raise RuntimeError("This archive uses the ITP-Migrator layout - restore it with ITP-Migrator "
                                       "(or set layout=legacy to create archives that `itp-backup restore` accepts)")
                raise RuntimeError("Not an ITP-Backup archive (manifest.json missing)")
            man = json.loads(zf.read("manifest.json"))
            db = man["db"]
            print(f"\n  {C.W}Archive{C.X}   {os.path.basename(archive)}")
            print(f"  {C.W}Created{C.X}   {man['created']}  on {man.get('hostname')}")
            print(f"  {C.W}Database{C.X}  {db['flavor']}   {C.W}Files{C.X} {man.get('files')}")
            print(f"  {C.W}Target{C.X}    config -> {man['app_dir']}   data -> {man.get('data_dir') or '-'}\n")
            if not assume_yes and ask("Type RESTORE to overwrite the current panel with this backup") != "RESTORE":
                warn("Cancelled")
                return
            app_dir, data_dir = detect_dirs(cfg)
            app_dir = app_dir or man["app_dir"]
            data_dir = data_dir or man.get("data_dir") or ""

            if not skip_safety and os.path.isdir(app_dir):
                info("Creating a safety backup of the current state ...")
                try:
                    do_backup(send=False, label="pre-restore")
                except Exception as e:
                    raise RuntimeError(f"Safety backup failed ({e}). Use --no-safety to skip it.")

            if os.path.isdir(app_dir) and compose_base():
                info("Stopping panel ...")
                compose(app_dir, "stop")
            n = extract_prefix(zf, "config", app_dir)
            ok(f"Config restored: {n} files -> {app_dir}")
            if man.get("include_data") and data_dir:
                n = extract_prefix(zf, "data", data_dir)
                ok(f"Data restored: {n} files -> {data_dir}")
            restore_database(app_dir, data_dir, man, tmp_root, zf)
            if compose_base():
                info("Starting panel ...")
                rc, _, e = compose(app_dir, "up", "-d")
                (ok if rc == 0 else err)("Panel started" if rc == 0 else f"compose up failed: {e.strip()[-300:]}")
            ok("Restore finished")
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)
        if joined:
            with contextlib.suppress(OSError):
                os.remove(path)
