# Privacy

Satchel collects nothing. There's no server to send data to, and the code contains no analytics,
crash reporting, advertising, accounts or update pings.

## What goes over the network, and when

Satchel only connects when you ask it to: when you refresh the addon list, check for updates or
install something. If you turn on **Check for updates on launch**, it also connects at startup.
All requests go through one file, `satchel/net.py`, which does four things:

- **Allowlist**: requests may only go to `tukui.org`, `mmoui.com`, `wowinterface.com`,
  `github.com` and `githubusercontent.com` (and their subdomains). GitHub is contacted only while
  the GitHub source is turned on. This is checked again after every redirect, and only HTTPS is allowed.
- **No identifiers**: there are no cookies, no tokens and no device or user IDs. The User-Agent
  is `Satchel/<version>`.
- **Request log**: every request (URL, result, size) is shown in the **Privacy & network** tab.
  The log is kept in memory only and cleared when the app closes.
- **Offline mode**: blocks every request.

| Request | Why | What the host can see |
|---|---|---|
| `api.tukui.org/v1/addons` | Tukui addon list and update checks | Your IP address and that you use Satchel |
| `api.mmoui.com/v3/game/WOW/filelist.json` | WoWInterface addon list | Same |
| `api.mmoui.com/v3/game/WOW/filedetails/<ids>.json` | Update checks and installs | The IDs of the WoWInterface addons you manage |
| `raw.githubusercontent.com/layday/github-wow-addon-catalogue/…/addons.csv` | GitHub addon list | Your IP address and that you use Satchel |
| `api.github.com/repos/<owner>/<repo>/releases/latest` | GitHub update checks and installs | Which GitHub addons you manage |
| The download link a source gives you | Downloading the addon | Which addon you downloaded |

Search runs locally against the downloaded list, so your search terms never leave your computer.

## What's stored on your computer

The data folder (shown in Settings) holds your settings, the list of addons you manage, cached
addon lists (including GitHub release info and ETags, so unchanged releases aren't downloaded
again) and backups. No logs are written to disk.
