"""Telegram client tests against an in-process fake Bot API server."""
import email
import json
import os
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

from . import helpers
from itp_backup import telegram as tg
from itp_backup.backup import do_backup

os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1"
TOKEN = "123456:ABCdef"
CALLS = []


class FakeAPI(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _reply(self, code, obj):
        raw = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        ctype = self.headers.get("Content-Type", "")
        method = self.path.rsplit("/", 1)[-1]
        if f"/bot{TOKEN}/" not in self.path:
            return self._reply(401, {"ok": False, "description": "Unauthorized"})
        if ctype.startswith("application/json"):
            data = json.loads(body or b"{}")
            CALLS.append((method, data, None))
        else:  # multipart: parse like a real server would
            msg = email.message_from_bytes(b"Content-Type: " + ctype.encode() + b"\r\n\r\n" + body)
            data, file = {}, None
            for part in msg.get_payload():
                name = part.get_param("name", header="content-disposition")
                if part.get_filename():
                    file = (part.get_filename(), part.get_payload(decode=True))
                else:
                    data[name] = part.get_payload(decode=True).decode()
            CALLS.append((method, data, file))
        if method == "getMe":
            return self._reply(200, {"ok": True, "result": {"username": "itp_bot"}})
        if method == "getChat":
            if str(CALLS[-1][1].get("chat_id")) != "-100999":
                return self._reply(400, {"ok": False, "description": "Bad Request: chat not found"})
            return self._reply(200, {"ok": True, "result": {"title": "Backups", "type": "supergroup"}})
        self._reply(200, {"ok": True, "result": {"message_id": 1}})


class TelegramTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = HTTPServer(("127.0.0.1", 0), FakeAPI)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.cfg = {"bot_token": TOKEN, "chat_id": "-100999", "thread_id": "7", "proxy": "",
                   "api_base": f"http://127.0.0.1:{cls.srv.server_port}", "title": "T"}

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def setUp(self):
        CALLS.clear()

    def test_getme_uses_json_not_empty_multipart(self):
        self.assertEqual(tg.tg_call(self.cfg, "getMe")["username"], "itp_bot")
        self.assertEqual(CALLS[0][0], "getMe")

    def test_token_is_cleaned(self):
        self.assertEqual(tg.clean_token(' "bot123:AB" '), "123:AB")
        cfg = dict(self.cfg, bot_token=f"bot{TOKEN}")
        self.assertTrue(tg.tg_call(cfg, "getMe"))

    def test_error_message_contains_description(self):
        cfg = dict(self.cfg, chat_id="-1")
        with self.assertRaises(tg.TgError) as cm:
            tg.tg_call(cfg, "getChat", tg.tg_target(cfg), retries=1)
        self.assertIn("chat not found", str(cm.exception))
        with self.assertRaises(tg.TgError) as cm:
            tg.tg_call(dict(self.cfg, bot_token="1:bad"), "getMe", retries=1)
        self.assertIn("401", str(cm.exception))
        self.assertNotIn("1:bad", str(cm.exception))

    def test_send_message_topic(self):
        tg.tg_message(self.cfg, "<b>hi</b>")
        method, data, _ = CALLS[-1]
        self.assertEqual((method, data["message_thread_id"], data["parse_mode"]), ("sendMessage", 7, "HTML"))

    def test_backup_is_delivered_as_document(self):
        helpers.make_panel("tg")
        cfg = dict(self.cfg)
        import json as _j
        with open(os.path.join(os.environ["ITP_CONF_DIR"], "config.json")) as f:
            saved = _j.load(f)
        saved.update(cfg, send_telegram=True)
        with open(os.path.join(os.environ["ITP_CONF_DIR"], "config.json"), "w") as f:
            _j.dump(saved, f)
        path = do_backup(send=True)
        method, data, file = CALLS[-1]
        self.assertEqual(method, "sendDocument")
        self.assertEqual(data["chat_id"], "-100999")
        self.assertEqual(data["message_thread_id"], "7")
        self.assertEqual(file[0], os.path.basename(path))
        self.assertEqual(file[1], open(path, "rb").read())

    def test_large_backup_is_split_and_parts_cleaned(self):
        helpers.make_panel("tg2")
        from itp_backup.archive import create_archive
        path, man = create_archive(dict(self.cfg, app_dir=helpers.os.path.join(helpers.ROOT, "tg2", "app"),
                                        data_dir=helpers.os.path.join(helpers.ROOT, "tg2", "data")))
        old, tg.TG_CHUNK = tg.TG_CHUNK, 400
        try:
            tg.send_archive(self.cfg, path, man)
        finally:
            tg.TG_CHUNK = old
        docs = [c for c in CALLS if c[0] == "sendDocument"]
        self.assertGreater(len(docs), 1)
        self.assertEqual(b"".join(d[2][1] for d in docs), open(path, "rb").read())
        self.assertEqual([f for f in os.listdir(os.path.dirname(path)) if f.endswith((".001", ".002"))], [])


if __name__ == "__main__":
    unittest.main()
