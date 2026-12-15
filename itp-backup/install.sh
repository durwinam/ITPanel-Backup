#!/usr/bin/env bash
# ITP-Backup 1.2.4 — guided, idempotent installer for Debian/Ubuntu and RHEL-like VPSs.
set -Eeuo pipefail

REPO="durwinam/ITPanel-Backup"
INSTALL_DIR="/opt/itp-backup"
PACKAGE_DIR="${INSTALL_DIR}/itp_backup"
CONFIG_DIR="/etc/itp-backup"
CONFIG_FILE="${CONFIG_DIR}/config.json"
STATE_DIR="/var/lib/itp-backup"
BACKUP_DIR="/var/backups/itp-backup"
BIN="/usr/local/bin/itp-backup"
UNIT="/etc/systemd/system/itp-backup.service"
SERVICE="itp-backup"

C_RESET=''; C_RED=''; C_GREEN=''; C_YELLOW=''; C_BLUE=''; C_BOLD=''
if [[ -t 1 && -z "${NO_COLOR:-}" ]]; then
  C_RESET=$'\033[0m'; C_RED=$'\033[1;31m'; C_GREEN=$'\033[1;32m'
  C_YELLOW=$'\033[1;33m'; C_BLUE=$'\033[1;34m'; C_BOLD=$'\033[1m'
fi
log()  { printf '%s•%s %s\n' "$C_BLUE" "$C_RESET" "$*"; }
ok()   { printf '%s✔%s %s\n' "$C_GREEN" "$C_RESET" "$*"; }
warn() { printf '%s!%s %s\n' "$C_YELLOW" "$C_RESET" "$*"; }
die()  { printf '%s✖%s %s\n' "$C_RED" "$C_RESET" "$*" >&2; exit 1; }

cleanup() {
  [[ -n "${STAGE_DIR:-}" && -d "${STAGE_DIR}" ]] && rm -rf -- "${STAGE_DIR}"
}
trap cleanup EXIT

on_error() {
  local rc=$?
  printf '\n%sInstallation stopped at line %s (exit %s).%s\n' "$C_RED" "${BASH_LINENO[0]:-?}" "$rc" "$C_RESET" >&2
  printf 'The existing configuration was not intentionally removed. Check the message above and rerun install.sh.\n' >&2
  exit "$rc"
}
trap on_error ERR

[[ "$(id -u)" -eq 0 ]] || die "Run as root: curl ... | sudo bash (or sudo ./install.sh)"

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
if [[ ! -s "${SCRIPT_DIR}/src/itp_backup/cli.py" || ! -s "${SCRIPT_DIR}/pyproject.toml" ]]; then
  die "Incomplete source tree. Expected src/itp_backup/cli.py and pyproject.toml beside install.sh. Use quick-install.sh or download the complete repository."
fi

printf '\n%s\n' "${C_BLUE}╔══════════════════════════════════════════════════════════╗${C_RESET}"
printf '%s\n' "${C_BLUE}║                 ITP-BACKUP INSTALLER                     ║${C_RESET}"
printf '%s\n\n' "${C_BLUE}║       Guided setup • Safe upgrades • systemd             ║${C_RESET}"

# Install only OS-level prerequisites. The application itself uses Python's standard library.
if ! command -v python3 >/dev/null 2>&1; then
  log "Python 3 is missing; installing the system package..."
  if command -v apt-get >/dev/null 2>&1; then
    export DEBIAN_FRONTEND=noninteractive
    apt-get update
    apt-get install -y python3 ca-certificates curl
  elif command -v dnf >/dev/null 2>&1; then
    dnf install -y python3 ca-certificates curl
  elif command -v yum >/dev/null 2>&1; then
    yum install -y python3 ca-certificates curl
  else
    die "Python 3 is required. Install python3 and rerun this installer."
  fi
fi

PYTHON="$(command -v python3)"
"${PYTHON}" - <<'PYCHECK' || die "Python 3.8 or newer is required."
import sys
if sys.version_info < (3, 8):
    raise SystemExit(1)
print(f"Python {sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}")
PYCHECK

if [[ ! -d /run/systemd/system ]] || ! command -v systemctl >/dev/null 2>&1; then
  warn "systemd is not running. The CLI will install, but automatic scheduling cannot be enabled on this host."
  HAS_SYSTEMD=0
else
  HAS_SYSTEMD=1
fi

log "Preparing protected directories..."
install -d -m 0755 "${INSTALL_DIR}" "/usr/local/bin"
install -d -m 0700 "${CONFIG_DIR}" "${STATE_DIR}" "${BACKUP_DIR}"

# Stage first, then swap package directories. Preserve one rollback copy for upgrades.
STAGE_DIR="$(mktemp -d "${INSTALL_DIR}/.install.XXXXXX")"
install -d -m 0755 "${STAGE_DIR}/itp_backup"
cp -a "${SCRIPT_DIR}/src/itp_backup/." "${STAGE_DIR}/itp_backup/"
"${PYTHON}" -m compileall -q "${STAGE_DIR}/itp_backup" || die "Python source validation failed. Existing installation was not changed."

if [[ -d "${PACKAGE_DIR}" ]]; then
  OLD_DIR="${INSTALL_DIR}/itp_backup.previous"
  rm -rf -- "${OLD_DIR}"
  mv -- "${PACKAGE_DIR}" "${OLD_DIR}"
fi
if ! mv -- "${STAGE_DIR}/itp_backup" "${PACKAGE_DIR}"; then
  [[ -d "${INSTALL_DIR}/itp_backup.previous" ]] && mv "${INSTALL_DIR}/itp_backup.previous" "${PACKAGE_DIR}"
  die "Could not activate the new package. Previous package rollback attempted."
fi
rmdir "${STAGE_DIR}" 2>/dev/null || true
STAGE_DIR=""

cat > "${BIN}" <<EOF_LAUNCHER
#!/usr/bin/env bash
export PYTHONPATH='${INSTALL_DIR}'\${PYTHONPATH:+:\$PYTHONPATH}
exec '${PYTHON}' -m itp_backup "\$@"
EOF_LAUNCHER
chmod 0755 "${BIN}"

# Keep existing settings on upgrades. Only create a default config on first install.
if [[ ! -s "${CONFIG_FILE}" ]]; then
  log "Creating first-run configuration..."
  ITP_INSTALL_PYTHON="${PYTHON}" "${PYTHON}" - <<'PYCONFIG'
import json, os, sys
sys.path.insert(0, "/opt/itp-backup")
from itp_backup.constants import DEFAULTS
cfg = dict(DEFAULTS)
for key, paths in (
    ("app_dir", ("/opt/idontpanel", "/opt/pasarguardpro")),
    ("data_dir", ("/var/lib/idontpanel", "/var/lib/pasarguardpro")),
):
    cfg[key] = next((p for p in paths if os.path.isdir(p)), "")
p = "/etc/itp-backup/config.json"
with open(p, "w", encoding="utf-8") as f:
    json.dump(cfg, f, indent=2, ensure_ascii=False)
os.chmod(p, 0o600)
PYCONFIG
fi
chmod 0700 "${CONFIG_DIR}"
chmod 0600 "${CONFIG_FILE}"

# Interactive guided setup. Existing values are retained when Enter is pressed.
if [[ -t 0 && -t 1 ]]; then
  printf '\n%sGuided configuration%s\n' "$C_BOLD" "$C_RESET"
  printf 'Configure Telegram backup delivery now? [Y/n]: '
  read -r SETUP_NOW || SETUP_NOW="y"
  SETUP_NOW="${SETUP_NOW:-y}"
  if [[ "${SETUP_NOW}" =~ ^[Yy]$ ]]; then
    CURRENT_TOKEN="$("${PYTHON}" - <<'PYREAD'
import json
try: print(json.load(open('/etc/itp-backup/config.json')).get('bot_token',''))
except Exception: print('')
PYREAD
)"
    CURRENT_CHAT="$("${PYTHON}" - <<'PYREAD'
import json
try: print(json.load(open('/etc/itp-backup/config.json')).get('chat_id',''))
except Exception: print('')
PYREAD
)"
    CURRENT_THREAD="$("${PYTHON}" - <<'PYREAD'
import json
try: print(json.load(open('/etc/itp-backup/config.json')).get('thread_id',''))
except Exception: print('')
PYREAD
)"
    CURRENT_PROXY="$("${PYTHON}" - <<'PYREAD'
import json
try: print(json.load(open('/etc/itp-backup/config.json')).get('proxy',''))
except Exception: print('')
PYREAD
)"
    CURRENT_INTERVAL="$("${PYTHON}" - <<'PYREAD'
import json
try:
 d=json.load(open('/etc/itp-backup/config.json')); print(d.get('interval_minutes',60))
except Exception: print('60')
PYREAD
)"
    CURRENT_KEEP="$("${PYTHON}" - <<'PYREAD'
import json
try: print(json.load(open('/etc/itp-backup/config.json')).get('keep_local',5))
except Exception: print('5')
PYREAD
)"
    CURRENT_APP="$("${PYTHON}" - <<'PYREAD'
import json
try: print(json.load(open('/etc/itp-backup/config.json')).get('app_dir',''))
except Exception: print('')
PYREAD
)"
    CURRENT_DATA="$("${PYTHON}" - <<'PYREAD'
import json
try: print(json.load(open('/etc/itp-backup/config.json')).get('data_dir',''))
except Exception: print('')
PYREAD
)"

    printf 'Telegram Bot Token (input hidden; Enter keeps current): '
    read -r -s NEW_TOKEN || NEW_TOKEN=""
    printf '\n'
    [[ -n "${NEW_TOKEN}" ]] || NEW_TOKEN="${CURRENT_TOKEN}"
    printf 'Telegram group/chat ID [%s]: ' "${CURRENT_CHAT}"
    read -r NEW_CHAT || NEW_CHAT=""
    NEW_CHAT="${NEW_CHAT:-${CURRENT_CHAT}}"
    printf 'Topic/thread ID (optional) [%s]: ' "${CURRENT_THREAD}"
    read -r NEW_THREAD || NEW_THREAD=""
    NEW_THREAD="${NEW_THREAD:-${CURRENT_THREAD}}"
    printf 'Telegram proxy URL (optional) [%s]: ' "${CURRENT_PROXY}"
    read -r NEW_PROXY || NEW_PROXY=""
    NEW_PROXY="${NEW_PROXY:-${CURRENT_PROXY}}"
    printf 'Backup interval (e.g. 30m, 1h, 6h, 1d) [${CURRENT_INTERVAL} minutes]: '
    read -r NEW_INTERVAL || NEW_INTERVAL=""
    NEW_INTERVAL="${NEW_INTERVAL:-${CURRENT_INTERVAL}}"
    printf 'Number of local backups to keep [%s]: ' "${CURRENT_KEEP}"
    read -r NEW_KEEP || NEW_KEEP=""
    NEW_KEEP="${NEW_KEEP:-${CURRENT_KEEP}}"
    printf 'Panel directory [%s]: ' "${CURRENT_APP}"
    read -r NEW_APP || NEW_APP=""
    NEW_APP="${NEW_APP:-${CURRENT_APP}}"
    printf 'Panel data directory [%s]: ' "${CURRENT_DATA}"
    read -r NEW_DATA || NEW_DATA=""
    NEW_DATA="${NEW_DATA:-${CURRENT_DATA}}"

    export ITP_BOT_TOKEN="${NEW_TOKEN}" ITP_CHAT_ID="${NEW_CHAT}" ITP_THREAD_ID="${NEW_THREAD}"
    export ITP_PROXY="${NEW_PROXY}" ITP_INTERVAL="${NEW_INTERVAL}" ITP_KEEP="${NEW_KEEP}"
    export ITP_APP_DIR="${NEW_APP}" ITP_DATA_DIR="${NEW_DATA}"
    "${PYTHON}" - <<'PYWRITE'
import json, os, re
p = "/etc/itp-backup/config.json"
with open(p, encoding="utf-8") as f: cfg = json.load(f)
cfg.update({
    "bot_token": os.environ.get("ITP_BOT_TOKEN", ""),
    "chat_id": os.environ.get("ITP_CHAT_ID", "").strip(),
    "thread_id": os.environ.get("ITP_THREAD_ID", "").strip(),
    "proxy": os.environ.get("ITP_PROXY", "").strip(),
    "app_dir": os.environ.get("ITP_APP_DIR", "").strip(),
    "data_dir": os.environ.get("ITP_DATA_DIR", "").strip(),
})
interval = os.environ.get("ITP_INTERVAL", "60").strip().lower()
m = re.fullmatch(r"(\d+)\s*([mhd]?)", interval)
if not m: raise SystemExit("Invalid interval. Use 30m, 1h, 6h, 1d or minutes.")
minutes = int(m.group(1)) * {"":1,"m":1,"h":60,"d":1440}[m.group(2)]
if minutes < 1: raise SystemExit("Backup interval must be at least one minute.")
keep = int(os.environ.get("ITP_KEEP", "5"))
if keep < 1: raise SystemExit("Keep count must be at least 1.")
cfg["interval_minutes"] = minutes
cfg["keep_local"] = keep
with open(p, "w", encoding="utf-8") as f: json.dump(cfg, f, indent=2, ensure_ascii=False)
os.chmod(p, 0o600)
PYWRITE
    unset ITP_BOT_TOKEN ITP_CHAT_ID ITP_THREAD_ID ITP_PROXY ITP_INTERVAL ITP_KEEP ITP_APP_DIR ITP_DATA_DIR
    ok "Configuration saved with restricted permissions."
  else
    warn "Telegram configuration skipped. You can run: itp-backup setup"
  fi
else
  warn "Non-interactive install detected; existing config preserved or defaults created. Run 'itp-backup setup' to configure Telegram."
fi

# Validate Telegram reachability before scheduling, and optionally run the first backup.
TELEGRAM_READY="$("${PYTHON}" - <<'PYREADY'
import json
try:
    cfg=json.load(open('/etc/itp-backup/config.json'))
    print('yes' if cfg.get('bot_token') and cfg.get('chat_id') else 'no')
except Exception:
    print('no')
PYREADY
)"
if [[ "${TELEGRAM_READY}" == "yes" && -t 0 && -t 1 ]]; then
  printf '\nRun Telegram connection diagnostics now? [Y/n]: '
  read -r RUN_TEST || RUN_TEST="y"
  RUN_TEST="${RUN_TEST:-y}"
  if [[ "${RUN_TEST}" =~ ^[Yy]$ ]]; then
    if "${BIN}" test; then
      printf 'Create and send the first backup now? [y/N]: '
      read -r RUN_FIRST_BACKUP || RUN_FIRST_BACKUP="n"
      if [[ "${RUN_FIRST_BACKUP}" =~ ^[Yy]$ ]]; then
        "${BIN}" backup || warn "The first backup did not complete. Review the error above; the installer itself is still installed."
      fi
    else
      warn "Telegram diagnostics failed. Check bot permissions, chat ID, DNS or proxy with 'itp-backup setup' and 'itp-backup test'."
    fi
  fi
fi

# Install and start the systemd scheduler during the same install, when available.
if [[ "${HAS_SYSTEMD}" -eq 1 ]]; then
  log "Installing the systemd scheduler..."
  cat > "${UNIT}" <<EOF_UNIT
[Unit]
Description=ITP-Backup scheduled backup service
Documentation=https://github.com/${REPO}
Wants=network-online.target
After=network-online.target docker.service

[Service]
Type=simple
User=root
Group=root
Environment=PYTHONPATH=${INSTALL_DIR}
Environment=PYTHONUNBUFFERED=1
ExecStart=${PYTHON} -m itp_backup daemon
Restart=on-failure
RestartSec=15
TimeoutStopSec=30
UMask=0077

[Install]
WantedBy=multi-user.target
EOF_UNIT
  chmod 0644 "${UNIT}"
  systemctl daemon-reload
  if [[ "${TELEGRAM_READY}" == "yes" ]]; then
    systemctl enable --now "${SERVICE}.service"
    ok "Scheduler enabled and started."
  else
    systemctl disable --now "${SERVICE}.service" >/dev/null 2>&1 || true
    warn "Scheduler unit installed but not started: Telegram is not configured yet. Run 'itp-backup setup', then 'systemctl enable --now itp-backup'."
  fi
else
  warn "Scheduler not enabled because systemd is unavailable."
fi

printf '\n%sFinal verification%s\n' "$C_BOLD" "$C_RESET"
"${BIN}" --version
if [[ -x "${BIN}" ]]; then ok "CLI installed: ${BIN}"; else die "CLI launcher missing."; fi
if [[ "${HAS_SYSTEMD}" -eq 1 ]]; then
  if systemctl is-active --quiet "${SERVICE}.service"; then ok "Service is active."; else warn "Service is installed but not active; inspect: journalctl -u ${SERVICE} -n 80 --no-pager"; fi
fi

printf '\n%sInstallation completed.%s\n' "$C_GREEN" "$C_RESET"
printf '  CLI:       itp-backup\n'
printf '  Status:    itp-backup status\n'
printf '  Test:      itp-backup test\n'
printf '  Backup:    itp-backup backup\n'
printf '  Logs:      journalctl -u %s -f\n' "${SERVICE}"
printf '  Config:    %s (permissions 0600)\n' "${CONFIG_FILE}"
printf '  Backups:   %s\n\n' "${BACKUP_DIR}"
printf 'Quick install source: https://github.com/%s\n' "${REPO}"
