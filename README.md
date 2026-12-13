# Satchel: a private World of Warcraft addon manager

Satchel installs, updates and removes WoW addons from **Tukui** (ElvUI, Tukui and related
addons), **WoWInterface** and **GitHub releases**. It has no ads, no telemetry and no account, and it runs on its own
with no background service and no launcher. It works on Windows and macOS.

## Features

- **Finds your installs automatically**: Retail, Classic Era, Anniversary, Classic (progression)
  and WoW Forever, plus the PTR and beta folders. You can also add a folder yourself.
  Titan Reforged addons are recognised too, but its game folder may need to be added by hand.
  Each game version has its own colour: Retail is blue, Classic (progression) crimson, Classic Era
  violet, Anniversary sea blue, WoW Forever magenta and Titan Reforged slate. The colour appears
  in the game list, across the top of the window, next to the page title and in addon details.
- **Installed view**: lists every addon folder with its version and author. It flags missing
  required dependencies and missing folders.
- **Identify unmanaged addons**: matches addons you installed by hand (or with another manager)
  to Tukui, WoWInterface or GitHub. It uses the folder names, the `X-WoWI-ID` field in the TOC,
  and GitHub repos named like the folder. You confirm each match, then Satchel manages the addon
  without reinstalling anything.
- **Updates**: check, update all, or update only the ones you select. You can **pin** an addon so
  it never gets an update.
- **Roll back**: the replaced copy of an addon is kept, so a bad update can be undone in one
  click. The restored version is pinned.
- **WTF backups**: your settings, keybinds and macros are backed up before every update, and you
  can back them up whenever you like. Restoring renames the current folder instead of deleting it.
- **Local search**: Satchel downloads each source's addon list and searches it on your computer.
- **Hides outdated addons**: an addon only counts as compatible if it lists the game version
  that's live now. Satchel works out which version that is from the list itself. Tick "Show
  outdated" to see everything.
- **GitHub releases**: search about 2,900 WoW addon repos using a community-maintained list, or
  paste any `github.com/owner/repo` link. If a release has a `release.json` (made by the BigWigs
  packager), Satchel uses it to pick the right zip for your game version. Otherwise it goes by the
  filenames.
- **Safety checks**: WoWInterface downloads are checked against their MD5 checksum, and GitHub
  downloads against the SHA-256 that GitHub publishes. Archives are
  checked for path-traversal tricks and symlinks. An addon can't overwrite folders that belong
  to another addon.
- **Privacy & network tab**: lists every request the app has made this session. There's also an
  offline mode.
- **Portable mode**: create a folder named `satchel-data` next to the executable, and Satchel keeps
  all its files there.
- **Command line**: `python -m satchel list | search | install | update | remove | identify | backup`.

## Run it from source

You need Python 3.10 or newer. Satchel uses only the standard library, so there's nothing to
`pip install`.

```
python -m satchel            # opens the window
python -m satchel update     # command-line use
```

On macOS, use the Python installer from python.org, because it includes a working Tk.

## Build a standalone app

Each build script has to run on its own operating system. PyInstaller can't build a Windows exe
on a Mac, or the reverse.

- **Windows**: `packaging\build_windows.bat` → `dist\Satchel.exe` (a single file)
- **macOS**: `sh packaging/build_macos.sh` → `dist/Satchel.app`

## Publish a test build

The workflow in `.github/workflows/build.yml` builds both apps on GitHub's machines and publishes
them as a **pre-release**, so you don't need a Windows PC and a Mac yourself.

1. Set the same version in `satchel/__init__.py` and `pyproject.toml`, for example `0.9.1`.
2. Commit, then tag and push: `git tag v0.9.1 && git push origin v0.9.1`
3. After a few minutes the release appears under **Releases**, marked "Pre-release". It contains
   `Satchel-windows-x64.exe`, `Satchel-macos-arm64.zip` and `SHA256SUMS.txt`.

The workflow runs the tests first, and stops if the tag doesn't match the version in the code.
Running it by hand from the Actions tab builds the apps without publishing anything.

The Mac build is made on GitHub's Apple silicon machines, so it runs on M1 and later Macs, not
on Intel Macs.

## Opening the unsigned apps

The builds aren't code-signed yet, so both systems warn the first time. You only need to do
this once.

- **Windows**: SmartScreen says "Windows protected your PC". Click **More info**, then
  **Run anyway**. Some antivirus programs flag new, unsigned single-file apps like this one by
  mistake. You can check your download against `SHA256SUMS.txt` from the release.
- **macOS 15 (Sequoia) and later**: right-clicking the app and choosing Open no longer gets past
  the warning. Instead:
  1. Unzip the download and move `Satchel.app` to Applications.
  2. Double-click it. macOS says it can't verify the app. Click **Done** (not Move to Trash).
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
  a list regenerated daily, also used by instawow. It's downloaded once and searched on your computer.
- **GitHub limits checks.** Without an account, GitHub allows 60 API requests an hour per IP
  address. Satchel uses one request per GitHub addon when checking for updates, and remembers
  each answer's ETag. A release that hasn't changed comes back as "304 Not Modified", which
  GitHub doesn't count against the limit. If you do hit the limit, Satchel tells you when it
  resets, and your other sources are still checked.
- **Nobody reviews GitHub releases.** Satchel shows a one-time reminder before your first GitHub
  install.
- **Pre-releases and drafts are skipped.** Satchel always uses the repo's latest full release.
- **Freshness is judged by date.** The catalogue doesn't list game versions, so a GitHub entry
  that hasn't been updated in a year counts as outdated and is hidden unless you tick
  "Show outdated".

## Why CurseForge and Wago aren't supported

CurseForge only allows API access with a key that Overwolf issues after an application review.
That key can't be shared, so an open-source app can't ship with one. CurseForge's CDN also now
requires the key for downloads. Satchel leaves CurseForge out rather than work around those
terms. Wago Addons was left out of this version on purpose. Many authors publish to WoWInterface
as well as CurseForge, using the BigWigs packager, so a lot of popular addons are still
available.

## Known limitations

- **Many big-name addons are stale on WoWInterface.** Details!, Bagnon, Postal and Questie have
  WoWInterface pages that haven't been updated since 2019–2021. Their authors now publish on
  CurseForge, Wago or GitHub. Satchel hides these by default. Some, like Questie, BigWigs and DBM,
  are available from the GitHub source instead. Others, like Details!, aren't in the GitHub
  catalogue at all. Plenty of addons are current on
  WoWInterface, including TomTom, Bartender4, Pawn and HealBot. Even so, check before you rely on
  it for a particular addon.
- **WoWInterface is mostly for Retail.** Its API always serves an addon's main file, which is
  usually the Retail one. Satchel warns you before installing from WoWInterface into a Classic
  install.
- **Neither source publishes dependency information.** Satchel shows a warning when a required
  dependency is missing, but it doesn't install the dependency for you.
- **The API formats were checked against the live services on 2026-12-13.** Samples of the real
  responses are saved in `tests/fixtures`, so a change to either API would show up as a failing
  test.
- **Update detection compares version strings.** Any difference counts as an update.
- **Satchel can't update itself.** Download new releases yourself. That keeps the app from having
  any phone-home code.

## Where files live

- Windows: `%APPDATA%\Satchel`
- macOS: `~/Library/Application Support/Satchel`

That folder holds `settings.json`, `state.json` (which addons are managed), `cache/` (the addon
lists) and `backups/`. Delete the folder to reset everything.

See [PRIVACY.md](PRIVACY.md) for exactly what goes over the network.
