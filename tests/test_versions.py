"""Updates are only offered when the source's copy is newer, never just different.

Includes a reproduction of a real case (2026-12-16): Enhance QoL 13.30.0 and RareScanner
12.1.7.2 installed by another manager; WoWInterface had Enhance QoL 13.30.2 (current) and
RareScanner 9.2.5.1 (last updated 2022).
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from satchel.config import SettingsStore
from satchel.flavors import Flavor
from satchel.installs import installation_from_path
from satchel.manager import Manager
from satchel.state import ManagedAddon, StateStore
from satchel.versions import compare_versions, is_newer, numeric_version

FIX = Path(__file__).parent / "fixtures"
EQOL_FOLDERS = json.loads((FIX / "wowi_filelist_rarescanner_enhanceqol.json").read_text())[1]["UIDir"]


@pytest.mark.parametrize("v, expected", [
    ("13.30.2", (13, 30, 2)), ("v4.5.0-release", (4, 5)), ("bundle/v12.20.0+v1.1.14", (12, 20)),
    ("12.1.7.2", (12, 1, 7, 2)), ("r123", (123,)), ("@project-version@", None), ("", None),
])
def test_numeric_version(v, expected):
    assert numeric_version(v) == expected


def test_compare_versions():
    assert compare_versions("13.30.2", "13.30.0") == 1
    assert compare_versions("9.2.5.1", "12.1.7.2") == -1
    assert compare_versions("1.2.0", "1.2") == 0
    assert compare_versions("v430.1", "v429.9") == 1
    assert compare_versions("abc", "1.0") is None


def test_is_newer():
    assert is_newer("13.30.2", 0, "13.30.0", 0)
    assert not is_newer("9.2.5.1", 0, "12.1.7.2", 0)           # the RareScanner downgrade
    assert not is_newer("13.30.0", 0, "13.30.0", 0)
    assert is_newer("1.2-hotfix", 2_000_000, "1.2", 1_000_000)  # same numbers, newer date
    assert not is_newer("1.2-old", 1_000_000, "1.2", 2_000_000)
    assert not is_newer("1.2-x", 0, "1.2", 0)                   # same numbers, no dates
    assert is_newer("nightly", 0, "@project-version@", 0)       # nothing to go on: offer it


class RecordedWowi:
    log: list = []

    def get_json(self, url):
        name = "wowi_filelist_rarescanner_enhanceqol.json" if url.endswith("filelist.json") \
            else "wowi_filedetails_rarescanner_enhanceqol.json"
        return json.loads((FIX / name).read_text())


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("SATCHEL_HOME", str(tmp_path / "home"))
    retail = tmp_path / "World of Warcraft" / "_retail_"
    addons = retail / "Interface" / "AddOns"
    for folder in EQOL_FOLDERS:
        (addons / folder).mkdir(parents=True)
        version = "## Version: 13.30.0\n## X-WoWI-ID: 26888\n" if folder == "EnhanceQoL" else ""
        (addons / folder / f"{folder}.toc").write_text(f"## Title: {folder}\n{version}")
    (addons / "RareScanner").mkdir()
    (addons / "RareScanner" / "RareScanner.toc").write_text("## Title: RareScanner\n## Version: 12.1.7.2\n")
    (addons / "MyOwnThing").mkdir()
    (addons / "MyOwnThing" / "MyOwnThing.toc").write_text("## Title: MyOwnThing\n")
    store = SettingsStore(tmp_path / "home" / "s.json")
    store.settings.enabled_sources = ["wowi"]
    m = Manager(store, StateStore(tmp_path / "home" / "state.json"), http=RecordedWowi())
    m.catalog.refresh(force=True)
    return m, installation_from_path(retail)


def test_identify_skips_outdated_rarescanner_and_matches_enhanceqol(setup):
    m, inst = setup
    matches = m.identify(inst)
    assert [(a.name, len(f)) for f, a in matches] == [("Enhance QoL", 20)]
    assert len(m.identify_skipped) == 1
    name, folders, reason = m.identify_skipped[0]
    assert name == "RareScanner" and folders == ["RareScanner"]
    assert "outdated" in reason and "9.2.5.1" in reason and "2022" in reason


def test_identify_skips_source_older_than_installed(setup):
    m, inst = setup
    m.catalog.get("wowi:26365").flavors = ["retail"]      # pretend it still claims Retail support
    m.identify(inst)
    reasons = {n: r for n, _, r in m.identify_skipped}
    assert "older than the installed 12.1.7.2" in reasons["RareScanner"]


def test_update_offered_for_enhanceqol_but_never_a_downgrade(setup):
    m, inst = setup
    for folders, addon in m.identify(inst):
        m.adopt(inst, folders, addon)
    # Even if RareScanner had been adopted before this fix, the old copy isn't offered.
    m.state.put(inst.path, ManagedAddon("wowi", "26365", "RareScanner", "12.1.7.2", ["RareScanner"]))
    updates = m.check_updates(inst)
    assert {k: u.version for k, u in updates.items()} == {"wowi:26888": "13.30.2"}
    assert m.last_check == {"checked": 2, "pinned": 0, "unmanaged": 1}


def test_unmanaged_counted(setup):
    m, inst = setup
    assert m.check_updates(inst) == {}
    assert m.last_check["checked"] == 0 and m.last_check["unmanaged"] == 3


def test_count_addons_groups_modules():
    from satchel.manager import count_addons
    folders = ["Altoholic", "Altoholic_Agenda", "DataStore", "DataStore_Mails", "EnhanceQoL",
               "EnhanceQoLBags", "ElvUI", "ElvUI_Options", "Pawn", "TomTom", "!BugGrabber", "BugSack"]
    assert count_addons(folders) == 8
