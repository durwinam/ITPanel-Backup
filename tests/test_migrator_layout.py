import json
import os
import unittest
import zipfile

from . import helpers


class MigratorLayoutTests(unittest.TestCase):
    def test_sqlite_layout(self):
        helpers.make_panel("mig")
        from itp_backup.archive import create_archive
        from itp_backup.config import load_config
        cfg = dict(load_config(), layout="migrator")
        path, man = create_archive(cfg)
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
        for n in (".env", "docker-compose.yml", "pasarguard_data/db.sqlite3", "pasarguard_data/certs/a.pem"):
            self.assertIn(n, names)
        self.assertNotIn("manifest.json", names)
        self.assertEqual(man["db"]["flavor"], "sqlite")

    def test_legacy_restore_hint(self):
        from itp_backup.restore import do_restore
        p = os.path.join(helpers.ROOT, "fake.zip")
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("db_dump/manifest.tsv", "x")
        with self.assertRaises(RuntimeError) as c:
            do_restore(p, assume_yes=True)
        self.assertIn("ITP-Migrator", str(c.exception))


if __name__ == "__main__":
    unittest.main()


class CertAndNodeTests(unittest.TestCase):
    def test_external_cert_and_node(self):
        app, data = helpers.make_panel("mig2")
        ext = os.path.join(helpers.ROOT, "ext")
        os.makedirs(ext)
        for n in ("fullchain.pem", "privkey.pem"):
            open(os.path.join(ext, n), "w").write("x")
        open(os.path.join(data, "cert.pem"), "w").write("c")
        nopt, ndata = os.path.join(helpers.ROOT, "nopt"), os.path.join(helpers.ROOT, "ndata")
        os.makedirs(os.path.join(ndata, "certs"))
        os.makedirs(nopt)
        open(os.path.join(ndata, "certs", "ssl_cert.pem"), "w").write("n")
        open(os.path.join(nopt, ".env"), "w").write("X=1\n")
        with open(os.path.join(app, ".env"), "a") as f:
            f.write(f'UVICORN_SSL_CERTFILE = "{ext}/fullchain.pem"\nUVICORN_SSL_KEYFILE = "{ext}/privkey.pem"\n'
                    'OTHER_CERT = "/var/lib/pasarguard/cert.pem"\nGONE = "/nope/missing.pem"\n')
        from itp_backup.archive import create_archive
        from itp_backup.config import load_config
        cfg = dict(load_config(), layout="migrator", node_app_dir=nopt, node_data_dir=ndata)
        path, _ = create_archive(cfg)
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            ej = json.loads(z.read("external_files.json"))
        for n in (f"external_files{ext}/fullchain.pem", f"external_files{ext}/privkey.pem", "pasarguard_data/cert.pem",
                  "pg_node_data/certs/ssl_cert.pem", "pg_node_opt/.env"):
            self.assertIn(n, names)
        self.assertEqual(ej[f"external_files{ext}/privkey.pem"], f"{ext}/privkey.pem")


class ServiceStateTests(unittest.TestCase):
    def test_restarting_service(self):
        from unittest import mock
        from itp_backup import database
        with mock.patch.object(database, "compose", return_value=(0, "restarting\n", "")), \
                mock.patch.object(database.time, "sleep"), \
                mock.patch.object(database.time, "time", side_effect=[0, 1, 1000, 1000]):
            with self.assertRaises(RuntimeError) as c:
                database.ensure_service_running("/x", "timescaledb")
        self.assertIn("restarting", str(c.exception))
        with mock.patch.object(database, "compose", return_value=(0, "running\n", "")):
            database.ensure_service_running("/x", "timescaledb")


class StaleFilesTests(unittest.TestCase):
    def test_leftovers_not_archived(self):
        app, _ = helpers.make_panel("mig3")
        for d, f in (("db_dump", "db-001.sql"), ("backup", "x.bin"), ("pg_node_data", "n")):
            os.makedirs(os.path.join(app, d), exist_ok=True)
            open(os.path.join(app, d, f), "w").write("OLD")
        open(os.path.join(app, ".env.env.bak-before-restore"), "w").write("OLD")
        from itp_backup.archive import create_archive
        from itp_backup.config import load_config
        path, _ = create_archive(dict(load_config(), layout="migrator", node_app_dir="", node_data_dir=""))
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(sorted(names), sorted([".env", "docker-compose.yml", "pasarguard_data/db.sqlite3",
                                                "pasarguard_data/certs/a.pem"]))
