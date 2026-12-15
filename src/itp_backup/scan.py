"""Size report: shows what makes the backup big and what is already excluded."""
import contextlib
import os

from .archive import is_excluded
from .config import detect_dirs, load_config
from .constants import DB_DIR_NAMES, SKIP_DIR_NAMES
from .database import db_table_sizes
from .ui import C, err, human, info, warn


def tree_size(path):
    total = 0
    for dp, dns, fns in os.walk(path):
        dns[:] = [d for d in dns if d not in SKIP_DIR_NAMES]
        for fn in fns:
            with contextlib.suppress(OSError):
                total += os.lstat(os.path.join(dp, fn)).st_size
    return total


def report_dir(title, root, exclude, only=None):
    print(f"\n  {C.W}{title}{C.X}  {root}")
    if not root or not os.path.isdir(root):
        warn("not found")
        return 0
    rows = []
    for name in sorted(os.listdir(root)):
        p = os.path.join(root, name)
        size = tree_size(p) if os.path.isdir(p) and not os.path.islink(p) else (os.lstat(p).st_size if os.path.exists(p) or os.path.islink(p) else 0)
        if only is not None and name not in only:
            status = "not archived (not in app_include)"
        elif os.path.isdir(p) and name.lower() in DB_DIR_NAMES:
            status = "excluded (database files)"
        elif is_excluded(name, exclude):
            status = "excluded (exclude list)"
        else:
            status = "included"
        rows.append((name, size, status))
    included = 0
    for name, size, status in sorted(rows, key=lambda r: r[1], reverse=True):
        if status == "included":
            included += size
        color = C.G if status == "included" else C.D
        flag = f"  {C.Y}<- large{C.X}" if status == "included" and size > 50 * 1024 * 1024 else ""
        print(f"    {human(size):>9}  {name:<28} {color}{status}{C.X}{flag}")
    return included


def cmd_scan():
    cfg = load_config()
    app, data = detect_dirs(cfg)
    exclude = cfg.get("exclude") or []
    only = cfg.get("app_include") or [] if cfg.get("layout", "migrator") == "migrator" else None
    total = report_dir("Panel dir", app, exclude, only)
    if cfg.get("include_data", True):
        total += report_dir("Data dir", data, exclude)
    print(f"\n  {C.W}Files going into the archive (uncompressed){C.X}: {human(total)}")
    if app:
        try:
            size, tables = db_table_sizes(app, data)
            print(f"\n  {C.W}Database{C.X}  total {human(size)} (dump is gzip-compressed, usually much smaller)")
            for name, sz in tables:
                print(f"    {human(sz):>9}  {name}")
            skip = cfg.get("db_skip_data") or []
            if skip:
                info("db_skip_data: " + ", ".join(skip))
            elif tables and tables[0][1] > 100 * 1024 * 1024:
                warn("Large tables are usually usage history. To skip their rows (PostgreSQL only):\n"
                     "      itp-backup config set db_skip_data node_user_usages,node_usages,node_stats")
        except Exception as e:
            err(f"Could not read database sizes: {e}")
    print(f"\n  {C.D}Trim files with: itp-backup config set exclude \"source,source.backup.*,backups,*.dat\"{C.X}\n")
