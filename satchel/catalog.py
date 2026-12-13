"""Local copy of each source's addon list.

Searching happens entirely on this computer against the cached list, so search
terms are never sent anywhere.
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from .flavors import Flavor, current_flavors, current_line, flavor_for_version, parse_version
from .errors import log
from .paths import cache_dir
from .sources import RemoteAddon, Source


class Catalog:
    def __init__(self, sources: dict[str, Source], ttl_hours: int = 24, directory: Path | None = None) -> None:
        self.sources = sources
        self.ttl = ttl_hours * 3600
        self.dir = directory or cache_dir()
        self._lock = threading.Lock()
        self.addons: dict[str, RemoteAddon] = {}
        self.fetched_at: dict[str, float] = {}
        self.errors: dict[str, str] = {}
        self.current: dict[Flavor, int] = {}
        self._load_cached()

    def _file(self, source_id: str) -> Path:
        return self.dir / f"catalog-{source_id}.json"

    def _load_cached(self) -> None:
        for sid in self.sources:
            f = self._file(sid)
            if not f.exists():
                continue
            try:
                raw = json.loads(f.read_text(encoding="utf-8"))
                items = [RemoteAddon.from_dict(d) for d in raw["addons"]]
                self.fetched_at[sid] = float(raw["fetched_at"])
            except (OSError, ValueError, KeyError, TypeError):
                continue
            for a in items:
                self.addons[a.key] = a
        self._recompute_flavors()

    # A game line counts as "live" once at least this many addons list it, so one
    # addon with a typo'd future version can't make everything else look outdated.
    MIN_ADDONS_FOR_CURRENT = 10

    def _recompute_flavors(self) -> None:
        """Decide which game line is live for each flavor, then mark each addon as
        supporting a flavor only if it lists that live line. WoWInterface keeps every
        version an addon ever supported, so without this an addon last updated for
        Warlords of Draenor would look Retail-compatible."""
        counts: dict[tuple[Flavor, int], int] = {}
        with self._lock:
            items = list(self.addons.values())
        for a in items:
            seen = set()
            for v in a.game_versions:
                try:
                    num = parse_version(v)
                except ValueError:
                    continue
                f = flavor_for_version(num)
                if f:
                    seen.add((f, current_line(num, f)))
            for k in seen:
                counts[k] = counts.get(k, 0) + 1
        # Per flavor, the threshold is lowered to the most-listed line's count when no line
        # reaches the minimum (e.g. with only the tiny Tukui catalogue enabled).
        best: dict[Flavor, int] = {}
        for (f, _), n in counts.items():
            best[f] = max(best.get(f, 0), n)
        current: dict[Flavor, int] = {}
        for (f, line), n in counts.items():
            if n >= min(self.MIN_ADDONS_FOR_CURRENT, best[f]) and line > current.get(f, -1):
                current[f] = line
        self.current = current
        for a in items:
            if a.game_versions:
                a.flavors = current_flavors(a.game_versions, current)

    def is_stale(self, source_id: str) -> bool:
        return time.time() - self.fetched_at.get(source_id, 0) > self.ttl

    def refresh(self, force: bool = False) -> None:
        """Download catalogues that are missing or older than the TTL."""
        for sid, src in self.sources.items():
            if not force and not self.is_stale(sid):
                continue
            try:
                items = src.fetch_catalog()
            except Exception as e:  # keep the old cache if the refresh fails
                self.errors[sid] = str(e)
                log.warning("Couldn't refresh the %s addon list: %s", sid, e)
                continue
            log.info("Refreshed the %s addon list (%d addons)", sid, len(items))
            self.errors.pop(sid, None)
            now = time.time()
            tmp = self._file(sid).with_suffix(".tmp")
            tmp.write_text(json.dumps({"fetched_at": now, "addons": [a.to_dict() for a in items]}), encoding="utf-8")
            tmp.replace(self._file(sid))
            with self._lock:
                self.addons = {k: v for k, v in self.addons.items() if v.source != sid}
                for a in items:
                    self.addons[a.key] = a
                self.fetched_at[sid] = now
            self._recompute_flavors()

    def search(self, query: str = "", flavor: Flavor | None = None, sources: set[str] | None = None,
               limit: int = 500, include_outdated: bool = False) -> list[RemoteAddon]:
        q = query.strip().lower()
        terms = q.split()
        out: list[RemoteAddon] = []
        recent = time.time() - 365 * 86400
        with self._lock:
            items = list(self.addons.values())
        for a in items:
            if sources and a.source not in sources:
                continue
            if flavor is not None and not include_outdated:
                ok = a.supports(flavor)
                # Without game-version data (GitHub, and WoWInterface entries with no
                # compatibility info) the only freshness signal is the update date: anything
                # untouched for a year is treated as outdated.
                if ok is False or (not a.game_versions and a.updated < recent):
                    continue
            if terms:
                hay = f"{a.name} {a.author} {a.summary} {' '.join(a.folders)}".lower()
                if not all(t in hay for t in terms):
                    continue
            out.append(a)

        def rank(a: RemoteAddon):
            name = a.name.lower()
            exact = 0 if q and name == q else 1
            prefix = 0 if q and name.startswith(q) else 1
            return (exact, prefix, -a.downloads, name)

        out.sort(key=rank)
        return out[:limit]

    def by_folders(self) -> dict[str, list[RemoteAddon]]:
        """folder name (lowercase) → addons whose zip contains that folder."""
        idx: dict[str, list[RemoteAddon]] = {}
        with self._lock:
            for a in self.addons.values():
                for f in a.folders:
                    idx.setdefault(f.lower(), []).append(a)
        return idx

    def get(self, key: str) -> RemoteAddon | None:
        return self.addons.get(key)
