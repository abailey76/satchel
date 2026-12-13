"""Which addons Satchel manages in each installation."""

from __future__ import annotations

import json
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .paths import app_data_dir


@dataclass
class ManagedAddon:
    source: str
    id: str
    name: str
    version: str
    folders: list[str]
    author: str = ""
    web_url: str = ""
    installed_at: float = field(default_factory=time.time)
    remote_updated: float = 0.0
    pinned: bool = False        # pinned = never offered updates

    @property
    def key(self) -> str:
        return f"{self.source}:{self.id}"


class StateStore:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (app_data_dir() / "state.json")
        self._lock = threading.RLock()
        self._data: dict[str, dict[str, ManagedAddon]] = self._load()

    def _load(self) -> dict[str, dict[str, ManagedAddon]]:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        out: dict[str, dict[str, ManagedAddon]] = {}
        known = ManagedAddon.__dataclass_fields__.keys()
        for inst, addons in raw.get("installations", {}).items():
            out[inst] = {}
            for key, rec in addons.items():
                try:
                    out[inst][key] = ManagedAddon(**{k: v for k, v in rec.items() if k in known})
                except TypeError:
                    continue
        return out

    def _save(self) -> None:
        payload = {"installations": {i: {k: asdict(a) for k, a in m.items()} for i, m in self._data.items()}}
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    @staticmethod
    def _k(inst_path: Path) -> str:
        return str(Path(inst_path).resolve())

    def managed(self, inst_path: Path) -> dict[str, ManagedAddon]:
        with self._lock:
            return dict(self._data.get(self._k(inst_path), {}))

    def put(self, inst_path: Path, addon: ManagedAddon) -> None:
        with self._lock:
            self._data.setdefault(self._k(inst_path), {})[addon.key] = addon
            self._save()

    def remove(self, inst_path: Path, key: str) -> None:
        with self._lock:
            self._data.get(self._k(inst_path), {}).pop(key, None)
            self._save()
