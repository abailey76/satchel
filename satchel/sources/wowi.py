"""WoWInterface (MMOUI) — a large, long-running addon host.

API (no key required):
  https://api.mmoui.com/v3/game/WOW/filelist.json          full catalogue
  https://api.mmoui.com/v3/game/WOW/filedetails/<ids>.json  details, comma-separated IDs

Known limitation: the API's download link always points at an addon's main (usually
Retail) file, so WoWInterface is only reliable for Retail installs.
"""

from __future__ import annotations

import re
from urllib.parse import parse_qs, urlsplit

from ..flavors import flavor_for_version_string
from .base import RemoteAddon, Source

API = "https://api.mmoui.com/v3/game/WOW"
_BBCODE = re.compile(r"\[/?[a-zA-Z*]+(?:=[^\]]*)?\]")


def _int(v) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


def _from_list(item: dict) -> RemoteAddon:
    compat = item.get("UICompatibility") or []
    flavors = sorted(
        {f.value for c in compat for f in [flavor_for_version_string(str(c.get("version", "")))] if f}
    )
    return RemoteAddon(
        source="wowi",
        id=str(item.get("UID")),
        name=str(item.get("UIName", "")),
        version=str(item.get("UIVersion", "")),
        author=str(item.get("UIAuthorName", "")),
        web_url=str(item.get("UIFileInfoURL") or f"https://www.wowinterface.com/downloads/info{item.get('UID')}"),
        updated=_int(item.get("UIDate")) / 1000.0,
        downloads=_int(item.get("UIDownloadTotal")),
        flavors=flavors,
        game_versions=[str(c.get("version", "")) for c in compat],
        folders=[str(d) for d in item.get("UIDir") or []],
    )


def _merge_details(d: dict, base: RemoteAddon | None) -> RemoteAddon:
    uid = str(d.get("UID"))
    addon = base or RemoteAddon(source="wowi", id=uid, name=str(d.get("UIName", "")))
    addon.name = str(d.get("UIName") or addon.name)
    addon.version = str(d.get("UIVersion", addon.version))
    addon.author = str(d.get("UIAuthorName") or addon.author)
    addon.download_url = str(d.get("UIDownload", ""))
    addon.md5 = str(d.get("UIMD5") or "")
    addon.updated = _int(d.get("UIDate")) / 1000.0 or addon.updated
    desc = _BBCODE.sub("", str(d.get("UIDescription") or "")).strip()
    addon.summary = desc.split("\n", 1)[0][:300] if desc else addon.summary
    addon.changelog = _BBCODE.sub("", str(d.get("UIChangeLog") or ""))[:20000]
    if not addon.web_url:
        addon.web_url = f"https://www.wowinterface.com/downloads/info{uid}"
    return addon


class WowiSource(Source):
    id = "wowi"
    name = "WoWInterface"

    def fetch_catalog(self) -> list[RemoteAddon]:
        data = self.http.get_json(f"{API}/filelist.json")
        return [_from_list(i) for i in data if isinstance(i, dict) and i.get("UID")]

    def resolve(self, ids, catalog, flavor=None):
        ids = [i for i in dict.fromkeys(ids) if i.isdigit()]
        out: dict[str, RemoteAddon] = {}
        for start in range(0, len(ids), 50):  # keep URLs a sane length
            batch = ids[start:start + 50]
            data = self.http.get_json(f"{API}/filedetails/{','.join(batch)}.json")
            for d in data if isinstance(data, list) else []:
                uid = str(d.get("UID"))
                if d.get("UIPending") == "1":
                    continue  # file awaiting moderator approval
                base = catalog.get(f"wowi:{uid}")
                out[uid] = _merge_details(d, RemoteAddon.from_dict(base.to_dict()) if base else None)
        return out

    def id_from_url(self, url: str) -> str | None:
        parts = urlsplit(url)
        if not (parts.hostname or "").endswith("wowinterface.com"):
            return None
        q = parse_qs(parts.query)
        for key in ("id", "fileid"):
            if q.get(key) and q[key][0].isdigit():
                return q[key][0]
        m = re.search(r"/(?:info|download)(\d+)", parts.path)
        return m.group(1) if m else None
