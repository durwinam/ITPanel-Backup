# ITPanel-Backup v0.4.1

Encrypted backup utility for **IDONT PANEL 0.6.1** and **IDONT NODE 0.2.1**.

## Official repository

- Repository: https://github.com/durwinam/ITPanel-Backup
- Clone URL: https://github.com/durwinam/ITPanel-Backup.git
- Latest source ZIP: https://github.com/durwinam/ITPanel-Backup/archive/refs/heads/main.zip
- Releases: https://github.com/durwinam/ITPanel-Backup/releases

## Recommended installation (GitHub)

Run these commands on the target Ubuntu/Debian server:

```bash
sudo apt-get update
sudo apt-get install -y ca-certificates curl unzip
TMP_DIR="$(mktemp -d)"
curl -fL --retry 3 "https://github.com/durwinam/ITPanel-Backup/archive/refs/heads/main.zip" -o "$TMP_DIR/itpanel-backup.zip"
unzip -q "$TMP_DIR/itpanel-backup.zip" -d "$TMP_DIR"
cd "$TMP_DIR/ITPanel-Backup-main"
sudo bash install.sh
cd /
rm -rf "$TMP_DIR"
```

The installer validates the repository package before installation. It uses the files from the exact downloaded repository snapshot; it does not mix files from different branches or versions.

## Alternative: clone with Git

```bash
sudo apt-get update
sudo apt-get install -y git
git clone --depth 1 https://github.com/durwinam/ITPanel-Backup.git
cd ITPanel-Backup
sudo bash install.sh
```

## Update

After installation:

```bash
sudo idont-backup update
```

The updater resolves `main` to an exact 40-character commit SHA, downloads that exact commit from GitHub, validates the expected source tree and syntax, creates a rollback snapshot, installs the repository-controlled code, and restarts the backup services. It preserves `/etc/itpanel-backup`, backup archives, credentials, and panel data.

## Manual download

Download the ZIP from the repository:

https://github.com/durwinam/ITPanel-Backup/archive/refs/heads/main.zip

Extract it, enter the `ITPanel-Backup-main` directory, then run:

```bash
sudo bash install.sh
```

## Safety and scope

- This release does not provide in-place Restore. A verified backup archive is not proof of a successful disaster-recovery restore.
- IDONT data paths are used; there is no silent fallback to PasarGuard data directories.
- Remote Nodes require explicitly configured SSH credentials and pinned `known_hosts`; panel inventory alone does not back up a remote filesystem.
- Archives contain secrets and private keys and are encrypted. Protect `/etc/itpanel-backup/config.json` (mode `0600`) and store its encryption passphrase separately.
- Updates keep a timestamped rollback snapshot under `/var/backups/itpanel-backup-update`.

## Validation

Static Python compilation, Bash syntax checks, and isolated tests are not a substitute for a live Docker, database, Node, and restore validation on a disposable test server.
