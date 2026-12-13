from .base import RemoteAddon, Source
from .github import GithubSource
from .tukui import TukuiSource
from .wowi import WowiSource

ALL_SOURCES: dict[str, type[Source]] = {
    TukuiSource.id: TukuiSource,
    WowiSource.id: WowiSource,
    GithubSource.id: GithubSource,
}

__all__ = ["RemoteAddon", "Source", "TukuiSource", "WowiSource", "GithubSource", "ALL_SOURCES"]
