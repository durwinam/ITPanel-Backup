"""systemd service management and self-install."""
import contextlib
import os
import shutil
import sys

from .constants import BIN_LINK, INSTALL_DIR, NAME, UNIT_NAME, UNIT_PATH
from .ui import err, ok
from .config import need_root
from .shell import run


def systemctl(*args):
    return run(["systemctl", *args])


def service_cmd(action):
    need_root()
    if not shutil.which("systemctl"):
        raise SystemExit("systemd is not available on this system")
    if action == "install":
        install_self()
        unit = (f"[Unit]\nDescription={NAME} scheduler\nAfter=network-online.target docker.service\n"
                f"Wants=network-online.target\n\n[Service]\nType=simple\n"
                f"Environment=PYTHONPATH={INSTALL_DIR}\n"
                f"ExecStart={sys.executable} -m itp_backup daemon\nRestart=always\nRestartSec=10\n\n"
                f"[Install]\nWantedBy=multi-user.target\n")
        with open(UNIT_PATH, "w") as f:
            f.write(unit)
        systemctl("daemon-reload")
        rc, _, e = systemctl("enable", "--now", UNIT_NAME)
        (ok if rc == 0 else err)("Service installed and started" if rc == 0 else e.strip())
    elif action == "uninstall":
        systemctl("disable", "--now", UNIT_NAME)
        with contextlib.suppress(FileNotFoundError):
            os.remove(UNIT_PATH)
        systemctl("daemon-reload")
        ok("Service removed")
    elif action in ("start", "stop", "restart"):
        rc, _, e = systemctl(action, UNIT_NAME)
        (ok if rc == 0 else err)(f"{action} ok" if rc == 0 else e.strip())
    elif action == "status":
        print(run(["systemctl", "status", UNIT_NAME, "--no-pager", "-l"])[1])
    elif action == "logs":
        os.execvp("journalctl", ["journalctl", "-u", UNIT_NAME, "-n", "60", "-f", "--no-pager"])


def install_self():
    """Copy the package to /opt/itp-backup and create the `itp-backup` launcher."""
    need_root()
    pkg_src = os.path.dirname(os.path.abspath(__file__))
    pkg_dst = os.path.join(INSTALL_DIR, "itp_backup")
    os.makedirs(INSTALL_DIR, exist_ok=True)
    if os.path.abspath(pkg_src) != os.path.abspath(pkg_dst):
        shutil.rmtree(pkg_dst, ignore_errors=True)
        shutil.copytree(pkg_src, pkg_dst, ignore=shutil.ignore_patterns("__pycache__"))
    with open(BIN_LINK, "w") as f:
        f.write(f"#!/bin/sh\nPYTHONPATH={INSTALL_DIR} exec {sys.executable} -m itp_backup \"$@\"\n")
    os.chmod(BIN_LINK, 0o755)
    ok(f"Installed: run `itp-backup` from anywhere  ({INSTALL_DIR})")
