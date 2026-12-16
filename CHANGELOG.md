# Changelog

## 0.9.3 (test build)

### Fixed
- **Identify unmanaged could pick a years-old upload over a current copy.** WoWInterface entries
  that list no game versions and haven't been updated in a year are now treated as outdated, the
  same as in search. For example, AlreadyKnown now matches its current GitHub copy instead of a
  2012 WoWInterface upload.
- **A rejected match no longer blocks a better one.** When one source only has an outdated copy,
  the other sources are still tried for the same folders.
- **Different numbering schemes can't look like an update.** A "higher" version number published
  well before the installed copy (for example 121210 against 359) isn't offered.
- **The Identify unmanaged list now scrolls with the trackpad or mouse wheel,** and the dialog is
  taller, so addons further down are easy to reach.

### Changed
- Identify unmanaged now accounts for every addon, in three sections: **Can be managed**,
  **Only outdated copies found** (with the reason, under the addon's installed name), and
  **Not on Tukui, WoWInterface or GitHub**. `satchel identify` prints the same.

## 0.9.2 (test build)

### Fixed
- **Never offers an older version as an update.** Satchel used to treat any different version as
  an update, so an addon matched to an out-of-date copy on a source (for example RareScanner,
  whose WoWInterface page hasn't changed since 2022) could have been "updated" to that old copy.
  Versions are now compared properly, with release dates as the tie-breaker.
- **Identify unmanaged no longer suggests outdated matches.** A source's copy that doesn't support
  the current game version, or is older than what's installed, is left out, and the dialog
  explains why ("Left unmanaged"). Usable matches are preferred when several fit.
- **Update checks say what they actually checked.** "Everything is up to date" became, for
  example, "All 12 managed addons are up to date". When some addons aren't managed by Satchel, a
  notice says they weren't checked and links to Identify unmanaged, and those rows show
  "Not managed, not checked".
- Addons with several folders (Enhance QoL has 20) are counted as one addon in these messages.

### Changed
- The Identify unmanaged dialog matches the rest of the app's design and lists long folder sets
  briefly ("EnhanceQoL and 19 more folders").
- `satchel update` and `satchel identify` on the command line report the same things.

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
