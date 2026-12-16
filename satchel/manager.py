"""Install, update, remove, identify and back up addons."""

from __future__ import annotations

import hashlib
import os
import shutil
import stat
import sys
import tempfile
import time
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Callable

from .catalog import Catalog
from .config import SettingsStore
from .errors import log, log_exception
from .flavors import Flavor
from .installs import Installation
from .net import Http
from .paths import backups_dir
from .sources import ALL_SOURCES, RemoteAddon, Source
from .state import ManagedAddon, StateStore
from .toc import TocInfo, pick_toc, scan_addons_dir
from .versions import compare_versions, is_newer

SOURCE_NAMES = {"tukui": "Tukui", "wowi": "WoWInterface", "github": "GitHub"}

Progress = Callable[[str, float], None]   # (message, fraction 0..1 or -1 for unknown)


class AddonError(Exception):
    pass


@dataclass
class InstalledRow:
    """One line in the Installed view."""
    name: str
    folders: list[str]
    version: str
    author: str = ""
    managed: ManagedAddon | None = None
    tocs: list[TocInfo] = field(default_factory=list)
    missing_deps: list[str] = field(default_factory=list)
    update: RemoteAddon | None = None
    missing_folders: list[str] = field(default_factory=list)

    @property
    def source_label(self) -> str:
        if not self.managed:
            return "Unmanaged"
        return SOURCE_NAMES.get(self.managed.source, self.managed.source)


def _noop(msg: str, frac: float) -> None:
    pass


class Manager:
    def __init__(self, settings: SettingsStore, state: StateStore | None = None,
                 http: Http | None = None, catalog: Catalog | None = None) -> None:
        self.settings_store = settings
        self.state = state or StateStore()
        self.http = http or Http(is_offline=lambda: self.settings_store.settings.offline_mode)
        self.sources: dict[str, Source] = {
            sid: cls(self.http) for sid, cls in ALL_SOURCES.items()
            if sid in settings.settings.enabled_sources
        }
        self.catalog = catalog or Catalog(self.sources, settings.settings.catalog_ttl_hours)
        self.update_errors: dict[str, str] = {}
        # Filled by identify(): (addon name, folders, reason) for matches that were left out.
        self.identify_skipped: list[tuple[str, list[str], str]] = []
        # Filled by identify(): unmanaged addons none of the sources have.
        self.identify_unfound: list[str] = []
        # Filled by check_updates(): how many managed addons were checked, and how many
        # installed addons aren't managed by Satchel (so weren't checked).
        self.last_check: dict[str, int] = {}

    @property
    def settings(self):
        return self.settings_store.settings

    # ------------------------------------------------------------------ listing
    def installed(self, inst: Installation) -> list[InstalledRow]:
        tocs = scan_addons_dir(inst.addons_dir, inst.flavor)
        lower = {k.lower(): k for k in tocs}
        rows: list[InstalledRow] = []
        claimed: set[str] = set()
        for rec in self.state.managed(inst.path).values():
            present = [lower[f.lower()] for f in rec.folders if f.lower() in lower]
            claimed.update(f.lower() for f in rec.folders)
            rows.append(InstalledRow(
                name=rec.name, folders=present, version=rec.version, author=rec.author,
                managed=rec, tocs=[tocs[f] for f in present],
                missing_folders=[f for f in rec.folders if f.lower() not in lower],
            ))
        for folder, toc in tocs.items():
            if folder.lower() in claimed:
                continue
            rows.append(InstalledRow(name=toc.title, folders=[folder], version=toc.version,
                                     author=toc.author, tocs=[toc]))
        # Required dependencies that aren't installed.
        for row in rows:
            missing = {d for t in row.tocs for d in t.dependencies if d.lower() not in lower}
            row.missing_deps = sorted(missing)
        rows.sort(key=lambda r: r.name.lower())
        return rows

    # ----------------------------------------------------------- identification
    def identify(self, inst: Installation) -> list[tuple[list[str], RemoteAddon]]:
        """Suggest catalogue matches for unmanaged folders. Returns (folders, addon) pairs.

        Also fills self.identify_skipped with addons found only in unusable copies (with the
        reason), and self.identify_unfound with addons none of the sources have.
        """
        tocs = scan_addons_dir(inst.addons_dir, inst.flavor)
        managed_folders = {f.lower() for r in self.state.managed(inst.path).values() for f in r.folders}
        unmanaged = {k.lower(): k for k in tocs if k.lower() not in managed_folders}
        present = {k.lower() for k in tocs}
        by_folder = self.catalog.by_folders()
        matches: list[tuple[list[str], RemoteAddon]] = []
        taken: set[str] = set()                 # folders with an accepted match
        skipped: list[tuple[str, list[str], str]] = []
        skipped_folders: set[str] = set()
        year_ago = time.time() - 365 * 86400

        def unusable(a: RemoteAddon, folders: list[str]) -> str:
            """Why a match would be a bad idea, or "" if it's fine."""
            src = SOURCE_NAMES.get(a.source, a.source)
            when = f", last updated {time.strftime('%Y-%m-%d', time.localtime(a.updated))}" if a.updated else ""
            if a.supports(inst.flavor) is False:
                listed = ", ".join(a.game_versions[:3]) if a.game_versions else "older game versions"
                return f"{src}'s copy is outdated ({a.version or 'no version'}, made for {listed}{when})"
            # No game versions listed: only the date shows whether it's still maintained.
            if not a.game_versions and a.updated and a.updated < year_ago:
                return (f"{src}'s copy is outdated ({a.version or 'no version'}{when}, "
                        "with no supported game versions listed)")
            local = next((tocs[f].version for f in folders if f in tocs and tocs[f].version), "")
            if a.version and local and compare_versions(a.version, local) == -1:
                return f"{src} has {a.version}, older than the installed {local}"
            return ""

        def accept(folders: list[str], a: RemoteAddon) -> bool:
            reason = unusable(a, folders)
            if reason:
                # Remember why, but leave the folders open so a better source can still match.
                low = {f.lower() for f in folders}
                if low - skipped_folders:
                    main = _main_folder(folders, a.name)
                    name = tocs[main].title if main in tocs else main
                    squash = lambda t: "".join(c for c in t.lower() if c.isalnum())
                    if squash(a.name) not in (squash(name), squash(main)):
                        reason = f"Only found as \u201c{a.name}\u201d. {reason}"
                    skipped.append((name, folders, reason))
                    skipped_folders.update(low)
                return False
            matches.append((folders, a))
            taken.update(f.lower() for f in folders)
            return True

        # 1) Explicit IDs in TOC files are the strongest signal.
        for low, folder in unmanaged.items():
            toc = tocs[folder]
            if toc.wowi_id and "wowi" in self.sources and low not in taken:
                cand = self.catalog.get(f"wowi:{toc.wowi_id}")
                if cand:
                    fl = [unmanaged[f.lower()] for f in cand.folders
                          if f.lower() in unmanaged and f.lower() not in taken] or [folder]
                    accept(fl, cand)

        # 2) Folder-set matching: the catalogue entry whose folders are all present and
        #    which covers the most unmanaged folders wins; ties go to compatibility then popularity.
        candidates: dict[str, RemoteAddon] = {}
        for low in unmanaged:
            for a in by_folder.get(low, []):
                candidates[a.key] = a
        scored = []
        for a in candidates.values():
            folders = {f.lower() for f in a.folders}
            if not folders or not folders <= present:
                continue
            cover = folders & set(unmanaged)
            if not cover:
                continue
            compat = {True: 2, None: 1, False: 0}[a.supports(inst.flavor)]
            usable = not unusable(a, [unmanaged[f] for f in cover])
            scored.append((usable, len(cover), compat, a.downloads, a))
        # Usable candidates first, so a current copy beats an outdated one for the same folders.
        scored.sort(key=lambda t: t[:4], reverse=True)
        for *_, a in scored:
            cover = [f.lower() for f in a.folders if f.lower() in unmanaged]
            if any(f in taken for f in cover):
                continue
            accept([unmanaged[f] for f in cover], a)

        # 3) GitHub's catalogue doesn't list folders, so fall back to a repo named exactly
        #    like a remaining folder (e.g. BigWigsMods/BigWigs ↔ BigWigs). The user confirms.
        if "github" in self.sources:
            by_name: dict[str, RemoteAddon] = {}
            for a in self.catalog.addons.values():
                if a.source == "github" and a.supports(inst.flavor) is not False:
                    cur = by_name.get(a.name.lower())
                    if cur is None or a.updated > cur.updated:
                        by_name[a.name.lower()] = a
            for low, folder in unmanaged.items():
                if low not in taken and low in by_name:
                    accept([folder], by_name[low])

        # Drop "left unmanaged" notes for folders that a better source matched after all.
        self.identify_skipped = [(n, f, r) for n, f, r in skipped if not {x.lower() for x in f} & taken]
        accounted = taken | {x.lower() for _, f, _ in self.identify_skipped for x in f}
        self.identify_unfound = addon_roots([f for low, f in unmanaged.items() if low not in accounted])
        return matches

    def adopt(self, inst: Installation, folders: list[str], addon: RemoteAddon) -> ManagedAddon:
        """Start managing already-installed folders without reinstalling them."""
        tocs = scan_addons_dir(inst.addons_dir, inst.flavor)
        version = next((tocs[f].version for f in folders if f in tocs and tocs[f].version), "")
        rec = ManagedAddon(source=addon.source, id=addon.id, name=addon.name, version=version,
                           folders=sorted(set(folders) | {f for f in addon.folders if f in tocs}),
                           author=addon.author, web_url=addon.web_url)
        self.state.put(inst.path, rec)
        log.info("Now managing %s (%s %s) in %s", addon.name, addon.source, version, inst.flavor.label)
        return rec

    def _installed_date(self, inst: Installation, rec: ManagedAddon) -> float:
        """When the installed copy was published, or failing that when its files were written."""
        if rec.remote_updated:
            return rec.remote_updated
        for folder in rec.folders:
            toc = pick_toc(inst.addons_dir / folder, inst.flavor)
            if toc:
                try:
                    return toc.stat().st_mtime
                except OSError:
                    pass
        return 0.0

    # ------------------------------------------------------------------ updates
    def check_updates(self, inst: Installation) -> dict[str, RemoteAddon]:
        """Return {managed key: RemoteAddon} for managed addons whose source has a newer version.
        Older or equal versions are never offered."""
        managed = self.state.managed(inst.path)
        by_source: dict[str, list[str]] = {}
        for rec in managed.values():
            if rec.source in self.sources and not rec.pinned:
                by_source.setdefault(rec.source, []).append(rec.id)
        updates: dict[str, RemoteAddon] = {}
        self.update_errors = {}
        for sid, ids in by_source.items():
            try:
                fresh = self.sources[sid].resolve(ids, self.catalog.addons, inst.flavor)
            except Exception as e:   # one source failing shouldn't hide updates from the others
                self.update_errors[sid] = str(e)
                log_exception(f"Update check failed for {sid}", e)
                continue
            for rid, remote in fresh.items():
                rec = managed.get(f"{sid}:{rid}")
                if not rec:
                    continue
                if is_newer(remote.version, remote.updated, rec.version, self._installed_date(inst, rec)):
                    updates[rec.key] = remote
                elif remote.version and remote.version.strip() != rec.version.strip():
                    log.info("Not offering %s %s: it isn't newer than the installed %s",
                             rec.name, remote.version, rec.version)
        unmanaged = count_addons([f for r in self.installed(inst) if not r.managed for f in r.folders])
        self.last_check = {
            "checked": sum(len(v) for v in by_source.values()),
            "pinned": sum(1 for r in managed.values() if r.pinned),
            "unmanaged": unmanaged,
        }
        log.info("Update check for %s: %d update(s), %d checked, %d not managed by Satchel",
                 inst.flavor.label, len(updates), self.last_check["checked"], unmanaged)
        return updates

    def set_pinned(self, inst: Installation, key: str, pinned: bool) -> None:
        rec = self.state.managed(inst.path).get(key)
        if rec:
            rec.pinned = pinned
            self.state.put(inst.path, rec)

    # ----------------------------------------------------------------- install
    def install(self, inst: Installation, addon: RemoteAddon, progress: Progress = _noop,
                allow_overwrite_unmanaged: bool = True) -> ManagedAddon:
        if addon.source not in self.sources:
            raise AddonError(f"Source '{addon.source}' is disabled.")
        if not addon.download_url or (addon.source == "wowi" and not addon.md5) or addon.source == "github":
            progress(f"Looking up {addon.name}…", -1)
            fresh = self.sources[addon.source].resolve([addon.id], self.catalog.addons, inst.flavor).get(addon.id)
            if not fresh:
                raise AddonError(f"No published release found for {addon.name}.")
            if not fresh.download_url:
                raise AddonError(f"{addon.name} has no download for {inst.flavor.label}.")
            addon = fresh

        inst.addons_dir.mkdir(parents=True, exist_ok=True)
        managed = self.state.managed(inst.path)
        previous = managed.get(addon.key)

        with tempfile.TemporaryDirectory(prefix="satchel-") as tmp:
            zpath = Path(tmp) / "addon.zip"
            progress(f"Downloading {addon.name}…", 0.0)
            digests = self.http.download(
                addon.download_url, zpath,
                lambda done, total: progress(f"Downloading {addon.name}…", done / total if total else -1),
            )
            if ((addon.md5 and digests.md5.lower() != addon.md5.lower())
                    or (addon.sha256 and digests.sha256.lower() != addon.sha256.lower())):
                raise AddonError(f"{addon.name}: downloaded file failed its checksum. Nothing was changed.")

            progress(f"Checking {addon.name}…", -1)
            staging = Path(tmp) / "unpacked"
            top = safe_extract(zpath, staging)

            # Refuse to overwrite folders that belong to a different managed addon.
            for other in managed.values():
                if other.key == addon.key:
                    continue
                clash = {f.lower() for f in other.folders} & {t.lower() for t in top}
                if clash:
                    raise AddonError(
                        f"{addon.name} would overwrite folders owned by {other.name}: "
                        f"{', '.join(sorted(clash))}. Remove {other.name} first.")
            if not allow_overwrite_unmanaged:
                existing = [t for t in top if (inst.addons_dir / t).exists()]
                if existing and not previous:
                    raise AddonError(f"Folders already exist: {', '.join(existing)}")

            replaced = [f for f in top if (inst.addons_dir / f).exists()]
            stale = [f for f in (previous.folders if previous else []) if f not in top]
            if self.settings.keep_addon_backups and (replaced or stale):
                progress(f"Backing up old {addon.name}…", -1)
                self._backup_folders(inst, addon.key, replaced + stale)

            progress(f"Installing {addon.name}…", -1)
            for folder in top:
                dest = inst.addons_dir / folder
                if dest.exists():
                    _rmtree(dest)
                shutil.move(str(staging / folder), str(dest))
            for folder in stale:
                p = inst.addons_dir / folder
                if p.exists():
                    _rmtree(p)

        rec = ManagedAddon(source=addon.source, id=addon.id, name=addon.name, version=addon.version,
                           folders=sorted(top), author=addon.author, web_url=addon.web_url,
                           remote_updated=addon.updated, pinned=previous.pinned if previous else False)
        self.state.put(inst.path, rec)
        log.info("Installed %s %s from %s into %s", addon.name, addon.version, addon.source, inst.flavor.label)
        progress(f"Installed {addon.name} {addon.version}", 1.0)
        return rec

    def update_all(self, inst: Installation, updates: dict[str, RemoteAddon],
                   progress: Progress = _noop) -> list[tuple[str, str]]:
        """Apply updates. Returns a list of (addon name, error) for any that failed."""
        if updates and self.settings.backup_wtf_before_update:
            progress("Backing up settings (WTF)…", -1)
            try:
                self.backup_wtf(inst)
            except OSError as e:
                log_exception("WTF backup before update failed", e)
                return [("WTF backup", f"{e} — no addons were updated")]
        failures = []
        for remote in updates.values():
            try:
                self.install(inst, remote, progress)
            except Exception as e:
                log_exception(f"Updating {remote.name} failed", e)
                failures.append((remote.name, str(e)))
        return failures

    # ------------------------------------------------------------------ remove
    def remove(self, inst: Installation, row: InstalledRow) -> None:
        folders = row.managed.folders if row.managed else row.folders
        if self.settings.keep_addon_backups:
            existing = [f for f in folders if (inst.addons_dir / f).exists()]
            if existing:
                key = row.managed.key if row.managed else f"local:{existing[0]}"
                self._backup_folders(inst, key, existing)
        for f in folders:
            p = inst.addons_dir / f
            if p.exists():
                _rmtree(p)
        if row.managed:
            self.state.remove(inst.path, row.managed.key)
        log.info("Removed %s from %s", row.name, inst.flavor.label)

    def release(self, inst: Installation, key: str) -> None:
        """Stop managing an addon but leave its files in place."""
        self.state.remove(inst.path, key)

    # ----------------------------------------------------------------- backups
    def _inst_backup_dir(self, inst: Installation) -> Path:
        h = hashlib.sha1(str(inst.path.resolve()).encode()).hexdigest()[:10]
        d = backups_dir() / f"{inst.product.strip('_') or 'wow'}-{h}"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _backup_folders(self, inst: Installation, key: str, folders: list[str]) -> Path:
        safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in key)
        d = self._inst_backup_dir(inst) / "addons"
        d.mkdir(exist_ok=True)
        out = d / f"{safe}-{time.strftime('%Y%m%d-%H%M%S')}.zip"
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for folder in folders:
                root = inst.addons_dir / folder
                for p in root.rglob("*"):
                    if p.is_file():
                        z.write(p, p.relative_to(inst.addons_dir).as_posix())
        self._rotate(d, f"{safe}-")
        return out

    def addon_backups(self, inst: Installation, key: str) -> list[Path]:
        safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in key)
        d = self._inst_backup_dir(inst) / "addons"
        return sorted(d.glob(f"{safe}-*.zip"), reverse=True) if d.exists() else []

    def rollback(self, inst: Installation, key: str) -> str:
        """Restore the most recent backup of an addon. Returns the restored version label."""
        backups = self.addon_backups(inst, key)
        if not backups:
            raise AddonError("No backup available for this addon.")
        latest = backups[0]
        with tempfile.TemporaryDirectory(prefix="satchel-") as tmp:
            top = safe_extract(latest, Path(tmp))
            rec = self.state.managed(inst.path).get(key)
            current = rec.folders if rec else []
            for f in set(current) | set(top):
                p = inst.addons_dir / f
                if p.exists():
                    _rmtree(p)
            for f in top:
                shutil.move(str(Path(tmp) / f), str(inst.addons_dir / f))
        latest.unlink()  # consumed
        log.info("Rolled back %s in %s", key, inst.flavor.label)
        tocs = scan_addons_dir(inst.addons_dir, inst.flavor)
        version = next((tocs[f].version for f in top if f in tocs and tocs[f].version), "previous")
        if rec:
            rec.folders = sorted(top)
            rec.version = version
            rec.pinned = True   # otherwise the next update check would immediately re-offer the update
            self.state.put(inst.path, rec)
        return version

    def backup_wtf(self, inst: Installation) -> Path | None:
        if not inst.wtf_dir.is_dir():
            return None
        d = self._inst_backup_dir(inst) / "wtf"
        d.mkdir(exist_ok=True)
        out = d / f"WTF-{time.strftime('%Y%m%d-%H%M%S')}.zip"
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for p in inst.wtf_dir.rglob("*"):
                if p.is_file() and not p.name.endswith(".bak") and p.suffix.lower() != ".old":
                    z.write(p, p.relative_to(inst.path).as_posix())
        self._rotate(d, "WTF-")
        return out

    def wtf_backups(self, inst: Installation) -> list[Path]:
        d = self._inst_backup_dir(inst) / "wtf"
        return sorted(d.glob("WTF-*.zip"), reverse=True) if d.exists() else []

    def restore_wtf(self, inst: Installation, backup: Path) -> Path:
        """Restore a WTF backup. The current WTF folder is renamed, never deleted."""
        moved = inst.path / f"WTF.before-restore-{time.strftime('%Y%m%d-%H%M%S')}"
        with tempfile.TemporaryDirectory(prefix="satchel-") as tmp:
            top = safe_extract(backup, Path(tmp), require_toc=False)
            if top != ["WTF"]:
                raise AddonError("That file isn't a Satchel WTF backup.")
            if inst.wtf_dir.exists():
                inst.wtf_dir.rename(moved)
            shutil.move(str(Path(tmp) / "WTF"), str(inst.wtf_dir))
        return moved

    def _rotate(self, d: Path, prefix: str) -> None:
        keep = max(1, int(self.settings.backup_retention))
        files = sorted(d.glob(f"{prefix}*.zip"), reverse=True)
        for old in files[keep:]:
            try:
                old.unlink()
            except OSError:
                pass


# ---------------------------------------------------------------------- helpers
def addon_roots(folders: list[str]) -> list[str]:
    """Group folders into addons: a folder named like another plus a suffix (EnhanceQoLBags,
    DataStore_Mails, ElvUI_Options) belongs to that addon. Returns the main folder names."""
    roots: list[str] = []
    for f in sorted(set(folders), key=lambda x: (len(x), x.lower())):
        if not any(f.lower().startswith(r.lower()) and len(r) >= 4 for r in roots):
            roots.append(f)
    return sorted(roots, key=str.lower)


def _main_folder(folders: list[str], name: str) -> str:
    """The folder that stands for the whole addon: the one named like it, or else the one
    most other folders are named after (Altoholic for Altoholic_*, not AddonFactory)."""
    squashed = "".join(c for c in name.lower() if c.isalnum())
    for f in folders:
        if "".join(c for c in f.lower() if c.isalnum()) == squashed:
            return f
    return max(folders, key=lambda f: (sum(1 for g in folders if g.lower().startswith(f.lower())),
                                       -len(f)))


def count_addons(folders: list[str]) -> int:
    return len(addon_roots(folders))


def _rmtree(path: Path) -> None:
    def retry(func, p, _exc):
        os.chmod(p, stat.S_IWRITE)   # read-only files on Windows
        func(p)
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=retry)
    else:
        shutil.rmtree(path, onerror=retry)


def safe_extract(zpath: Path, dest: Path, require_toc: bool = True) -> list[str]:
    """Extract a zip safely and return its top-level addon folders.

    Rejects absolute paths, '..' segments, symlinks and loose top-level files that
    could land outside Interface/AddOns. Strips one wrapper folder if present.
    """
    try:
        z = zipfile.ZipFile(zpath)
    except zipfile.BadZipFile as e:
        raise AddonError("The downloaded file is not a valid zip archive.") from e
    with z:
        members = []
        total = 0
        for info in z.infolist():
            name = info.filename.replace("\\", "/")
            if name.startswith("__MACOSX/") or name.endswith(".DS_Store"):
                continue
            p = PurePosixPath(name)
            if p.is_absolute() or ".." in p.parts or (len(name) > 1 and name[1] == ":"):
                raise AddonError(f"Unsafe path in archive: {name}")
            if stat.S_ISLNK(info.external_attr >> 16):
                raise AddonError(f"Archive contains a symlink: {name}")
            total += info.file_size
            if total > 2 * 1024 ** 3:
                raise AddonError("Archive expands to more than 2 GB; refusing to extract.")
            members.append((info, p))
        if not members:
            raise AddonError("The archive is empty.")

        tops = {p.parts[0] for _, p in members}
        strip = 0
        if require_toc and len(tops) == 1:
            only = next(iter(tops))
            has_toc_here = any(len(p.parts) == 2 and p.suffix.lower() == ".toc" for _, p in members)
            if not has_toc_here and any(len(p.parts) == 3 and p.suffix.lower() == ".toc" for _, p in members):
                strip = 1  # wrapper folder like "MyAddon-1.2/MyAddon/MyAddon.toc"
        dest.mkdir(parents=True, exist_ok=True)
        folders: set[str] = set()
        for info, p in members:
            parts = p.parts[strip:]
            if not parts:
                continue
            if len(parts) == 1 and not info.is_dir():
                continue  # ignore loose README/LICENSE files at the top level
            folders.add(parts[0])
            target = dest.joinpath(*parts)
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as src, open(target, "wb") as out:
                shutil.copyfileobj(src, out)
    if require_toc:
        bad = [f for f in folders if not any(x.suffix.lower() == ".toc" for x in (dest / f).iterdir())]
        if bad and len(bad) == len(folders):
            raise AddonError("The archive doesn't contain any WoW addon folders (.toc files).")
    return sorted(folders)
