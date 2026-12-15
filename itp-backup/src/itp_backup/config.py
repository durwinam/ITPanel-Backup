"""Configuration and state persistence."""
import contextlib
import json
import os

from .constants import APP_DIR_CANDIDATES, CONF_DIR, CONF_FILE, DATA_DIR_CANDIDATES, DEFAULTS, STATE_FILE


def atomic_write_json(path, data, mode=0o600):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(fd, "w") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def load_config():
    cfg = dict(DEFAULTS)
    try:
        with open(CONF_FILE) as f:
            cfg.update(json.load(f))
    except FileNotFoundError:
        pass
    except json.JSONDecodeError as e:
        raise SystemExit(f"Config file is corrupt ({CONF_FILE}): {e}")
    return cfg


def save_config(cfg):
    atomic_write_json(CONF_FILE, cfg)
    with contextlib.suppress(OSError):
        os.chmod(CONF_DIR, 0o700)


def load_state():
    try:
        with open(STATE_FILE) as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_state(**kw):
    st = load_state()
    st.update(kw)
    atomic_write_json(STATE_FILE, st, 0o644)


def detect_dirs(cfg):
    app = cfg.get("app_dir") or next((d for d in APP_DIR_CANDIDATES if os.path.isdir(d)), "")
    data = cfg.get("data_dir") or next((d for d in DATA_DIR_CANDIDATES if os.path.isdir(d)), "")
    return app, data


def need_root():
    if os.geteuid() != 0 and not os.environ.get("ITP_ALLOW_NONROOT"):
        raise SystemExit("This command must be run as root (use sudo).")
