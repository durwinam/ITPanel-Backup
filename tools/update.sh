#!/usr/bin/env bash
# ITPanel-Backup verified updater: retrieves an exact commit from the canonical repository.
set -Eeuo pipefail
REPO="durwinam/ITPanel-Backup"
API="https://api.github.com/repos/${REPO}"
ARCHIVE="https://codeload.github.com/${REPO}/zip"
TMP="$(mktemp -d /tmp/itpanel-backup-update.XXXXXX)"
BACKUP_ROOT="/var/backups/itpanel-backup-update"
cleanup(){ rm -rf "$TMP"; }
trap cleanup EXIT

if [[ "${EUID}" -ne 0 ]]; then echo "Run update with sudo: sudo idont-backup update" >&2; exit 1; fi
command -v curl >/dev/null || { echo "curl is required" >&2; exit 1; }
command -v python3 >/dev/null || { echo "python3 is required" >&2; exit 1; }
command -v unzip >/dev/null || { echo "unzip is required" >&2; exit 1; }

echo "[1/6] Verifying canonical GitHub repository: https://github.com/${REPO}"
curl --fail --silent --show-error --location --retry 3 --connect-timeout 15 \
  -H 'Accept: application/vnd.github+json' -H 'X-GitHub-Api-Version: 2022-11-28' \
  "${API}/commits/main" -o "${TMP}/commit.json"
COMMIT="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["sha"])' "${TMP}/commit.json")"
[[ "$COMMIT" =~ ^[0-9a-f]{40}$ ]] || { echo "GitHub returned an invalid commit SHA" >&2; exit 1; }
echo "[+] Repository main resolved to commit ${COMMIT}"

echo "[2/6] Downloading that exact repository commit"
curl --fail --silent --show-error --location --retry 3 --connect-timeout 15 \
  "${ARCHIVE}/${COMMIT}" -o "${TMP}/source.zip"
unzip -q "${TMP}/source.zip" -d "${TMP}/source"
SRC="$(find "${TMP}/source" -mindepth 1 -maxdepth 1 -type d -print -quit)"
[[ -n "$SRC" && -s "$SRC/README.md" && -s "$SRC/VERSION" && -s "$SRC/backup_engine/engine.py" && -s "$SRC/upstream_ui/web_panel.py" && -s "$SRC/upstream_ui/idont_bot.py" && -s "$SRC/pg_backup.py" && -s "$SRC/install.sh" ]] || {
  echo "Downloaded commit does not contain the expected ITPanel-Backup source tree" >&2; exit 1;
}
grep -q 'github.com/durwinam/ITPanel-Backup' "$SRC/README.md" || { echo "Canonical repository link missing from README" >&2; exit 1; }
[[ "$(tr -d '[:space:]' < "$SRC/VERSION")" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "Invalid VERSION file" >&2; exit 1; }

echo "[3/6] Validating downloaded source"
python3 -m py_compile "$SRC/pg_backup.py" "$SRC/upstream_ui/web_panel.py" "$SRC/upstream_ui/idont_bot.py" "$SRC/backup_engine/engine.py"
bash -n "$SRC/install.sh"
bash -n "$SRC/tools/update.sh"

STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$BACKUP_ROOT/${STAMP}"
echo "[4/6] Creating rollback copy"
for f in /usr/local/bin/itpanel-backup /usr/local/bin/itpanel-backup-web.py /usr/local/bin/itpanel-backup-bot.py; do
  [[ ! -e "$f" ]] || cp -a "$f" "$BACKUP_ROOT/${STAMP}/"
done
[[ ! -d /usr/local/lib/itpanel-backup/backup_engine ]] || cp -a /usr/local/lib/itpanel-backup/backup_engine "$BACKUP_ROOT/${STAMP}/"

# Keep mutable configuration, backup archives, account data and certificates untouched.
echo "[5/6] Installing the verified repository code"
install -m 700 "$SRC/pg_backup.py" /usr/local/bin/itpanel-backup.new
install -m 700 "$SRC/upstream_ui/web_panel.py" /usr/local/bin/itpanel-backup-web.py.new
install -m 700 "$SRC/upstream_ui/idont_bot.py" /usr/local/bin/itpanel-backup-bot.py.new
mkdir -p /usr/local/lib/itpanel-backup
rm -rf /usr/local/lib/itpanel-backup/backup_engine.new
cp -a "$SRC/backup_engine" /usr/local/lib/itpanel-backup/backup_engine.new
install -m 700 "$SRC/tools/update.sh" /usr/local/lib/itpanel-backup/update.sh.new
mv -f /usr/local/bin/itpanel-backup.new /usr/local/bin/itpanel-backup
mv -f /usr/local/bin/itpanel-backup-web.py.new /usr/local/bin/itpanel-backup-web.py
mv -f /usr/local/bin/itpanel-backup-bot.py.new /usr/local/bin/itpanel-backup-bot.py
rm -rf /usr/local/lib/itpanel-backup/backup_engine.old
[[ ! -d /usr/local/lib/itpanel-backup/backup_engine ]] || mv /usr/local/lib/itpanel-backup/backup_engine /usr/local/lib/itpanel-backup/backup_engine.old
mv /usr/local/lib/itpanel-backup/backup_engine.new /usr/local/lib/itpanel-backup/backup_engine
rm -f /usr/local/lib/itpanel-backup/update.sh
mv /usr/local/lib/itpanel-backup/update.sh.new /usr/local/lib/itpanel-backup/update.sh
chmod -R go-rwx /usr/local/lib/itpanel-backup

# Replace only the repository-controlled web assets; preserve local state/config.
if [[ -d "$SRC/upstream_ui/web/static" ]]; then
  mkdir -p /usr/local/share/itpanel-backup
  cp -a "$SRC/upstream_ui/web/static/." /usr/local/share/itpanel-backup/
fi

echo "[6/6] Restarting installed services"
systemctl daemon-reload
for service in itpanel-backup-web.service itpanel-backup-web-scheduler.service itpanel-backup-telegram-bot.service; do
  if systemctl list-unit-files "$service" --no-legend 2>/dev/null | grep -q "$service"; then
    systemctl restart "$service" || { echo "Failed to restart $service; previous files are in $BACKUP_ROOT/${STAMP}" >&2; exit 1; }
  fi
done
/usr/local/bin/itpanel-backup --version || true
echo "[+] ITPanel-Backup updated from ${REPO}@${COMMIT}"
echo "[+] Rollback snapshot: ${BACKUP_ROOT}/${STAMP}"
