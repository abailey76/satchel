# Changelog

## 0.9.1 (test build)

### Fixed
- **Mac: addon lists couldn't be refreshed, and updates and installs failed** ("Could not reach
  api.tukui.org"). The Mac app couldn't find the certificates needed to verify secure
  connections. Satchel now uses your operating system's own trusted certificates, through the
  `truststore` library.
- Certificate problems now say so clearly, and mention that work or school networks that inspect
  secure traffic can cause them.
- When refreshing the addon lists fails, the full message is shown instead of being cut off in the
  status bar.

### Added
- **Error log**: problems and key actions are recorded in `logs/satchel.log` in Satchel's data
  folder, with your username and home folder removed. Nothing is sent anywhere.
- **Error reports**: error messages have **Copy error report** and **Report on GitHub** buttons, and
  **Report a problem** in the sidebar shows exactly what a report contains before you copy or save
  it. The bug-report form has a new **Error report** box to paste it into.
- Unexpected errors in the window or in background tasks are caught, logged and explained instead
  of failing silently.
- `satchel check-connection` tests that each source can be reached securely, and
  `satchel report` prints an error report.
- The build workflow checks that each built app can verify secure connections before publishing.

## 0.9.0 (test build)

First test build: Tukui, WoWInterface and GitHub sources; install, update, roll back and remove;
WTF backups; identifying existing addons; a colour for each game version.
