# Build Report — ITPanel-Backup 0.4.0

Built from supplied ITPanel-Backup 0.3.1 source and aligned against supplied IDONT-PANEL 0.6.1 and ITP-Migrator 1.5.19 source snapshots.

Applied: database adapter improvements, PostgreSQL globals export, Docker Compose capture, remote Node required-path checks, archive finalization, and version alignment.

Validation: Python compileall passed; install.sh and tools/update.sh Bash syntax passed; pytest passed 11/11 including encrypted artifact round-trip, final manifest/report verification, SQLite online snapshot and remote-node input rejection. Live database, live Docker, remote SSH and restore-drill validation are not claimed.
