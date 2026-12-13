# Testing Satchel

Thanks for trying Satchel. This is a test build, so expect rough edges. Your reports are what
make it better.

## Before you start

- **Close World of Warcraft** while Satchel installs, updates or removes addons.
- **Keep a safety copy.** Satchel backs up your WTF folder (addon settings, keybinds, macros)
  before every update and keeps old copies of addons it replaces. For a test build, also copy your
  `Interface/AddOns` and `WTF` folders somewhere safe yourself.
- **Check your download (optional).** Each release includes `SHA256SUMS.txt`. Compare it with
  `certutil -hashfile Satchel-windows-x64.exe SHA256` on Windows, or
  `shasum -a 256 Satchel-macos-arm64.zip` on a Mac.

## Install

- **Windows 10 or 11**: download `Satchel-windows-x64.exe` and run it. No installation is needed.
  When SmartScreen warns, click **More info**, then **Run anyway**.
- **Mac with Apple silicon (M1 or later)**: download `Satchel-macos-arm64.zip`, unzip it and move
  `Satchel.app` to Applications. Intel Macs aren't supported by this build.
  - **macOS 15 (Sequoia) or later**: double-click the app and click **Done** when macOS says it
    can't verify it. Then open **System Settings → Privacy & Security**, scroll to **Security**,
    click **Open Anyway** next to Satchel, and confirm.
  - **macOS 14 or earlier**: right-click the app, choose **Open**, then click **Open**.

## What to try

Spend as long as you like. Even one item is useful.

1. **Finding your game.** Does Satchel find your WoW install on its own? Is each game version
   (Retail, Classic, Classic Era, Anniversary, WoW Forever) labelled correctly?
2. **Your existing addons.** On Installed, click **Identify unmanaged**. Are the suggested matches
   right? Anything matched to the wrong addon?
3. **Updates.** Click **Check for updates**, then **Update all**. Start the game afterwards: do your
   addons load, and are your settings intact?
4. **Installing.** On Get addons, search for something you use and install it. Try one addon from
   each source (Tukui, WoWInterface, GitHub) if you can.
5. **Undoing.** Try **Roll back** on an addon you updated, and **Remove** on one you don't need.
6. **Backups.** On Backups, click **Back up now**, then try **Restore selected**. Your current WTF
   folder is renamed, not deleted.
7. **Privacy.** Open **Privacy & network**. Does every request listed there make sense for what you
   did?

Note anything confusing too, not just things that break.

## Reporting a problem

Open the repository's **Issues** tab, click **New issue** and choose **Bug report**. The form asks
for the details that help most.

- **Remove personal details** before posting. File paths can contain your computer username, for
  example `C:\Users\YourName\...`.
- The **Privacy & network** log only lists addon-site addresses, so it's safe to paste, and it
  often explains the problem.
- If Satchel shows an error message, copy its exact wording.

Where Satchel keeps its own files, if you need to reset it:

- Windows: `%APPDATA%\Satchel`
- macOS: `~/Library/Application Support/Satchel`

Deleting that folder resets Satchel. It doesn't touch your addons or your WTF folder.
