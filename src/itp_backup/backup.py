"""Backup orchestration: lock, archive, deliver, retain."""
import contextlib
import fcntl
import html
import os
import socket
import time

from .constants import LOCK_FILE, NAME, STATE_DIR
from .config import load_config, need_root, save_state
from .archive import apply_retention, create_archive
from .telegram import send_archive, tg_message


def do_backup(send=True, label=""):
    need_root()
    cfg = load_config()
    os.makedirs(STATE_DIR, exist_ok=True)
    lock = open(LOCK_FILE, "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise RuntimeError("Another backup is already running")
    save_state(last_attempt=time.time())
    try:
        path, manifest = create_archive(cfg, label)
        apply_retention(cfg.get("keep_local", 5))   # before sending: a Telegram outage must not fill the disk
        if send and cfg.get("send_telegram", True):
            send_archive(cfg, path, manifest)
        save_state(last_ok=True, last_success=time.time(), last_file=os.path.basename(path), last_error="")
        return path
    except Exception as e:
        save_state(last_ok=False, last_error=str(e)[:500])
        if send and cfg.get("bot_token") and cfg.get("chat_id"):
            with contextlib.suppress(Exception):
                tg_message(cfg, f"❌ <b>{NAME}</b> backup failed on <code>{html.escape(socket.gethostname())}</code>\n"
                                f"<code>{html.escape(str(e)[:700])}</code>")
        raise
    finally:
        lock.close()
