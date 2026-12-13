# Privacy

Satchel collects nothing. There's no server to send data to, and the code contains no analytics,
automatic crash reporting, advertising, accounts or update pings.

## What goes over the network, and when

Satchel only connects when you ask it to: when you refresh the addon lists, check for updates or
install something. If you turn on **Check for updates on launch**, it also connects at startup.
All requests go through one file, `satchel/net.py`, which enforces these rules:

- **Allowlist**: requests may only go to `tukui.org`, `mmoui.com`, `wowinterface.com`,
  `github.com` and `githubusercontent.com` (and their subdomains). This is checked again after
  every redirect, and only HTTPS is allowed. A source that's turned off in Settings is never
  contacted.
- **No identifiers**: no cookies, tokens, or device or user IDs. The User-Agent is
  `Satchel/<version>`.
- **Certificates**: secure connections are verified against your operating system's own trusted
  certificates, using the `truststore` library.
- **Request list**: every request (address, result, size) is shown on the **Privacy & network**
  page. That list is kept in memory and cleared when the app closes. Failed requests are also
  noted in the local error log (see below).
- **Offline mode**: blocks every request.

| Request | Why | What the host can see |
|---|---|---|
| `api.tukui.org/v1/addons` | Tukui addon list and update checks | Your IP address and that you use Satchel |
| `api.mmoui.com/v3/game/WOW/filelist.json` | WoWInterface addon list | Same |
| `api.mmoui.com/v3/game/WOW/filedetails/<ids>.json` | Update checks and installs | The IDs of the WoWInterface addons you manage |
| `raw.githubusercontent.com/layday/github-wow-addon-catalogue/…/addons.csv` | GitHub addon list | Your IP address and that you use Satchel |
| `api.github.com/repos/<owner>/<repo>/releases/latest` | GitHub update checks and installs | Which GitHub addons you manage |
| The download link a source gives you | Downloading the addon | Which addon you downloaded |
| One small address per source (`check-connection` only) | Testing that sources can be reached | Your IP address and that you use Satchel |

Search runs locally against the downloaded lists, so your search terms never leave your computer.

## Error log and reports

Satchel keeps a small log file on your computer, in `logs/satchel.log` inside its data folder, so
problems can be diagnosed. It records:

- when Satchel starts, with its version and your operating system version;
- addons installed, updated, rolled back or removed, and addon lists refreshed;
- errors and failed requests, including technical details (tracebacks) for unexpected errors.

Before anything is written, your home folder is replaced with `~` and your account name with
`<user>`. The log is capped at about 1.5 MB (three files of 512 KB), with the oldest entries
removed first.

**Nothing in the log is ever sent anywhere by Satchel.** To report a problem, you choose to copy
or save a report:

- **Copy error report** in an error message, or **Report a problem** in the sidebar, builds a
  report from Satchel's version, your operating system, a summary of its settings (selected game,
  enabled sources, offline mode, how old the addon lists are), recent network requests and the
  last 150 log lines. **Report a problem** shows the whole report before you copy or save it.
- **Report on GitHub** and **Open bug-report form** copy the report and open GitHub's bug-report
  form in your browser. Only the app version is put in the link. You paste the report yourself and
  decide whether to submit it.
- `satchel report` on the command line prints the same report.

Bug reports on GitHub are public. Please look over what you paste before submitting.

## What's stored on your computer

The data folder (shown in Settings) holds your settings, the list of addons Satchel manages,
cached addon lists (including GitHub release information and ETags, so unchanged releases aren't
downloaded again), backups, and the error log. Deleting the folder removes all of it.
