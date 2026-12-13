# Build report v0.3.0

- Reused the original supplied installer interaction sequence and Web Panel/Bot source as the UI baseline.
- Replaced backup core integration with an adapter to the IDONT engine.
- Updated state, service, and backup paths to ITPanel-Backup names.
- Adjusted archive discovery to encrypted ITPanel tar archives.
- Required full-health status before Telegram upload via the original UI's core call.

## Known blockers requiring next hardening pass
1. Original Web Panel contains PasarGuard-oriented API/Node statistics routines; these need a complete IDONT API/database adapter before those dashboard metrics can be trusted.
2. Installer's legacy CLI assumptions are not yet fully reconciled with the new adapter interface.
3. Original bot includes legacy command paths and must be integration-tested against the new archive engine.
4. Node include toggle and remote-node credential UX require a dedicated IDONT settings screen.
5. HTTPS/Certbot and Telegram interactions are not live-tested.

Do not treat this build as production-certified disaster recovery.
