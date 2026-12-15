import os
import unittest

from . import helpers  # noqa: F401  (sets up the isolated environment)
from itp_backup.panel import parse_db_url
from itp_backup.restore import safe_target
from itp_backup.ui import fmt_minutes, human, mask, parse_duration


class ParsingTests(unittest.TestCase):
    def test_duration(self):
        self.assertEqual(parse_duration("30m"), 30)
        self.assertEqual(parse_duration("1h"), 60)
        self.assertEqual(parse_duration("2d"), 2880)
        self.assertEqual(parse_duration("15"), 15)
        for bad in ("", "0", "abc", "1w"):
            with self.assertRaises(ValueError):
                parse_duration(bad)

    def test_fmt_minutes(self):
        self.assertEqual(fmt_minutes(60), "1h")
        self.assertEqual(fmt_minutes(90), "90m")
        self.assertEqual(fmt_minutes(1440), "1d")

    def test_db_url_postgres(self):
        d = parse_db_url("postgresql+asyncpg://user:p%40ss@localhost:5432/pasarguard")
        self.assertEqual((d["scheme"], d["user"], d["password"], d["host"], d["port"], d["name"]),
                         ("postgresql", "user", "p@ss", "localhost", 5432, "pasarguard"))

    def test_db_url_mysql_no_port(self):
        d = parse_db_url("mysql+asyncmy://root:pw@127.0.0.1/pasarguard")
        self.assertEqual((d["scheme"], d["port"], d["name"]), ("mysql", None, "pasarguard"))

    def test_db_url_sqlite(self):
        self.assertEqual(parse_db_url("sqlite+aiosqlite:///db.sqlite3")["path"], "db.sqlite3")
        self.assertEqual(parse_db_url("sqlite+aiosqlite:////var/lib/x/db.sqlite3")["path"], "/var/lib/x/db.sqlite3")

    def test_helpers(self):
        self.assertEqual(human(1536), "1.5 KB")
        self.assertEqual(mask("abcdefghijkl"), "abcd…ijkl")


class SecurityTests(unittest.TestCase):
    def test_zip_slip_rejected(self):
        root = os.path.abspath("/tmp/itp-root")
        with self.assertRaises(RuntimeError):
            safe_target(root, "../../etc/passwd")
        self.assertTrue(safe_target(root, "a/b.txt").startswith(root))


if __name__ == "__main__":
    unittest.main()
