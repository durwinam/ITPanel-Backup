"""Telegram Bot API client (stdlib only)."""
import contextlib
import datetime as dt
import html
import json
import os
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

from .constants import DEFAULT_API_BASE, NAME, TG_CHUNK, VERSION
from .ui import human, info, ok
from .archive import sha256_file


class TgError(Exception):
    pass


@contextlib.contextmanager
def proxy_opener(proxy):
    if not proxy:
        yield urllib.request.build_opener()
        return
    u = urllib.parse.urlparse(proxy)
    if u.scheme in ("http", "https"):
        yield urllib.request.build_opener(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
        return
    if u.scheme in ("socks5", "socks5h", "socks4", "socks4a"):
        try:
            import socks  # PySocks
        except ImportError:
            raise TgError("SOCKS proxy needs PySocks: apt install python3-socks  (or pip install PySocks)")
        old = socket.socket
        ptype = socks.SOCKS4 if u.scheme.startswith("socks4") else socks.SOCKS5
        socks.set_default_proxy(ptype, u.hostname, u.port or 1080, u.scheme in ("socks5h", "socks4a"),
                                urllib.parse.unquote(u.username or "") or None,
                                urllib.parse.unquote(u.password or "") or None)
        socket.socket = socks.socksocket
        try:
            yield urllib.request.build_opener()
        finally:
            socket.socket = old
            socks.set_default_proxy()
        return
    raise TgError("Unsupported proxy scheme (use http://, socks5:// or socks4://)")


def clean_token(token):
    """Strip whitespace/quotes and an accidental leading 'bot' from a pasted token."""
    token = (token or "").strip().strip("\"'")
    return token[3:] if token.lower().startswith("bot") and ":" in token else token


def api_url(cfg, method):
    base = (cfg.get("api_base") or DEFAULT_API_BASE).strip().rstrip("/")
    return f"{base}/bot{clean_token(cfg.get('bot_token'))}/{method}"


def multipart(fields, file_path=None):
    """Build a multipart/form-data body (only used when a file is uploaded)."""
    b = "----ITP" + uuid.uuid4().hex
    parts = []
    for k, v in fields.items():
        parts += [f"--{b}".encode(), f'Content-Disposition: form-data; name="{k}"'.encode(), b"", str(v).encode()]
    if file_path:
        with open(file_path, "rb") as fh:
            data = fh.read()
        parts += [f"--{b}".encode(),
                  f'Content-Disposition: form-data; name="document"; filename="{os.path.basename(file_path)}"'.encode(),
                  b"Content-Type: application/octet-stream", b"", data]
    parts += [f"--{b}--".encode(), b""]
    return b"\r\n".join(parts), f"multipart/form-data; boundary={b}"


def tg_call(cfg, method, fields=None, file_path=None, timeout=60, retries=3):
    token = clean_token(cfg.get("bot_token"))
    if not token:
        raise TgError("Bot token is not configured (run: itp-backup setup)")
    url = api_url(cfg, method)
    if file_path:
        body, ctype = multipart(fields or {}, file_path)
    else:
        body, ctype = json.dumps(fields or {}).encode(), "application/json"
    last = "unknown error"
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, data=body,
                                         headers={"Content-Type": ctype, "User-Agent": f"{NAME}/{VERSION}"})
            with proxy_opener(cfg.get("proxy")) as op, op.open(req, timeout=timeout) as r:
                data = json.loads(r.read().decode())
            if data.get("ok"):
                return data["result"]
            last = f"{method}: {data.get('description', 'API error')}"
        except urllib.error.HTTPError as e:
            raw = e.read().decode(errors="replace")
            try:
                j = json.loads(raw)
            except ValueError:
                j = {}
            desc = j.get("description") or raw.strip()[:200] or \
                "empty response body - not from Telegram? check proxy / api_base"
            last = f"{method}: HTTP {e.code} - {desc}"
            if e.code == 429:
                time.sleep(int(j.get("parameters", {}).get("retry_after", 5)) + 1)
                continue
            if 400 <= e.code < 500:
                raise TgError(last.replace(token, "***"))
        except TgError:
            raise
        except Exception as e:
            last = f"{method}: {e}"
        time.sleep(3 * (attempt + 1))
    raise TgError(last.replace(token, "***"))


def tg_target(cfg):
    f = {"chat_id": str(cfg.get("chat_id")).strip()}
    thread = str(cfg.get("thread_id") or "").strip()
    if thread.isdigit():
        f["message_thread_id"] = int(thread)
    return f


def tg_message(cfg, text):
    f = tg_target(cfg)
    f.update(text=text, parse_mode="HTML", disable_web_page_preview=True)
    return tg_call(cfg, "sendMessage", f)


def split_file(path):
    size = os.path.getsize(path)
    if size <= TG_CHUNK:
        return [path]
    out, n = [], 0
    with open(path, "rb") as src:
        while True:
            buf = src.read(TG_CHUNK)
            if not buf:
                break
            n += 1
            p = f"{path}.{n:03d}"
            with open(p, "wb") as dst:
                dst.write(buf)
            os.chmod(p, 0o600)
            out.append(p)
    return out


def send_archive(cfg, path, manifest):
    if not (cfg.get("bot_token") and cfg.get("chat_id")):
        raise TgError("Telegram is not configured (run: itp-backup setup)")
    size = os.path.getsize(path)
    db = manifest["db"]
    sha = sha256_file(path)[:16]
    local = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    base = (f"📦 <b>{NAME}</b> · {html.escape(cfg.get('title') or 'panel')}\n"
            f"🖥 <code>{html.escape(socket.gethostname())}</code>\n"
            f"🕒 {local}\n"
            f"🗄 {html.escape(db['flavor'])}\n"
            f"📏 {human(size)}   🔐 <code>{sha}</code>")
    parts = split_file(path)
    try:
        for i, p in enumerate(parts, 1):
            cap = base
            if len(parts) > 1:
                cap += (f"\n🧩 Part {i}/{len(parts)}\n"
                        f"Join: <code>cat {html.escape(os.path.basename(path))}.* &gt; {html.escape(os.path.basename(path))}</code>")
            f = tg_target(cfg)
            f.update(caption=cap, parse_mode="HTML")
            info(f"Uploading {os.path.basename(p)} ({human(os.path.getsize(p))}) ...")
            tg_call(cfg, "sendDocument", f, file_path=p, timeout=600)
    finally:
        if len(parts) > 1:
            for p in parts:
                with contextlib.suppress(OSError):
                    os.remove(p)
    ok("Sent to Telegram" + (f" ({len(parts)} parts)" if len(parts) > 1 else ""))
