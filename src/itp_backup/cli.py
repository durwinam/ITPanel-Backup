"""Command line interface and interactive menu."""
import argparse
import datetime as dt
import html
import json
import os
import shutil
import socket
import sys
import urllib.parse

from .constants import BACKUP_DIR, CONF_FILE, DEFAULT_API_BASE, DEFAULTS, NAME, UNIT_NAME, VERSION
from .ui import C, ask, banner, confirm, err, fmt_minutes, human, info, mask, ok, parse_duration, warn
from .config import detect_dirs, load_config, load_state, need_root, save_config
from .shell import run
from .panel import detect_backend
from .archive import list_backups
from .telegram import TgError, clean_token, tg_call, tg_message, tg_target
from .backup import do_backup
from .restore import do_restore
from .scan import cmd_scan
from .scheduler import daemon
from .service import install_self, service_cmd


def cmd_setup():
    need_root()
    cfg = load_config()
    print(f"\n  {C.W}Telegram settings{C.X}  {C.D}(Enter keeps the current value){C.X}\n")
    cfg["bot_token"] = clean_token(ask("Bot token (from @BotFather)", cfg["bot_token"]))
    cfg["chat_id"] = ask("Group / chat ID (e.g. -1001234567890)", cfg["chat_id"]).strip()
    cfg["thread_id"] = ask("Topic (thread) ID, optional", cfg["thread_id"])
    cfg["proxy"] = ask("Proxy for Telegram, optional (http:// or socks5://)", cfg["proxy"])
    cfg["api_base"] = ask("Custom Telegram API URL, optional (reverse proxy)", cfg["api_base"])
    cfg["title"] = ask("Backup title / panel name", cfg["title"])
    while True:
        v = ask("Backup interval (30m, 1h, 6h, 1d)", fmt_minutes(cfg["interval_minutes"]))
        try:
            cfg["interval_minutes"] = parse_duration(v)
            break
        except ValueError as e:
            err(str(e))
    cfg["keep_local"] = int(ask("Local backups to keep", str(cfg["keep_local"])) or cfg["keep_local"])
    app, data = detect_dirs(cfg)
    cfg["app_dir"] = ask("Panel directory", cfg["app_dir"] or app)
    cfg["data_dir"] = ask("Panel data directory", cfg["data_dir"] or data)
    save_config(cfg)
    ok(f"Saved {CONF_FILE}")
    if cfg["bot_token"] and cfg["chat_id"] and confirm("Send a test message now?", True):
        cmd_test()


def cmd_test():
    """Step-by-step Telegram diagnostics. Returns True when a message was delivered."""
    cfg = load_config()
    if not (cfg.get("bot_token") and cfg.get("chat_id")):
        err("Telegram is not configured (run: itp-backup setup)")
        return False
    proxy = cfg.get("proxy")
    host = urllib.parse.urlparse(cfg.get("api_base") or DEFAULT_API_BASE).hostname
    env_proxy = [k for k in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY") if os.environ.get(k)]
    if proxy:
        info(f"Using proxy {proxy}")
    elif env_proxy:
        warn(f"System proxy variable set ({env_proxy[0]}) - it will be used for Telegram")
    elif host:
        try:
            socket.getaddrinfo(host, 443)
            ok(f"DNS OK: {host}")
        except OSError as e:
            err(f"Cannot resolve {host}: {e}  (set a proxy or a custom API URL via `itp-backup setup`)")
            return False
    try:
        me = tg_call(cfg, "getMe", retries=1)
        ok(f"Bot token OK: @{me.get('username')}")
    except TgError as e:
        err(f"Bot token check failed: {e}")
        if "401" in str(e) or "404" in str(e):
            warn("The token looks invalid - copy it again from @BotFather")
        return False
    try:
        chat = tg_call(cfg, "getChat", tg_target(cfg), retries=1)
        ok(f"Chat OK: {chat.get('title') or chat.get('username') or chat.get('first_name')} ({chat.get('type')})")
    except TgError as e:
        err(f"Chat check failed: {e}")
        warn("Group IDs look like -1001234567890. Add the bot to the group first (as admin for channels).")
        return False
    try:
        tg_message(cfg, f"✅ <b>{NAME}</b> test message from <code>{html.escape(socket.gethostname())}</code>")
        ok("Test message delivered")
        return True
    except TgError as e:
        err(f"Sending failed: {e}")
        return False


def cmd_status():
    cfg = load_config()
    st = load_state()
    app, data = detect_dirs(cfg)
    print(f"\n  {C.W}Panel dir{C.X}   {app or C.R + 'not found' + C.X}")
    print(f"  {C.W}Data dir{C.X}    {data or C.R + 'not found' + C.X}")
    if app:
        try:
            db, flavor, svc, _ = detect_backend(app)
            print(f"  {C.W}Database{C.X}    {flavor}" + (f"  (service: {svc})" if svc else "") +
                  (f"  name: {db['name']}" if db.get("name") else ""))
        except Exception as e:
            print(f"  {C.W}Database{C.X}    {C.R}{e}{C.X}")
    print(f"  {C.W}Telegram{C.X}    token {mask(cfg['bot_token']) or C.R + 'missing' + C.X}   chat {cfg['chat_id'] or C.R + 'missing' + C.X}"
          + (f"   topic {cfg['thread_id']}" if cfg["thread_id"] else "") + (f"   proxy {cfg['proxy']}" if cfg["proxy"] else ""))
    print(f"  {C.W}Schedule{C.X}    every {fmt_minutes(cfg['interval_minutes'])}   keep {cfg['keep_local']} local")
    active = shutil.which("systemctl") and run(["systemctl", "is-active", UNIT_NAME])[1].strip()
    print(f"  {C.W}Service{C.X}     {C.G + active + C.X if active == 'active' else (active or 'n/a')}")
    if st.get("last_success"):
        t = dt.datetime.fromtimestamp(st["last_success"])
        nxt = dt.datetime.fromtimestamp(st.get("last_attempt", st["last_success"]) + cfg["interval_minutes"] * 60)
        print(f"  {C.W}Last OK{C.X}     {t:%F %T}  {st.get('last_file', '')}")
        print(f"  {C.W}Next run{C.X}    {nxt:%F %T}  {C.D}(if the service is running){C.X}")
    if st.get("last_error"):
        print(f"  {C.W}Last error{C.X}  {C.R}{st['last_error']}{C.X}")
    print(f"  {C.W}Local{C.X}       {len(list_backups())} backup(s) in {BACKUP_DIR}\n")


def cmd_list():
    files = list_backups()
    if not files:
        warn("No local backups yet")
        return
    print()
    for i, f in enumerate(files, 1):
        t = dt.datetime.fromtimestamp(os.path.getmtime(f))
        print(f"  {C.B}{i:>2}{C.X}  {t:%F %T}  {human(os.path.getsize(f)):>9}  {os.path.basename(f)}")
    print()


def cmd_config(args):
    cfg = load_config()
    if args.action == "show":
        shown = dict(cfg, bot_token=mask(cfg["bot_token"]))
        print(json.dumps(shown, indent=2, ensure_ascii=False))
        return
    k, v = args.key, args.value
    if k not in DEFAULTS:
        raise SystemExit(f"Unknown key. Valid: {', '.join(DEFAULTS)}")
    if k == "interval_minutes":
        v = parse_duration(v)
    elif isinstance(DEFAULTS[k], list):
        v = [x.strip() for x in v.split(",") if x.strip()]
    elif isinstance(DEFAULTS[k], bool):
        v = v.lower() in ("1", "true", "yes", "on")
    elif isinstance(DEFAULTS[k], int):
        v = int(v)
    cfg[k] = v
    save_config(cfg)
    ok(f"{k} updated")


def pick_backup():
    files = list_backups()
    if not files:
        warn("No local backups found. You can also pass a file path.")
        return ask("Path to backup file")
    cmd_list()
    v = ask("Number or path of the backup to restore")
    return files[int(v) - 1] if v.isdigit() and 0 < int(v) <= len(files) else v


def guarded(fn, *a, **k):
    try:
        return fn(*a, **k)
    except KeyboardInterrupt:
        warn("Interrupted")
    except (RuntimeError, TgError) as e:
        err(str(e))
    except SystemExit as e:
        if e.code not in (0, None):
            err(str(e.code))


def menu():
    need_root()
    while True:
        if C.on:
            os.system("clear")
        banner()
        for k, t in [("1", "Backup now (and send to Telegram)"), ("2", "Setup Telegram / schedule"),
                     ("3", "Scheduler service  (install / start / stop / status)"), ("4", "List local backups"),
                     ("5", "Restore from a backup"), ("6", "Send Telegram test message"),
                     ("7", "Status"), ("8", "Install as `itp-backup` command"), ("9", "Size report (why is the backup big?)"), ("0", "Exit")]:
            print(f"   {C.B}{k}{C.X}  {t}")
        print()
        c = ask("Select")
        if c == "0":
            return
        if c == "1":
            guarded(do_backup)
        elif c == "2":
            guarded(cmd_setup)
        elif c == "3":
            a = ask("Action: install / start / stop / restart / status / logs / uninstall", "status")
            if a in ("install", "start", "stop", "restart", "status", "logs", "uninstall"):
                guarded(service_cmd, a)
        elif c == "4":
            cmd_list()
        elif c == "5":
            guarded(lambda: do_restore(pick_backup()))
        elif c == "6":
            cmd_test()
        elif c == "7":
            cmd_status()
        elif c == "8":
            guarded(install_self)
        elif c == "9":
            guarded(cmd_scan)
        input(f"\n  {C.D}Press Enter to continue...{C.X}")


def main():
    ap = argparse.ArgumentParser(prog="itp-backup", description=f"{NAME} v{VERSION} - IDONT-PANEL backup toolkit")
    ap.add_argument("-V", "--version", action="version", version=f"{NAME} {VERSION}")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("setup", help="configure Telegram, schedule and paths")
    b = sub.add_parser("backup", help="run a backup now")
    b.add_argument("--no-send", action="store_true", help="do not send to Telegram")
    sub.add_parser("daemon", help="run the scheduler in the foreground")
    s = sub.add_parser("service", help="manage the systemd scheduler service")
    s.add_argument("action", choices=["install", "uninstall", "start", "stop", "restart", "status", "logs"])
    sub.add_parser("list", help="list local backups")
    sub.add_parser("status", help="show configuration and state")
    sub.add_parser("test", help="Telegram diagnostics + test message")
    sub.add_parser("scan", help="size report: what makes the backup big")
    r = sub.add_parser("restore", help="restore a backup (.zip or first .zip.001 part)")
    r.add_argument("file")
    r.add_argument("-y", "--yes", action="store_true", help="skip the confirmation prompt")
    r.add_argument("--no-safety", action="store_true", help="skip the pre-restore safety backup")
    c = sub.add_parser("config", help="show or change a setting")
    c.add_argument("action", choices=["show", "set"])
    c.add_argument("key", nargs="?")
    c.add_argument("value", nargs="?")
    sub.add_parser("install", help="install to /opt/itp-backup and add the `itp-backup` command")
    a = ap.parse_args()

    try:
        if a.cmd is None:
            menu()
        elif a.cmd == "setup":
            cmd_setup()
        elif a.cmd == "backup":
            do_backup(send=not a.no_send)
        elif a.cmd == "daemon":
            daemon()
        elif a.cmd == "service":
            service_cmd(a.action)
        elif a.cmd == "list":
            cmd_list()
        elif a.cmd == "status":
            cmd_status()
        elif a.cmd == "test":
            sys.exit(0 if cmd_test() else 1)
        elif a.cmd == "scan":
            cmd_scan()
        elif a.cmd == "restore":
            do_restore(a.file, a.yes, a.no_safety)
        elif a.cmd == "config":
            if a.action == "set" and not (a.key and a.value):
                raise SystemExit("usage: itp-backup config set KEY VALUE")
            cmd_config(a)
        elif a.cmd == "install":
            install_self()
    except KeyboardInterrupt:
        print()
        sys.exit(130)
    except (RuntimeError, TgError) as e:
        err(str(e))
        sys.exit(1)
