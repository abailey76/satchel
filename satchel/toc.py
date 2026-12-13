"""Read addon .toc files to find out what is installed."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from .flavors import TOC_SUFFIXES, Flavor

_COLOR_CODES = re.compile(r"\|c[0-9a-fA-F]{8}|\|r|\|T[^|]*\|t|\|A[^|]*\|a")


@dataclass
class TocInfo:
    folder: str
    title: str
    version: str = ""
    author: str = ""
    notes: str = ""
    interface: list[int] = field(default_factory=list)
    dependencies: list[str] = field(default_factory=list)
    wowi_id: str = ""
    tukui_id: str = ""
    load_on_demand: bool = False


def clean_text(value: str) -> str:
    return _COLOR_CODES.sub("", value).strip()


def pick_toc(folder: Path, flavor: Flavor) -> Path | None:
    """Choose the .toc the game client would load for this flavor."""
    name = folder.name
    try:
        tocs = {p.name.lower(): p for p in folder.iterdir() if p.suffix.lower() == ".toc"}
    except OSError:
        return None
    for suffix in TOC_SUFFIXES[flavor]:
        for sep in ("_", "-"):
            hit = tocs.get(f"{name}{sep}{suffix}.toc".lower())
            if hit:
                return hit
    return tocs.get(f"{name}.toc".lower())


def parse_toc(path: Path) -> TocInfo:
    meta: dict[str, str] = {}
    try:
        text = path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        text = ""
    for line in text.splitlines()[:200]:
        if not line.startswith("##"):
            continue
        key, sep, value = line[2:].partition(":")
        if sep:
            meta.setdefault(key.strip().lower(), value.strip())

    def get(*keys: str) -> str:
        for k in keys:
            if meta.get(k):
                return meta[k]
        return ""

    interface: list[int] = []
    for part in get("interface").split(","):
        part = part.strip()
        if part.isdigit():
            interface.append(int(part))
    deps = [d.strip() for d in get("dependencies", "requireddeps", "dep").split(",") if d.strip()]
    folder = path.parent.name
    return TocInfo(
        folder=folder,
        title=clean_text(get("title")) or folder,
        version=clean_text(get("version")),
        author=clean_text(get("author")),
        notes=clean_text(get("notes")),
        interface=interface,
        dependencies=deps,
        wowi_id=get("x-wowi-id"),
        tukui_id=get("x-tukui-projectid"),
        load_on_demand=get("loadondemand") == "1",
    )


def scan_addons_dir(addons_dir: Path, flavor: Flavor) -> dict[str, TocInfo]:
    """Return {folder name: TocInfo} for every addon folder that has a loadable TOC."""
    result: dict[str, TocInfo] = {}
    if not addons_dir.is_dir():
        return result
    for child in sorted(addons_dir.iterdir(), key=lambda p: p.name.lower()):
        if not child.is_dir() or child.name.startswith("."):
            continue
        toc = pick_toc(child, flavor)
        if toc:
            result[child.name] = parse_toc(toc)
    return result
