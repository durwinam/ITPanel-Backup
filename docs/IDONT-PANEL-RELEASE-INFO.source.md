# IDONT PANEL 0.6.1 — Corrected release source

This release keeps the requested Panel version 0.6.1 and preserves the existing Panel source, API, database migrations, Node integration and service compatibility identifiers.

## Included corrections
- Versioned IDONT logo asset paths are used by the dashboard sidebar, login page, favicon and PWA manifest to avoid stale cached PasarGuard artwork.
- Dashboard title and four locale names/Developer credit use IDONT PANEL / آیدونت پنل and Durwinam.
- VIP TEMPLATE remains a separately selectable theme.
- Owner MYhost assignment UI is present; backend host-list/detail APIs now treat missing assignment rows as default-visible and only explicit Owner revocation hides a host. Subscription rendering also enforces assignment/enable state.
- Updater pins PASARGUARDPRO_IMAGE to idont/panel:<release-version> so an old .env image override cannot silently keep the PasarGuardPro 6.7.x image tag. Rollback restores the backed-up .env.

## Validation limits
ZIP integrity, locale JSON, Python syntax for changed backend modules, and Bash syntax checks are performed. Bun is not installed in this build environment, so a real Vite production build was not executed. Docker is unavailable, so no Docker image build or live migration/update test is claimed.


## IDONT PANEL 0.6.1 — navigation, VIP theme and CLI polish

- Updated the Community links: Discussion Group points to https://t.me/idontProjectGP and GitHub points to https://github.com/durwinam/IDONT-PANEL.
- Renamed the GitHub navigation label to GitHub in all supported locales.
- Reworked VIP TEMPLATE into a distinct midnight-amethyst-champagne theme with a coordinated light palette, ambient background motion, premium cards and controls, dedicated chart colors, and a matching loading screen.
- Added `idontpanel` as the canonical host CLI and `idont` as its short alias. Legacy `pasarguardpro` and `pasarguard` aliases are preserved when safe.
- The fast updater continues to stage changes, preserve the current panel while building, recreate only the Panel service, verify startup and roll back on failure. Dashboard compilation is reused only when its source fingerprint is unchanged and the previous bundle passes validation.
