import os
import unittest
import zipfile

from . import helpers
from itp_backup.archive import is_excluded
from itp_backup.backup import do_backup
from itp_backup.scan import cmd_scan


class ExcludeTests(unittest.TestCase):
    def test_patterns(self):
        pats = ["source", "source.backup.*", "*.dat"]
        self.assertTrue(is_excluded("source", pats))
        self.assertTrue(is_excluded("source/dashboard/x.js", pats))
        self.assertTrue(is_excluded("source.backup.2026.123", pats))
        self.assertTrue(is_excluded("assets/geoip.dat", pats))
        self.assertFalse(is_excluded(".env", pats))
        self.assertFalse(is_excluded("sources.txt", pats))

    def test_source_trees_and_db_dirs_are_not_archived(self):
        app, data = helpers.make_panel("ex")
        for d in ("source/dashboard", "source.backup.20261201.99", "backups"):
            os.makedirs(os.path.join(app, d))
            open(os.path.join(app, d, "big.bin"), "wb").write(b"x" * 1000)
        for d in ("mysql", "postgresql"):
            os.makedirs(os.path.join(data, d))
            open(os.path.join(data, d, "ibdata1"), "wb").write(b"x" * 1000)
        open(os.path.join(data, "geoip.dat"), "wb").write(b"x" * 1000)
        names = zipfile.ZipFile(do_backup(send=False)).namelist()
        self.assertFalse([n for n in names if "source" in n or "backups" in n or "mysql" in n or "postgresql" in n])
        self.assertIn("config/.env", names)
        self.assertIn("data/geoip.dat", names)          # kept unless the user excludes *.dat

    def test_scan_runs(self):
        helpers.make_panel("sc")
        cmd_scan()


if __name__ == "__main__":
    unittest.main()
