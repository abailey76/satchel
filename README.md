# Satchel: a private World of Warcraft addon manager

Satchel installs, updates and removes WoW addons from **Tukui** (ElvUI, Tukui and related
addons), **WoWInterface** and **GitHub releases**. It has no ads, no telemetry and no account. It
runs on its own, with no background service and no launcher, on Windows and macOS.

**Download the latest test build from [Releases](https://github.com/abailey76/satchel/releases).**
Then read [TESTING.md](TESTING.md) for how to open it and what to try.

## Features

- **Finds your games.** Retail, Classic (progression), Classic Era, Anniversary and WoW Forever,
  plus PTR and beta folders, are found automatically, or you can add a folder yourself. Titan
  Reforged addons are recognised too, but its game folder may need to be added by hand.
- **A colour for each game.** Retail is blue, Classic crimson, Classic Era violet, Anniversary sea
  blue, WoW Forever magenta and Titan Reforged slate. The colour appears in the game list, across
  the top of the window, next to page titles and in addon details.
- **Installed view.** Every addon folder with its version, source and author, plus warnings for
  missing dependencies and missing folders.
- **Identify unmanaged addons.** Matches addons you installed by hand, or with another manager, to
  Tukui, WoWInterface or GitHub, using folder names, the `X-WoWI-ID` field in TOC files and GitHub
  repos named like the folder. You confirm each match; nothing is reinstalled. The dialog accounts
  for every addon: ones it can manage, ones where the sources only have outdated copies (with the
  reason), and ones none of the sources have.
- **Updates.** Check, update all, or update only the ones you pick. Only newer versions are offered,
  never older ones. **Pin** an addon to keep it on its current version.
- **Only managed addons are checked.** Satchel checks addons it installed or took over with
  Identify unmanaged. Others show "Not managed, not checked", and a notice after each update check
  says how many there are. If you also use another addon manager, let only one of them manage
  each addon.
- **Roll back.** The replaced copy of an addon is kept, so a bad update can be undone in one click.
- **WTF backups.** Your settings, keybinds and macros are backed up before every update, and
  whenever you like. Restoring renames the current folder instead of deleting it.
- **Local search.** Each source's addon list is downloaded and searched on your computer, so search
  terms never leave it. Outdated addons are hidden unless you tick "Show outdated".
- **GitHub releases.** Search about 2,900 WoW addon repos from a community-maintained list, or paste
  any `github.com/owner/repo` link. If a release includes a `release.json` (made by the BigWigs
  packager), Satchel uses it to pick the right zip for your game version.
- **Safety checks.** Downloads are verified against the MD5 (WoWInterface) or SHA-256 (GitHub)
  checksum the source publishes. Archives are checked for path tricks and symlinks before
  anything is written, and an addon can't overwrite folders that belong to another addon.
- **Error log and reports.** Problems are recorded in a small local log, with your username and
  home folder removed. Error messages have **Copy error report** and **Report on GitHub** buttons,
  and **Report a problem** in the sidebar shows exactly what a report contains. Nothing is sent
  automatically.
- **Privacy & network page.** Lists every request made this session. There's also an offline mode.
- **Portable mode.** Create a folder named `satchel-data` next to the app, and Satchel keeps all its
  files there.
- **Command line.** `list`, `search`, `install`, `update`, `remove`, `identify`, `backup`,
  `installs`, `check-connection` and `report`. See [Command line](#command-line).

## Getting help

If something goes wrong, use **Copy error report** in the error message, or **Report a problem** at
the bottom of the sidebar, then open a [bug report](https://github.com/abailey76/satchel/issues/new?template=bug_report.yml)
and paste it into the **Error report** box.

If Satchel can't reach a source, run the connection check. It tests one address per source and
says what failed:

- macOS: `/Applications/Satchel.app/Contents/MacOS/Satchel check-connection`
- From source: `python -m satchel check-connection`

## Run it from source

You need Python 3.10 or newer, with Tk. On macOS, use the installer from python.org, which
includes a working Tk.

```
pip install truststore         # recommended: use your system's certificates for HTTPS
python -m satchel              # opens the window
python -m satchel update       # command-line use
```

`truststore` (MIT-licensed, also used by pip) is Satchel's only dependency. It makes secure
connections trust the same certificates as your operating system. Without it, Satchel falls back
to Python's own certificate settings, which on many Macs are missing. The built apps include it.

## Command line

```
satchel list                      show installed addons
satchel search <words>            search the downloaded addon lists
satchel install <url|source:id>   install an addon (for GitHub, owner/repo works too)
satchel update [--yes]            check for and apply updates
satchel remove <name>             remove an addon
satchel identify [--adopt]        match unmanaged folders to addons
satchel backup                    back up the WTF folder
satchel installs                  list detected WoW installations
satchel check-connection          test that each source can be reached securely
satchel report                    print an error report for a bug report
```

Add `--wow <path>` to choose a game folder, `--offline` to block network access, or `--netlog`
to print every request at the end. The Windows app has no console, so run these from source on
Windows.

## Build a standalone app

Each build script has to run on its own operating system. PyInstaller can't build a Windows app
on a Mac, or the reverse.

- **Windows**: `packaging\build_windows.bat` → `dist\Satchel.exe` (a single file)
- **macOS**: `sh packaging/build_macos.sh` → `dist/Satchel.app`

## Publish a test build

The workflow in `.github/workflows/build.yml` builds both apps on GitHub's machines and publishes
them as a **pre-release**, so you don't need a Windows PC and a Mac yourself.

1. Set the same version in `satchel/__init__.py` and `pyproject.toml`, for example `0.9.2`.
2. Commit and push, then tag and push the tag: `git tag v0.9.2 && git push origin v0.9.2`
3. After a few minutes the release appears under **Releases**, marked "Pre-release", with
   `Satchel-windows-x64.exe`, `Satchel-macos-arm64.zip` and `SHA256SUMS.txt`.

Before publishing, the workflow:

- runs the tests;
- stops if the tag doesn't match the version in the code;
- runs each built app's connection check with Python's usual certificate locations pointed at
  nothing, so a build that can't verify secure connections never ships. (A source being down
  doesn't fail the build.)

Running the workflow by hand from the Actions tab builds the apps without publishing anything.
The Mac build is made on Apple silicon, so it runs on M1 and later Macs, not on Intel Macs.

## Opening the unsigned apps

The builds aren't code-signed yet, so both systems warn the first time. You only do this once.

- **Windows**: SmartScreen says "Windows protected your PC". Click **More info**, then
  **Run anyway**. Some antivirus programs flag new, unsigned single-file apps by mistake; you can
  check your download against `SHA256SUMS.txt`.
- **macOS 15 (Sequoia) and later**: right-clicking and choosing Open no longer gets past the
  warning. Instead:
  1. Unzip the download and move `Satchel.app` to Applications.
  2. Double-click it. When macOS says it can't verify the app, click **Done** (not Move to Trash).
  3. Open **System Settings → Privacy & Security**, scroll down to **Security**, and click
     **Open Anyway** next to the message about Satchel.
  4. Confirm with **Open Anyway** and your password.
- **macOS 14 (Sonoma) and earlier**: right-click (or Control-click) `Satchel.app`, choose
  **Open**, then click **Open** in the dialog.

Removing these warnings for good needs code signing. For Windows, SignPath Foundation signs
open-source projects for free once they have a first release. For macOS, Apple notarization
needs a paid Apple Developer membership.

## About the GitHub source

- **The catalogue** is [layday/github-wow-addon-catalogue](https://github.com/layday/github-wow-addon-catalogue),
  a list regenerated daily and also used by instawow. It's downloaded once and searched locally.
- **GitHub limits checks.** Without an account, GitHub allows 60 API requests an hour per IP
  address. Satchel uses one request per GitHub addon when checking for updates and remembers each
  answer's ETag; an unchanged release comes back as "304 Not Modified", which GitHub doesn't
  count against the limit. If you do hit it, Satchel says when it resets and still checks your
  other sources.
- **Nobody reviews GitHub releases.** Satchel shows a one-time reminder before your first GitHub
  install.
- **Pre-releases and drafts are skipped.** Satchel uses each repo's latest full release.
- **Freshness is judged by date.** The catalogue doesn't list game versions, so a GitHub entry not
  updated in a year counts as outdated.

## Why CurseForge and Wago aren't supported

CurseForge only allows API access with a key that Overwolf issues after an application review,
and that key can't be shared, so an open-source app can't ship with one. CurseForge's download
server now requires the key too. Satchel leaves CurseForge out rather than work around those
terms. Wago Addons was left out of this version on purpose. Many authors also publish to
WoWInterface or GitHub, so a lot of popular addons are still available.

## Known limitations

- **Many big-name addons are stale on WoWInterface.** Details!, Bagnon, Postal and Questie have
  WoWInterface pages untouched since 2019–2021, because their authors moved to CurseForge, Wago or
  GitHub. Satchel hides these by default. Questie, BigWigs and DBM are available from the GitHub
  source; Details! isn't in the GitHub catalogue. Many addons are current on WoWInterface,
  including TomTom, Bartender4, Pawn and HealBot.
- **WoWInterface is mostly for Retail.** Its API serves an addon's main file, usually the Retail
  one. Satchel warns before installing from WoWInterface into a Classic install.
- **No dependency information.** None of the sources publish it. Satchel warns when a required
  dependency is missing but doesn't install it for you.
- **Some addons are only on CurseForge.** RareScanner, for example, hasn't been updated on
  WoWInterface since 2022 and isn't on GitHub. Satchel leaves addons like this unmanaged, so keep
  updating them with the app you installed them with.
- **How newer is decided.** Satchel compares the numbers in version strings (13.30.2 is newer than
  13.30.0). When the numbers match or can't be read, release dates decide.
- **No self-update.** Download new releases yourself, which keeps any phone-home code out of the app.
- **API formats were checked against the live services on 2026-12-13.** Samples of the real
  responses are in `tests/fixtures`, so a change to a source's API shows up as a failing test.

## Where files live

- Windows: `%APPDATA%\Satchel`
- macOS: `~/Library/Application Support/Satchel`

That folder holds `settings.json`, `state.json` (which addons are managed), `cache/` (addon lists),
`backups/` and `logs/` (the error log). Delete it to reset Satchel; your addons and WTF folder
aren't affected.

See [PRIVACY.md](PRIVACY.md) for exactly what goes over the network and what's stored.
