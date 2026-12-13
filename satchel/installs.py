"""Find World of Warcraft installations on Windows and macOS."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

from .flavors import SUBFOLDER_FLAVORS, Flavor, flavor_for_version_string


@dataclass(frozen=True)
class Installation:
    path: Path          # e.g. C:\Program Files (x86)\World of Warcraft\_retail_
    flavor: Flavor
    product: str        # subfolder name, e.g. _retail_

    @property
    def addons_dir(self) -> Path:
        return self.path / "Interface" / "AddOns"

    @property
    def wtf_dir(self) -> Path:
        return self.path / "WTF"

    @property
    def label(self) -> str:
        return f"{self.flavor.label} — {self.path}"


def _read_build_info(root: Path) -> dict[str, str]:
    """Parse the launcher's .build.info (pipe-separated) → {product code: version}."""
    path = root / ".build.info"
    out: dict[str, str] = {}
    try:
        header, *rows = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except (OSError, ValueError):
        return out
    cols = [c.split("!")[0] for c in header.split("|")]
    for row in rows:
        if not row or row.startswith("#"):
            continue
        rec = dict(zip(cols, row.split("|")))
        if rec.get("Product") and rec.get("Version"):
            out[rec["Product"]] = rec["Version"]
    return out


def installation_from_path(path: Path) -> Installation | None:
    """Accept either a game subfolder (_retail_) or its Interface/AddOns folder."""
    path = Path(path)
    if path.name.lower() == "addons" and path.parent.name.lower() == "interface":
        path = path.parent.parent
    if not path.is_dir():
        return None
    name = path.name
    flavor = SUBFOLDER_FLAVORS.get(name)
    if flavor is None:
        # Unknown subfolder: guess from the launcher's version info.
        for version in _read_build_info(path.parent).values():
            guess = flavor_for_version_string(version)
            if guess:
                flavor = guess
                break
    if flavor is None:
        if not (path / "Interface").exists() and not (path / "WTF").exists():
            return None
        flavor = Flavor.RETAIL
    return Installation(path=path, flavor=flavor, product=name)


def _candidate_roots() -> list[Path]:
    roots: list[Path] = []
    if sys.platform == "win32":
        roots += _windows_registry_roots()
        for env in ("ProgramFiles(x86)", "ProgramFiles"):
            base = os.environ.get(env)
            if base:
                roots.append(Path(base) / "World of Warcraft")
        for drive in "CDEFG":
            roots.append(Path(f"{drive}:/World of Warcraft"))
            roots.append(Path(f"{drive}:/Games/World of Warcraft"))
    elif sys.platform == "darwin":
        roots.append(Path("/Applications/World of Warcraft"))
        roots.append(Path.home() / "Applications" / "World of Warcraft")
    return roots


def _windows_registry_roots() -> list[Path]:
    roots: list[Path] = []
    try:
        import winreg  # type: ignore[import-not-found]
    except ImportError:
        return roots
    keys = [
        r"SOFTWARE\WOW6432Node\Blizzard Entertainment\World of Warcraft",
        r"SOFTWARE\Blizzard Entertainment\World of Warcraft",
    ]
    for key in keys:
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as k:
                value, _ = winreg.QueryValueEx(k, "InstallPath")
        except OSError:
            continue
        p = Path(value)
        # InstallPath usually points at a flavor subfolder; we want its parent.
        roots.append(p.parent if p.name.startswith("_") else p)
    return roots


def detect_installations(extra_roots: list[Path] | None = None) -> list[Installation]:
    found: dict[Path, Installation] = {}
    for root in [*(extra_roots or []), *_candidate_roots()]:
        try:
            if not root.is_dir():
                continue
            children = list(root.iterdir())
        except OSError:
            continue
        for child in children:
            if child.is_dir() and child.name.startswith("_") and child.name.endswith("_"):
                inst = installation_from_path(child)
                if inst:
                    found[inst.path.resolve()] = inst
    return sorted(found.values(), key=lambda i: (i.flavor.value, str(i.path)))
