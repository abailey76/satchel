"""GitHub releases.

Many addon authors publish packaged zips as GitHub releases (often via the BigWigs packager,
which also attaches a `release.json` saying which zip is for which game version).

  Catalogue: a community-maintained list of WoW addon repos with releases
             https://github.com/layday/github-wow-addon-catalogue (one CSV, searched locally)
  Releases:  https://api.github.com/repos/<owner>/<repo>/releases/latest  (no key needed)

Anonymous GitHub API use is limited to 60 requests an hour per IP address. Satchel keeps
each response's ETag and sends it back next time; unchanged releases come back as
"304 Not Modified", which GitHub doesn't count against that limit.

GitHub isn't moderated the way addon sites are: anyone can publish a release. Satchel still
checks every file's SHA-256 against the checksum GitHub publishes, and every archive is
checked for unsafe paths before anything is written.
"""

from __future__ import annotations

import csv
import io
import json
import re
import threading
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, urlsplit

from ..flavors import Flavor
from ..net import NetworkError
from ..paths import cache_dir
from .base import RemoteAddon, Source

API = "https://api.github.com"
CATALOGUE_URL = "https://raw.githubusercontent.com/layday/github-wow-addon-catalogue/main/addons.csv"
API_HEADERS = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}

# Flavor names used by the BigWigs packager (release.json) and the catalogue CSV.
PACKAGER_FLAVORS: dict[str, Flavor | None] = {
    "mainline": Flavor.RETAIL,
    "classic": Flavor.CLASSIC_ERA,
    "vanilla": Flavor.CLASSIC_ERA,
    "bcc": Flavor.ANNIVERSARY,
    "mists": Flavor.CLASSIC,
    "forever": Flavor.FOREVER,
    "titan": Flavor.TITAN,
    "wrath": None,   # Wrath and Cata Classic are no longer live
    "cata": None,
}

# Filename hints for releases without a release.json.
NAME_HINTS: dict[Flavor, tuple[str, ...]] = {
    Flavor.RETAIL: ("mainline", "retail"),
    Flavor.CLASSIC_ERA: ("vanilla", "classic-era", "classic_era", "era", "classic"),
    Flavor.ANNIVERSARY: ("bcc", "tbc", "anniversary"),
    Flavor.CLASSIC: ("mists", "mop"),
    Flavor.FOREVER: ("forever",),
    Flavor.TITAN: ("titan", "wrath"),
}
_ALL_HINTS = {h for hints in NAME_HINTS.values() for h in hints if h not in NAME_HINTS[Flavor.RETAIL]}
_REPO = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


def _iso_to_epoch(value: str) -> float:
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except (ValueError, AttributeError):
        return 0.0


def _flavors_from_names(names) -> list[str]:
    return sorted({f.value for n in names for f in [PACKAGER_FLAVORS.get(n.strip().lower())] if f})


def pick_asset(assets: list[dict], flavor: Flavor | None) -> dict | None:
    """Choose a zip from a release that has no release.json, using its filename."""
    zips = [a for a in assets if a.get("state", "uploaded") == "uploaded"
            and str(a.get("name", "")).lower().endswith(".zip") and "nolib" not in a["name"].lower()]
    if not zips:
        return None
    if len(zips) == 1 or flavor is None:
        return min(zips, key=lambda a: len(a["name"]))

    def words(a):
        return set(re.split(r"[-_.+ ]+", a["name"].lower()))

    hinted = [a for a in zips if words(a) & set(NAME_HINTS[flavor])]
    if hinted:
        return min(hinted, key=lambda a: len(a["name"]))
    if flavor == Flavor.RETAIL:
        plain = [a for a in zips if not (words(a) & _ALL_HINTS)]
        if plain:
            return min(plain, key=lambda a: len(a["name"]))
    return None


def pick_from_release_json(data: dict, flavor: Flavor | None) -> tuple[str | None, list[str]]:
    """Return (zip filename for this flavor, flavors the release supports)."""
    releases = [r for r in data.get("releases", []) if isinstance(r, dict) and r.get("filename")]
    supported = _flavors_from_names(m.get("flavor", "") for r in releases for m in r.get("metadata") or [])
    candidates = [r for r in releases if not r.get("nolib")] or releases
    if flavor is None:
        return (candidates[0]["filename"] if candidates else None), supported
    for r in candidates:
        flavs = {PACKAGER_FLAVORS.get(str(m.get("flavor", "")).lower()) for m in r.get("metadata") or []}
        if flavor in flavs:
            return r["filename"], supported
    return None, supported


class GithubSource(Source):
    id = "github"
    name = "GitHub"

    def __init__(self, http, cache_file: Path | None = None) -> None:
        super().__init__(http)
        self._cache_file = cache_file
        self._lock = threading.Lock()
        self._etags: dict[str, dict] | None = None

    # ---------------------------------------------------------------- caching
    def _cache_path(self) -> Path:
        return self._cache_file or (cache_dir() / "github-etags.json")

    def _load_cache(self) -> dict[str, dict]:
        if self._etags is None:
            try:
                self._etags = json.loads(self._cache_path().read_text(encoding="utf-8"))
            except (OSError, ValueError):
                self._etags = {}
        return self._etags

    def _save_cache(self) -> None:
        tmp = self._cache_path().with_suffix(".tmp")
        tmp.write_text(json.dumps(self._etags or {}), encoding="utf-8")
        tmp.replace(self._cache_path())

    def _api_json(self, url: str):
        """GET a GitHub API URL with ETag caching. Returns None for 404."""
        with self._lock:
            cache = self._load_cache()
            cached = cache.get(url)
        headers = dict(API_HEADERS)
        if cached and cached.get("etag"):
            headers["If-None-Match"] = cached["etag"]
        resp = self.http.request(url, headers)
        if resp.status == 304 and cached:
            return cached["body"]
        if resp.status == 404:
            return None
        if resp.status in (403, 429) and (resp.headers.get("x-ratelimit-remaining") == "0"
                                          or resp.status == 429):
            reset = resp.headers.get("x-ratelimit-reset", "")
            when = time.strftime("%H:%M", time.localtime(int(reset))) if reset.isdigit() else "later"
            raise NetworkError("GitHub's limit of 60 update checks an hour (for apps without an account) "
                               f"has been reached. Try again after {when}.")
        if resp.status != 200:
            raise NetworkError(f"GitHub answered HTTP {resp.status}")
        try:
            body = json.loads(resp.body.decode("utf-8"))
        except ValueError as e:
            raise NetworkError("GitHub sent an invalid response") from e
        with self._lock:
            cache[url] = {"etag": resp.headers.get("etag", ""), "body": body}
            self._save_cache()
        return body

    def _release_json(self, url: str):
        """release.json files never change for a given release, so cache them for good."""
        with self._lock:
            cache = self._load_cache()
            if url in cache:
                return cache[url]["body"]
        resp = self.http.request(url, {"Accept": "application/octet-stream"}, max_bytes=1024 * 1024)
        if resp.status != 200:
            return None
        try:
            body = json.loads(resp.body.decode("utf-8"))
        except ValueError:
            return None
        with self._lock:
            cache[url] = {"etag": "", "body": body}
            self._save_cache()
        return body

    # -------------------------------------------------------------- catalogue
    def fetch_catalog(self) -> list[RemoteAddon]:
        text = self.http.get_text(CATALOGUE_URL)
        out = []
        for row in csv.DictReader(io.StringIO(text)):
            full = (row.get("full_name") or "").strip()
            if not _REPO.match(full):
                continue
            out.append(RemoteAddon(
                source="github",
                id=full,
                name=row.get("name") or full.split("/")[1],
                author=full.split("/")[0],
                summary=(row.get("description") or "")[:300],
                web_url=f"https://github.com/{full}",
                updated=_iso_to_epoch(row.get("last_updated", "")),
                flavors=_flavors_from_names((row.get("flavors") or "").split(",")),
            ))
        return out

    # ---------------------------------------------------------------- resolve
    def resolve(self, ids, catalog, flavor=None):
        out: dict[str, RemoteAddon] = {}
        for rid in dict.fromkeys(ids):
            if not _REPO.match(rid):
                continue
            rel = self._api_json(f"{API}/repos/{quote(rid, safe='/')}/releases/latest")
            if not rel or rel.get("draft"):
                continue  # no published release
            assets = [a for a in rel.get("assets", []) if isinstance(a, dict)]
            base = catalog.get(f"github:{rid}")
            addon = RemoteAddon.from_dict(base.to_dict()) if base else RemoteAddon(
                source="github", id=rid, name=rid.split("/")[1], author=rid.split("/")[0],
                web_url=f"https://github.com/{rid}")
            addon.version = str(rel.get("tag_name") or rel.get("name") or "")
            addon.updated = _iso_to_epoch(rel.get("published_at", "")) or addon.updated
            addon.changelog = str(rel.get("body") or "")[:20000]

            chosen = None
            rj = next((a for a in assets if a.get("name") == "release.json"), None)
            if rj:
                data = self._release_json(rj["browser_download_url"])
                if data:
                    filename, supported = pick_from_release_json(data, flavor)
                    if supported:
                        addon.flavors = supported
                    chosen = next((a for a in assets if a.get("name") == filename), None) if filename else None
            if chosen is None and not (rj and addon.flavors):
                chosen = pick_asset(assets, flavor)

            addon.download_url = chosen["browser_download_url"] if chosen else ""
            digest = str(chosen.get("digest") or "") if chosen else ""
            addon.sha256 = digest.split(":", 1)[1] if digest.startswith("sha256:") else ""
            out[rid] = addon
        return out

    def id_from_url(self, url: str) -> str | None:
        url = url.strip()
        if _REPO.match(url):
            return url
        parts = urlsplit(url)
        if parts.hostname in ("github.com", "www.github.com"):
            segs = [s for s in parts.path.split("/") if s]
            if len(segs) >= 2:
                repo = segs[1][:-4] if segs[1].endswith(".git") else segs[1]
                return f"{segs[0]}/{repo}"
        return None
