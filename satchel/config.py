"""User settings, stored as a small JSON file in the app data folder."""

from __future__ import annotations

import json
import threading
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from .paths import app_data_dir


@dataclass
class Settings:
    # WoW installations the user has added or that were auto-detected and accepted.
    installations: list[str] = field(default_factory=list)
    selected_installation: str = ""
    # Which sources are enabled. Disabling one means Satchel never contacts it.
    enabled_sources: list[str] = field(default_factory=lambda: ["tukui", "wowi", "github"])
    # How long the downloaded addon catalogue is reused before refreshing (hours).
    catalog_ttl_hours: int = 24
    # Check for addon updates when the app starts. Off = no network traffic until you click.
    check_updates_on_launch: bool = False
    # Offline mode blocks every network request.
    offline_mode: bool = False
    # Back up the WTF folder (SavedVariables / settings) before updating addons.
    backup_wtf_before_update: bool = True
    # Keep a copy of replaced addon folders so an update can be rolled back.
    keep_addon_backups: bool = True
    backup_retention: int = 5
    # Ask before installing a WoWInterface addon into a Classic installation
    # (the WoWInterface API only reliably serves Retail files).
    warn_wowi_classic: bool = True
    # Show a one-time reminder that GitHub releases aren't reviewed by an addon site.
    warn_github_unreviewed: bool = True


class SettingsStore:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (app_data_dir() / "settings.json")
        self._lock = threading.Lock()
        self.settings = self._load()

    def _load(self) -> Settings:
        if not self.path.exists():
            return Settings()
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return Settings()
        known = {f.name for f in fields(Settings)}
        return Settings(**{k: v for k, v in raw.items() if k in known})

    def save(self) -> None:
        with self._lock:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(asdict(self.settings), indent=2), encoding="utf-8")
            tmp.replace(self.path)
