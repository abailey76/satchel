"""Where Satchel keeps its own files. Everything stays on this computer."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from . import APP_NAME


def app_data_dir() -> Path:
    """Per-user data folder. Override with SATCHEL_HOME (used by tests and portable mode)."""
    override = os.environ.get("SATCHEL_HOME")
    if override:
        base = Path(override)
    elif _portable_dir() is not None:
        base = _portable_dir()  # type: ignore[assignment]
    elif sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / APP_NAME
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support" / APP_NAME
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / APP_NAME.lower()
    base.mkdir(parents=True, exist_ok=True)
    return base


def _portable_dir() -> Path | None:
    """Portable mode: if a folder named 'satchel-data' sits next to the executable, use it."""
    exe_dir = Path(sys.executable if getattr(sys, "frozen", False) else sys.argv[0]).resolve().parent
    candidate = exe_dir / "satchel-data"
    return candidate if candidate.is_dir() else None


def cache_dir() -> Path:
    d = app_data_dir() / "cache"
    d.mkdir(parents=True, exist_ok=True)
    return d


def backups_dir() -> Path:
    d = app_data_dir() / "backups"
    d.mkdir(parents=True, exist_ok=True)
    return d
