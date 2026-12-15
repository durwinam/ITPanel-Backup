import os
import shutil
import sqlite3
import unittest
import zipfile

from . import helpers
from itp_backup.archive import list_backups
from itp_backup.backup import do_backup
from itp_backup.restore import do_restore
from itp_backup.telegram import split_file


class RoundTripTests(unittest.TestCase):
    def test_backup_and_restore_sqlite(self):
        app, data = helpers.make_panel("rt")
        path = do_backup(send=False)
        self.assertTrue(os.path.isfile(path))
        self.assertEqual(oct(os.stat(path).st_mode & 0o777), "0o600")
        names = zipfile.ZipFile(path).namelist()
        for expected in ("manifest.json", "db/db.sqlite3", "config/.env", "data/certs/a.pem"):
            self.assertIn(expected, names)
        self.assertNotIn("data/db.sqlite3", names)          # DB only via consistent snapshot

        os.remove(os.path.join(data, "db.sqlite3"))
        shutil.rmtree(os.path.join(data, "certs"))
        open(os.path.join(app, ".env"), "w").write("BROKEN")
        do_restore(path, assume_yes=True, skip_safety=True)

        rows = sqlite3.connect(os.path.join(data, "db.sqlite3")).execute("select name from users").fetchall()
        self.assertEqual(rows, [("ali",)])
        self.assertIn("sqlite", open(os.path.join(app, ".env")).read())
        self.assertTrue(os.path.isfile(os.path.join(data, "certs", "a.pem")))

    def test_retention_keeps_newest(self):
        helpers.make_panel("ret")
        from itp_backup.archive import apply_retention
        for i in range(3):
            p = do_backup(send=False, label=f"r{i}")
            os.utime(p, (1_000_000 + i, 1_000_000 + i))
        apply_retention(2)
        self.assertLessEqual(len(list_backups()), 2)

    def test_split_file(self):
        import itp_backup.telegram as tg
        p = os.path.join(helpers.ROOT, "big.bin")
        open(p, "wb").write(b"x" * 25)
        old, tg.TG_CHUNK = tg.TG_CHUNK, 10
        try:
            parts = split_file(p)
        finally:
            tg.TG_CHUNK = old
        self.assertEqual(len(parts), 3)
        self.assertEqual(b"".join(open(x, "rb").read() for x in parts), b"x" * 25)


if __name__ == "__main__":
    unittest.main()
