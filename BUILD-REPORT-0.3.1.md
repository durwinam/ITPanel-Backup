# Build Report — ITPanel-Backup 0.3.1

## Changes
- Fixed IDONT PANEL false-offline detection by checking the Docker container's bundled `/code/healthcheck.sh`, the exact script configured in the official IDONT compose source.
- Added local `/health` fallback using active container environment, HTTP/HTTPS certificate selection, Unix socket support and secondary subscription listener checking.
- Public subscription-domain values no longer choose the health-check transport or target.
- Dashboard status now includes diagnostic detail and probe source.
- Removed silent fallback to `/opt/pasarguardpro` from the IDONT backup engine.
- Added a repository-pinned updater. It resolves `main` to an exact GitHub commit SHA, downloads that commit from the canonical repository, validates files and syntax, preserves local configuration/data, creates rollback copies, then restarts services.
- README now includes repository/download/install/update links.

## Tests
- Python compileall: passed.
- Bash syntax for installer and updater: passed.
- Automated tests: 10 passed, including domain-versus-local-health regression, official Docker healthcheck invocation, stopped container, and startup grace-period handling.
- Live IDONT Docker and remote-node tests: not available in this build environment.

## Publication
This package is prepared locally. GitHub write operations were rejected by the connected GitHub integration with HTTP 403 `Resource not accessible by integration`; therefore this report does not claim that the changes have been pushed to `durwinam/ITPanel-Backup`.
