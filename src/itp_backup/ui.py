"""Terminal output helpers and small formatting utilities."""
import os
import re
import sys

from .constants import VERSION


class C:
    on = sys.stdout.isatty() and os.environ.get("NO_COLOR") is None
    R = "\033[38;5;203m" if on else ""
    G = "\033[38;5;114m" if on else ""
    Y = "\033[38;5;221m" if on else ""
    B = "\033[38;5;75m" if on else ""
    D = "\033[2m" if on else ""
    W = "\033[1m" if on else ""
    X = "\033[0m" if on else ""


def ok(m):    print(f"  {C.G}✔{C.X} {m}", flush=True)


def err(m):   print(f"  {C.R}✘{C.X} {m}", flush=True)


def info(m):  print(f"  {C.B}•{C.X} {m}", flush=True)


def warn(m):  print(f"  {C.Y}!{C.X} {m}", flush=True)


def banner():
    print(f"""{C.B}
  ╦╔╦╗╔═╗   ╔╗ ╔═╗╔═╗╦╔═╦ ╦╔═╗
  ║ ║ ╠═╝───╠╩╗╠═╣║  ╠╩╗║ ║╠═╝
  ╩ ╩ ╩     ╚═╝╩ ╩╚═╝╩ ╩╚═╝╩   {C.D}v{VERSION}{C.X}
  {C.D}Backup & restore toolkit for IDONT-PANEL{C.X}
""")


def ask(prompt, default=None, secret=False):
    suffix = f" [{default}]" if default not in (None, "") else ""
    try:
        v = input(f"  {C.W}{prompt}{C.X}{suffix}: ").strip()
    except EOFError:
        v = ""
    return v if v else (default if default is not None else "")


def confirm(prompt, default=False):
    d = "Y/n" if default else "y/N"
    v = ask(f"{prompt} ({d})").lower()
    if not v:
        return default
    return v in ("y", "yes")


def human(n):
    n = float(n)
    for u in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or u == "TB":
            return f"{n:.0f} {u}" if u == "B" else f"{n:.1f} {u}"
        n /= 1024


def mask(s):
    return "" if not s else ("****" if len(s) <= 8 else s[:4] + "…" + s[-4:])


def parse_duration(s):
    """'30m' '1h' '6h' '1d' or bare number (minutes) -> minutes."""
    m = re.fullmatch(r"\s*(\d+)\s*([mhd]?)\s*", str(s).lower())
    if not m:
        raise ValueError("use formats like 30m, 1h, 6h, 1d")
    n, u = int(m.group(1)), m.group(2) or "m"
    mins = n * {"m": 1, "h": 60, "d": 1440}[u]
    if mins < 1:
        raise ValueError("interval must be at least 1 minute")
    return mins


def fmt_minutes(m):
    if m % 1440 == 0:
        return f"{m // 1440}d"
    if m % 60 == 0:
        return f"{m // 60}h"
    return f"{m}m"
