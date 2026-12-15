#!/usr/bin/env bash
# Bootstrap ITP-Backup directly from the official GitHub repository.
set -Eeuo pipefail
REPO="durwinam/ITPanel-Backup"
API="https://api.github.com/repos/${REPO}/commits/main"
TMP="$(mktemp -d /tmp/itp-backup-quick.XXXXXX)"
trap 'rm -rf "$TMP"' EXIT

if [[ "$(id -u)" -ne 0 ]]; then
  echo "Run as root: curl -fsSL https://raw.githubusercontent.com/${REPO}/main/itp-backup/quick-install.sh | sudo bash" >&2
  exit 1
fi

if ! command -v curl >/dev/null 2>&1; then
  if command -v apt-get >/dev/null 2>&1; then
    apt-get update && apt-get install -y curl ca-certificates
  else
    echo "curl is required; install curl and rerun." >&2
    exit 1
  fi
fi
if ! command -v python3 >/dev/null 2>&1; then
  if command -v apt-get >/dev/null 2>&1; then
    export DEBIAN_FRONTEND=noninteractive
    apt-get update && apt-get install -y python3 ca-certificates
  else
    echo "python3 is required; install python3 and rerun." >&2
    exit 1
  fi
fi

printf '[ITP-Backup] Resolving latest repository revision...\n'
curl --fail --silent --show-error --location --retry 3 --connect-timeout 15 \
  -H 'Accept: application/vnd.github+json' "$API" -o "$TMP/commit.json"
SHA="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["sha"])' "$TMP/commit.json")"
[[ "$SHA" =~ ^[0-9a-f]{40}$ ]] || { echo "Invalid GitHub commit identity." >&2; exit 1; }
printf '[ITP-Backup] Downloading source snapshot %s...\n' "$SHA"
curl --fail --silent --show-error --location --retry 3 --connect-timeout 15 \
  "https://codeload.github.com/${REPO}/tar.gz/${SHA}" -o "$TMP/source.tar.gz"

# Reject absolute paths and traversal entries before extraction.
if tar -tzf "$TMP/source.tar.gz" | grep -Eq '(^/|(^|/)\.\.(/|$))'; then
  echo "Unsafe path detected in repository archive; extraction aborted." >&2
  exit 1
fi
mkdir "$TMP/source"
tar -xzf "$TMP/source.tar.gz" -C "$TMP/source"
INSTALLER="$(find "$TMP/source" -type f -path '*/src/itp_backup/cli.py' -print -quit | sed 's#/src/itp_backup/cli.py$#/install.sh#')"
if [[ -z "$INSTALLER" || ! -s "$INSTALLER" ]]; then
  echo "The repository snapshot does not contain the ITP-Backup CLI package (src/itp_backup/cli.py)." >&2
  echo "Make sure the package has been published under itp-backup/ in ${REPO}." >&2
  exit 1
fi
bash "$INSTALLER" "$@"
