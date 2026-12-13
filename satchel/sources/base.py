from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from ..flavors import Flavor
from ..net import Http


@dataclass
class RemoteAddon:
    source: str                 # "tukui" | "wowi"
    id: str                     # stable ID within the source
    name: str
    version: str = ""
    author: str = ""
    summary: str = ""
    download_url: str = ""
    web_url: str = ""
    updated: float = 0.0        # unix seconds
    downloads: int = 0
    flavors: list[str] = field(default_factory=list)   # flavors supported now; empty = unknown
    game_versions: list[str] = field(default_factory=list)  # raw versions the source lists
    folders: list[str] = field(default_factory=list)   # top-level folders in the zip
    md5: str = ""
    sha256: str = ""
    changelog: str = ""         # text, or a URL for sources that only link one

    @property
    def key(self) -> str:
        return f"{self.source}:{self.id}"

    def supports(self, flavor: Flavor) -> bool | None:
        """True/False if known, None if the source didn't say."""
        if not self.flavors:
            # Versions listed but none current → outdated, not unknown.
            return False if self.game_versions else None
        return flavor.value in self.flavors

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "RemoteAddon":
        known = cls.__dataclass_fields__.keys()
        return cls(**{k: v for k, v in d.items() if k in known})


class Source:
    id: str = ""
    name: str = ""

    def __init__(self, http: Http) -> None:
        self.http = http

    def fetch_catalog(self) -> list[RemoteAddon]:
        raise NotImplementedError

    def resolve(self, ids: list[str], catalog: dict[str, RemoteAddon],
                flavor: Flavor | None = None) -> dict[str, RemoteAddon]:
        """Fetch fresh details for the given IDs (used for update checks and installs).
        `flavor` lets sources that ship separate files per game version pick the right one."""
        raise NotImplementedError

    def id_from_url(self, url: str) -> str | None:
        return None
