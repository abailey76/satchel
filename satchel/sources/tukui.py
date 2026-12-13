"""Tukui.org — hosts ElvUI, Tukui and a small set of related addons.

API (no key required): https://api.tukui.org/v1/addons  and  /v1/addon/<slug>
"""

from __future__ import annotations

import calendar
import time
from urllib.parse import urlsplit

from ..flavors import flavor_for_version_string
from .base import RemoteAddon, Source

API = "https://api.tukui.org/v1"


def _date_to_epoch(value: str) -> float:
    try:
        return float(calendar.timegm(time.strptime(value[:10], "%Y-%m-%d")))
    except (ValueError, TypeError):
        return 0.0


def _convert(item: dict) -> RemoteAddon:
    flavors = sorted(
        {f.value for p in item.get("patch") or [] for f in [flavor_for_version_string(str(p))] if f}
    )
    return RemoteAddon(
        source="tukui",
        id=str(item.get("slug") or item.get("id")),
        name=str(item.get("name", "")),
        version=str(item.get("version", "")),
        author=str(item.get("author", "")),
        summary=str(item.get("small_desc", "")),
        download_url=str(item.get("url", "")),
        web_url=str(item.get("web_url", "")),
        updated=_date_to_epoch(str(item.get("last_update", ""))),
        downloads=int(item.get("downloads") or 0),
        flavors=flavors,
        game_versions=[str(p) for p in item.get("patch") or []],
        folders=[str(d) for d in item.get("directories") or []],
        changelog=str(item.get("changelog_url", "")),
    )


class TukuiSource(Source):
    id = "tukui"
    name = "Tukui"

    def fetch_catalog(self) -> list[RemoteAddon]:
        data = self.http.get_json(f"{API}/addons")
        return [_convert(i) for i in data if isinstance(i, dict)]

    def resolve(self, ids, catalog, flavor=None):
        # The full list is tiny, so one request covers every Tukui addon at once.
        fresh = {a.id: a for a in self.fetch_catalog()}
        return {i: fresh[i] for i in ids if i in fresh}

    def id_from_url(self, url: str) -> str | None:
        parts = urlsplit(url)
        if parts.hostname and parts.hostname.endswith("tukui.org"):
            segs = [s for s in parts.path.split("/") if s]
            if segs:
                return segs[-1].lower()
        return None
