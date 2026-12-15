"""Database dump / restore for sqlite, postgresql, timescaledb, mysql and mariadb."""
import gzip
import os
import sqlite3
import subprocess
import time

from .shell import compose, compose_base, run
from .ui import info, warn
from .panel import detect_backend, resolve_sqlite


def wrap_db_cmd(app_dir, svc, db, argv, env_pairs, host_flag):
    """Build command that runs `argv` inside the db container, or on the host for external DBs."""
    if svc:
        cmd = compose_base() + ["exec", "-T"]
        for k, v in env_pairs.items():
            cmd += ["-e", f"{k}={v}"]
        return cmd + [svc] + argv, None, app_dir
    argv = [argv[0]] + host_flag + argv[1:]
    return argv, dict(os.environ, **env_pairs), None


def stream_to_gzip(cmd, env, cwd, out_path):
    with gzip.open(out_path, "wb", compresslevel=6) as gz:
        p = subprocess.Popen(cmd, env=env, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        while True:
            chunk = p.stdout.read(1 << 20)
            if not chunk:
                break
            gz.write(chunk)
        errtxt = p.stderr.read().decode(errors="replace")
        rc = p.wait()
    return rc, errtxt


def gzip_tail(path, n=4096):
    tail = b""
    with gzip.open(path, "rb") as f:
        while True:
            b = f.read(1 << 20)
            if not b:
                break
            tail = (tail + b)[-n:]
    return tail.decode(errors="replace")


def stream_gzip_to_cmd(gz_path, cmd, env, cwd):
    p = subprocess.Popen(cmd, env=env, cwd=cwd, stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        with gzip.open(gz_path, "rb") as gz:
            while True:
                chunk = gz.read(1 << 20)
                if not chunk:
                    break
                p.stdin.write(chunk)
        p.stdin.close()
    except BrokenPipeError:
        pass
    out, e = p.communicate()
    return p.returncode, out.decode(errors="replace"), e.decode(errors="replace")


def ensure_service_running(app_dir, svc, wait=90):
    """Wait for the DB compose service to be running; fail with its logs instead of a cryptic docker error."""
    if not svc:
        return
    info(f"Database service: {svc}")
    deadline, state = time.time() + wait, "unknown"
    while True:
        rc, so, _ = compose(app_dir, "ps", "-a", "--format", "{{.State}}", svc, timeout=30)
        lines = so.strip().splitlines()
        state = lines[0].strip().lower() if rc == 0 and lines else "unknown"
        if state in ("running", "unknown"):      # unknown: old docker-compose, let the dump try
            return
        if time.time() > deadline:
            break
        info(f"Service '{svc}' is {state} - waiting ...")
        time.sleep(5)
    logs = compose(app_dir, "logs", "--no-color", "--tail", "15", svc, timeout=30)[1].strip()
    raise RuntimeError(f"Database service '{svc}' is {state}, not running - fix it first "
                       f"(cd {app_dir} && docker compose logs {svc}). Last log lines:\n{logs[-500:]}")


def dump_database(app_dir, data_dir, stage, skip_tables=()):
    """Create DB dump inside `stage/db`. Returns manifest 'db' section."""
    db, flavor, svc, _ = detect_backend(app_dir)
    if db["scheme"] != "sqlite":
        ensure_service_running(app_dir, svc)
    os.makedirs(os.path.join(stage, "db"), exist_ok=True)
    meta = {"type": db["scheme"], "flavor": flavor, "name": db["name"], "service": svc}

    if db["scheme"] == "sqlite":
        src = resolve_sqlite(db, app_dir, data_dir)
        if not src:
            raise RuntimeError("SQLite database file not found")
        dst_path = os.path.join(stage, "db", "db.sqlite3")
        s = sqlite3.connect(src, timeout=60)
        d = sqlite3.connect(dst_path)
        try:
            s.backup(d)
            if d.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise RuntimeError("SQLite quick_check failed on the snapshot")
        finally:
            d.close()
            s.close()
        meta.update(file="db/db.sqlite3", source=src)
        meta["rel_in_data"] = (os.path.relpath(src, data_dir)
                               if data_dir and os.path.abspath(src).startswith(os.path.abspath(data_dir) + os.sep) else None)
        return meta

    if db["scheme"] == "postgresql":
        argv = ["pg_dump", "-U", db["user"], "-d", db["name"], "--no-owner", "--no-privileges"]
        if flavor != "timescaledb":
            argv += ["--clean", "--if-exists"]
        if skip_tables:
            if flavor == "timescaledb":
                warn("db_skip_data is not supported for TimescaleDB hypertables - ignored")
            else:
                argv += [f"--exclude-table-data={t}" for t in skip_tables]
        host_flag = ["-h", db["host"] or "127.0.0.1", "-p", str(db["port"] or 5432)]
        cmd, env, cwd = wrap_db_cmd(app_dir, svc, db, argv, {"PGPASSWORD": db["password"] or ""}, host_flag)
        out = os.path.join(stage, "db", "dump.sql.gz")
        rc, e = stream_to_gzip(cmd, env, cwd, out)
        if rc != 0:
            raise RuntimeError(f"pg_dump failed: {e.strip()[-400:]}")
        if "PostgreSQL database dump complete" not in gzip_tail(out):
            raise RuntimeError("pg_dump output looks incomplete")
        meta["file"] = "db/dump.sql.gz"
        return meta

    if db["scheme"] in ("mysql", "mariadb"):
        host_flag = ["-h", db["host"] or "127.0.0.1", "-P", str(db["port"] or 3306)]
        out = os.path.join(stage, "db", "dump.sql.gz")
        last = ""
        for binary in ("mysqldump", "mariadb-dump"):
            argv = [binary, "-u", db["user"], "--single-transaction", "--routines",
                    "--triggers", "--events", "--databases", db["name"]]
            cmd, env, cwd = wrap_db_cmd(app_dir, svc, db, argv, {"MYSQL_PWD": db["password"] or ""}, host_flag)
            rc, e = stream_to_gzip(cmd, env, cwd, out)
            if rc == 0:
                if "Dump completed" not in gzip_tail(out):
                    raise RuntimeError("mysqldump output looks incomplete")
                meta["file"] = "db/dump.sql.gz"
                return meta
            last = e.strip()[-400:]
            if rc not in (126, 127) and "not found" not in last and "no such file" not in last.lower():
                break
        raise RuntimeError(f"mysqldump failed: {last}")

    raise RuntimeError(f"Unsupported database type: {db['scheme']}")


def wait_db(app_dir, svc, db, flavor, tries=45):
    for _ in range(tries):
        if db["scheme"] == "postgresql":
            cmd, env, cwd = wrap_db_cmd(app_dir, svc, db, ["psql", "-U", db["user"], "-d", "postgres", "-tAc", "select 1"],
                                        {"PGPASSWORD": db["password"] or ""}, ["-h", db["host"] or "127.0.0.1", "-p", str(db["port"] or 5432)])
            if run(cmd, env=env, cwd=cwd)[0] == 0:
                return True
        else:
            for b in ("mysql", "mariadb"):
                cmd, env, cwd = wrap_db_cmd(app_dir, svc, db, [b, "-u", db["user"], "-e", "select 1"],
                                            {"MYSQL_PWD": db["password"] or ""}, ["-h", db["host"] or "127.0.0.1", "-P", str(db["port"] or 3306)])
                if run(cmd, env=env, cwd=cwd)[0] == 0:
                    return True
        time.sleep(2)
    return False


def db_table_sizes(app_dir, data_dir, limit=8):
    """Return (total_bytes, [(table, bytes), ...]) for the panel database, largest first."""
    db, flavor, svc, _ = detect_backend(app_dir)
    if db["scheme"] == "sqlite":
        src = resolve_sqlite(db, app_dir, data_dir)
        if not src:
            return 0, []
        rows = []
        try:
            con = sqlite3.connect(src)
            rows = con.execute("select name, sum(pgsize) from dbstat group by name order by 2 desc limit ?",
                               (limit,)).fetchall()
            con.close()
        except sqlite3.Error:
            pass
        return os.path.getsize(src), rows
    if db["scheme"] == "postgresql":
        q = ("select n.nspname||'.'||c.relname, pg_total_relation_size(c.oid) from pg_class c "
             "join pg_namespace n on n.oid=c.relnamespace where c.relkind='r' "
             "and n.nspname not in ('pg_catalog','information_schema') order by 2 desc limit %d" % limit)
        argv = ["psql", "-U", db["user"], "-d", db["name"], "-tA", "-F", "|", "-c", q]
        cmd, env, cwd = wrap_db_cmd(app_dir, svc, db, argv, {"PGPASSWORD": db["password"] or ""},
                                    ["-h", db["host"] or "127.0.0.1", "-p", str(db["port"] or 5432)])
        rc, out, e = run(cmd, env=env, cwd=cwd, timeout=60)
        total_q = f"select pg_database_size('{db['name']}')"
        cmd2, env2, cwd2 = wrap_db_cmd(app_dir, svc, db, ["psql", "-U", db["user"], "-d", db["name"], "-tA", "-c", total_q],
                                       {"PGPASSWORD": db["password"] or ""},
                                       ["-h", db["host"] or "127.0.0.1", "-p", str(db["port"] or 5432)])
        rc2, out2, _ = run(cmd2, env=env2, cwd=cwd2, timeout=60)
        if rc != 0:
            raise RuntimeError(e.strip()[-200:])
        rows = [(r.split("|")[0], int(r.split("|")[1])) for r in out.splitlines() if "|" in r]
        return int(out2.strip() or 0), rows
    q = ("select table_name, data_length+index_length from information_schema.tables "
         f"where table_schema='{db['name']}' order by 2 desc limit {limit}")
    for b in ("mysql", "mariadb"):
        cmd, env, cwd = wrap_db_cmd(app_dir, svc, db, [b, "-u", db["user"], "-N", "-B", "-e", q],
                                    {"MYSQL_PWD": db["password"] or ""},
                                    ["-h", db["host"] or "127.0.0.1", "-P", str(db["port"] or 3306)])
        rc, out, e = run(cmd, env=env, cwd=cwd, timeout=60)
        if rc == 0:
            rows = [(r.split("\t")[0], int(r.split("\t")[1])) for r in out.splitlines() if "\t" in r]
            return sum(v for _, v in rows), rows
    raise RuntimeError("could not query database sizes")


def stream_to_file(cmd, env, cwd, out_path):
    with open(out_path, "wb") as f:
        p = subprocess.Popen(cmd, env=env, cwd=cwd, stdout=f, stderr=subprocess.PIPE)
        errtxt = p.stderr.read().decode(errors="replace")
        rc = p.wait()
    return rc, errtxt


def file_tail(path, n=4096):
    with open(path, "rb") as f:
        f.seek(0, os.SEEK_END)
        f.seek(max(0, f.tell() - n))
        return f.read().decode(errors="replace")


def dump_migrator(app_dir, data_dir, stage, skip_tables=()):
    """Dump the panel DB in the layout ITP-Migrator restores.

    Returns the usual meta plus 'entries': [(absolute_path, name_inside_zip)].
    postgres/timescaledb -> db_dump/{globals.sql,manifest.tsv,db-001.sql}
    sqlite               -> pasarguard_data/<db file>
    mysql/mariadb        -> db_backup.sql
    """
    db, flavor, svc, _ = detect_backend(app_dir)
    meta = {"type": db["scheme"], "flavor": flavor, "name": db["name"], "service": svc, "entries": []}
    if db["scheme"] != "sqlite":
        ensure_service_running(app_dir, svc)

    if db["scheme"] == "sqlite":
        m = dump_database(app_dir, data_dir, stage, skip_tables)
        rel = m.get("rel_in_data") or "db.sqlite3"
        meta.update(source=m.get("source"), entries=[(os.path.join(stage, m["file"]), f"pasarguard_data/{rel}")])
        return meta

    if db["scheme"] == "postgresql":
        out_dir = os.path.join(stage, "db_dump")
        os.makedirs(out_dir, exist_ok=True)
        hf = ["-h", db["host"] or "127.0.0.1", "-p", str(db["port"] or 5432)]
        pw = {"PGPASSWORD": db["password"] or ""}
        argv = ["pg_dump", "-U", db["user"], "-d", db["name"], "--clean", "--if-exists"]
        argv += [f"--exclude-table-data={t}" for t in skip_tables or []]
        cmd, env, cwd = wrap_db_cmd(app_dir, svc, db, argv, pw, hf)
        dump = os.path.join(out_dir, "db-001.sql")
        rc, e = stream_to_file(cmd, env, cwd, dump)
        if rc != 0:
            raise RuntimeError(f"pg_dump failed: {e.strip()[-400:]}")
        if "PostgreSQL database dump complete" not in file_tail(dump):
            raise RuntimeError("pg_dump output looks incomplete")
        cmd, env, cwd = wrap_db_cmd(app_dir, svc, db, ["pg_dumpall", "-U", db["user"], "--globals-only"], pw, hf)
        glob_p = os.path.join(out_dir, "globals.sql")
        rc, e = stream_to_file(cmd, env, cwd, glob_p)
        if rc != 0:
            warn(f"pg_dumpall --globals-only failed ({e.strip()[-150:]}); roles are not included")
            open(glob_p, "w").close()
        tsver = ""
        if flavor == "timescaledb":
            cmd, env, cwd = wrap_db_cmd(app_dir, svc, db, ["psql", "-U", db["user"], "-d", db["name"], "-tAc",
                                                           "select extversion from pg_extension where extname='timescaledb'"], pw, hf)
            rc, so, _ = run(cmd, env=env, cwd=cwd, timeout=60)
            tsver = so.strip() if rc == 0 else ""
        with open(os.path.join(out_dir, "manifest.tsv"), "w") as f:
            f.write(f"# pg_backup_manifest\tv4.2\tformat=tsv\tdb_type={flavor}\n")
            f.write(f"{db['name']}\t{db['user']}\t1\tdb-001.sql\t{tsver}\n")
        meta["entries"] = [(os.path.join(out_dir, n), f"db_dump/{n}") for n in ("globals.sql", "manifest.tsv", "db-001.sql")]
        return meta

    if db["scheme"] in ("mysql", "mariadb"):
        hf = ["-h", db["host"] or "127.0.0.1", "-P", str(db["port"] or 3306)]
        out = os.path.join(stage, "db_backup.sql")
        last = ""
        for binary in ("mysqldump", "mariadb-dump"):
            argv = [binary, "-u", db["user"], "--single-transaction", "--routines", "--triggers", "--events",
                    "--databases", db["name"]]
            cmd, env, cwd = wrap_db_cmd(app_dir, svc, db, argv, {"MYSQL_PWD": db["password"] or ""}, hf)
            rc, e = stream_to_file(cmd, env, cwd, out)
            if rc == 0:
                if "Dump completed" not in file_tail(out):
                    raise RuntimeError("mysqldump output looks incomplete")
                meta["entries"] = [(out, "db_backup.sql")]
                return meta
            last = e.strip()[-400:]
        raise RuntimeError(f"mysqldump failed: {last}")
    raise RuntimeError(f"Unsupported database type: {db['scheme']}")
