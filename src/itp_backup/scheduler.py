"""Foreground scheduler loop used by the systemd service."""
import datetime as dt
import signal
import time

from .constants import NAME, VERSION
from .config import load_config, load_state, need_root, save_state
from .backup import do_backup


def daemon():
    need_root()
    stop = {"v": False}

    def _stop(*_):
        stop["v"] = True
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    print(f"{NAME} v{VERSION} scheduler started", flush=True)
    while not stop["v"]:
        cfg, st = load_config(), load_state()
        interval = int(cfg.get("interval_minutes", 60)) * 60
        wait = interval if st.get("last_ok", True) else min(interval, 600)   # retry failures sooner
        due = st.get("last_attempt", 0) + wait
        now = time.time()
        if now >= due:
            try:
                print(f"[{dt.datetime.now():%F %T}] running backup", flush=True)
                do_backup(send=True)
            except Exception as e:
                print(f"[{dt.datetime.now():%F %T}] backup failed: {e}", flush=True)
                save_state(last_attempt=time.time())
        else:
            time.sleep(min(15, max(1, due - now)))
    print("scheduler stopped", flush=True)
