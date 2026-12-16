"""Deciding whether a version is actually newer.

Addon versions come in many shapes: "13.30.2", "v4.5.0-release", "12.1.7.2", tags like
"bundle/v12.20.0+v1.1.14", or a date such as "2025.12.01". Satchel compares the first run of
dot-separated numbers in each. When that can't settle it, release dates decide. An update is
only offered when the source's copy is actually newer, never just different.
"""

from __future__ import annotations

import re

_NUMS = re.compile(r"\d+(?:\.\d+)*")


def numeric_version(version: str) -> tuple[int, ...] | None:
    """The first run of dot-separated numbers, e.g. "v4.5.0-release" → (4, 5, 0)."""
    m = _NUMS.search(version or "")
    if not m:
        return None
    parts = [int(p) for p in m.group(0).split(".")]
    while len(parts) > 1 and parts[-1] == 0:   # 1.2.0 == 1.2
        parts.pop()
    return tuple(parts)


def compare_versions(a: str, b: str) -> int | None:
    """1 if a is newer, -1 if older, 0 if the numbers match, None if either has no number."""
    na, nb = numeric_version(a), numeric_version(b)
    if na is None or nb is None:
        return None
    return (na > nb) - (na < nb)


def is_newer(remote_version: str, remote_date: float, local_version: str, local_date: float) -> bool:
    """Should remote_version be offered as an update over local_version?

    remote_date is when the source published it; local_date is when the installed copy was
    published (or, failing that, when its files were written). Both are Unix seconds; 0 = unknown.
    """
    rv, lv = (remote_version or "").strip(), (local_version or "").strip()
    if not rv or rv == lv:
        return False
    cmp = compare_versions(rv, lv)
    if cmp is not None and cmp != 0:
        if cmp > 0 and remote_date and local_date and remote_date < local_date - 30 * 86400:
            # A "higher" number published well before the installed copy usually means the two
            # use different numbering (e.g. a date like 121210 against 359). Don't offer it.
            return False
        return cmp > 0
    # Same numbers but different text (e.g. "1.2" vs "1.2-hotfix"), or no numbers at all:
    # let the dates decide, with an hour's slack for clocks and upload delays.
    if remote_date and local_date:
        return remote_date > local_date + 3600
    # Nothing to compare against. A different, unrecognisable version is offered, as before.
    return cmp is None
