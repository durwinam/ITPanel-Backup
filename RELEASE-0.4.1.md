# ITPanel-Backup v0.4.0

## Reliability and completeness update

- PostgreSQL/TimescaleDB dump supports host client first, then an active database container resolved from the deployed IDONT Compose project.
- PostgreSQL global roles/tablespaces are exported separately; inability to export globals is a hard backup failure.
- MySQL/MariaDB dumps now include database DDL, routines, triggers, events and binary-safe values.
- The active Compose definition, resolved Compose configuration, override files and backup-tool config are captured inside the encrypted artifact.
- Remote Node collection requires all three IDONT instance roots and its systemd unit; no silent omission of required paths.
- Manifest and health report are regenerated after archive verification and included in the final encrypted archive.
- Version identifiers aligned to 0.4.0.

## Explicit limitations

- This release does not perform in-place restore. A successful backup is not a substitute for a restore drill.
- Host firewall, kernel runtime state, active connections, external DNS and provider-side resources are not restorable from this artifact.
- PostgreSQL global export requires sufficient database privileges; the backup is marked incomplete if unavailable.
- No live production VPS, real Docker database, remote Node, or full restore drill was available in this build environment.


## 0.4.1 — GitHub repository installation

- Canonicalized installation and update instructions to `https://github.com/durwinam/ITPanel-Backup`.
- Added direct ZIP install and Git clone methods to README.
- Installer now rejects incomplete source packages before system installation.
- Hardened GitHub bootstrap ZIP extraction against path traversal.
- Updater verifies README repository identity and semantic VERSION before replacing installed files.
