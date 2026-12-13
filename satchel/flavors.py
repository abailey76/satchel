"""Game flavors (Retail, Classic variants) and how to recognise them."""

from __future__ import annotations

from enum import Enum


class Flavor(str, Enum):
    RETAIL = "retail"
    CLASSIC_ERA = "classic_era"      # Vanilla / Season of Discovery / Hardcore
    ANNIVERSARY = "anniversary"      # TBC Anniversary realms
    CLASSIC = "classic"              # Current progression Classic (Mists at time of writing)
    FOREVER = "forever"              # "WoW Forever" (game version 1.60.x)
    TITAN = "titan"                  # "Titan Reforged" (game version 3.80.x)

    @property
    def label(self) -> str:
        return {
            Flavor.RETAIL: "Retail",
            Flavor.CLASSIC_ERA: "Classic Era",
            Flavor.ANNIVERSARY: "Anniversary",
            Flavor.CLASSIC: "Classic (progression)",
            Flavor.FOREVER: "WoW Forever",
            Flavor.TITAN: "Titan Reforged",
        }[self]


# Install subfolder → flavor. Blizzard adds new ones occasionally; unknown ones
# fall back to guessing from the version in .build.info.
SUBFOLDER_FLAVORS: dict[str, Flavor] = {
    "_retail_": Flavor.RETAIL,
    "_ptr_": Flavor.RETAIL,
    "_xptr_": Flavor.RETAIL,
    "_beta_": Flavor.RETAIL,
    "_alpha_": Flavor.RETAIL,
    "_classic_era_": Flavor.CLASSIC_ERA,
    "_classic_era_ptr_": Flavor.CLASSIC_ERA,
    "_anniversary_": Flavor.ANNIVERSARY,
    "_classic_": Flavor.CLASSIC,
    "_classic_ptr_": Flavor.CLASSIC,
    "_classic_beta_": Flavor.CLASSIC,
    "_forever_": Flavor.FOREVER,
}

# TOC filename suffixes the client looks for, in preference order.
# See https://warcraft.wiki.gg/wiki/TOC_format#Multiple_client_flavors
TOC_SUFFIXES: dict[Flavor, tuple[str, ...]] = {
    Flavor.RETAIL: ("Mainline",),
    Flavor.CLASSIC_ERA: ("Vanilla", "Classic"),
    Flavor.ANNIVERSARY: ("TBC", "BCC", "Classic"),
    Flavor.CLASSIC: ("Mists", "Classic"),
    Flavor.FOREVER: ("Forever", "Camelot", "Classic"),
    Flavor.TITAN: ("Titan", "Wrath", "WOTLKC", "Classic"),
}


def parse_version(version: str) -> int:
    """'11.0.7' → 110007. Interface numbers in TOCs use the same encoding."""
    parts = [int(p) for p in version.strip().split(".")[:3] if p.isdigit()]
    while len(parts) < 3:
        parts.append(0)
    major, minor, patch = parts
    return major * 10000 + minor * 100 + patch


def flavor_for_version(version: int) -> Flavor | None:
    """Map a game version number (e.g. 110007) to a flavor."""
    if 16000 <= version < 20000:
        return Flavor.FOREVER
    if 11300 <= version < 16000:
        return Flavor.CLASSIC_ERA
    if 20500 <= version < 30000:
        return Flavor.ANNIVERSARY
    if 38000 <= version < 40000:
        return Flavor.TITAN
    if 50500 <= version < 60000:
        return Flavor.CLASSIC
    # Older classic generations (Wrath/Cata Classic) are no longer live; treat as classic.
    # They're filtered out as outdated by the catalogue's "current version" check.
    if 30400 <= version < 50000:
        return Flavor.CLASSIC
    if version >= 60000:
        return Flavor.RETAIL
    return None


def flavor_for_version_string(version: str) -> Flavor | None:
    try:
        return flavor_for_version(parse_version(version))
    except ValueError:
        return None


def current_line(version: int, flavor: Flavor) -> int:
    """The part of a version that identifies the live game line.

    Retail patches within an expansion (12.0, 12.1) are all current, so only the major
    number counts. Classic lines are identified by major.minor (1.15, 2.5, 5.5).
    """
    return version // 10000 if flavor == Flavor.RETAIL else version // 100


def current_flavors(game_versions: list[str], current: dict[Flavor, int]) -> list[str]:
    """Flavors an addon supports *now*, given the live line of each flavor."""
    out: set[str] = set()
    for v in game_versions:
        try:
            num = parse_version(v)
        except ValueError:
            continue
        f = flavor_for_version(num)
        if f and f in current and current_line(num, f) >= current[f]:
            out.add(f.value)
    return sorted(out)
