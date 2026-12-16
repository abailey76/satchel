"""Identify unmanaged addons on a real AddOns folder (72 folders, 2026-12-16), against the live
Tukui, WoWInterface and GitHub data from that day.

The folder layout, titles, versions and WoWInterface IDs come from the TOC files; the source data
is the subset of each list that matches those folders.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from satchel.config import SettingsStore
from satchel.installs import installation_from_path
from satchel.manager import Manager, addon_roots
from satchel.net import Response
from satchel.state import StateStore
from satchel.versions import is_newer

FIX = Path(__file__).parent / "fixtures"
ADDONS = json.loads((FIX / "real_addons_2026-12-16.json").read_text(encoding="utf-8"))


class Recorded:
    log: list = []

    def get_json(self, url):
        if url.endswith("/v1/addons"):
            return json.loads((FIX / "tukui_addons_2026-12-16.json").read_text())
        if url.endswith("filelist.json"):
            return json.loads((FIX / "wowi_filelist_matches_2026-12-16.json").read_text())
        raise AssertionError(url)

    def get_text(self, url):
        return (FIX / "github_catalogue_2026-12-16.csv").read_text(encoding="utf-8")

    def request(self, url, headers=None, max_bytes=0):
        return Response(404, {}, b"")


@pytest.fixture
def result(tmp_path, monkeypatch):
    monkeypatch.setenv("SATCHEL_HOME", str(tmp_path / "home"))
    retail = tmp_path / "World of Warcraft" / "_retail_"
    for folder, meta in ADDONS.items():
        d = retail / "Interface" / "AddOns" / folder
        d.mkdir(parents=True)
        lines = [f"## Title: {meta.get('title', folder)}"]
        if meta.get("version"):
            lines.append(f"## Version: {meta['version']}")
        if meta.get("wowi"):
            lines.append(f"## X-WoWI-ID: {meta['wowi']}")
        (d / f"{folder}.toc").write_text("\n".join(lines) + "\n", encoding="utf-8")
    store = SettingsStore(tmp_path / "home" / "s.json")
    m = Manager(store, StateStore(tmp_path / "home" / "st.json"), http=Recorded())
    m.catalog.refresh(force=True)
    matches = m.identify(installation_from_path(retail))
    return {a.name: (a, f) for f, a in matches}, m.identify_skipped, m.identify_unfound


def test_up_to_date_copies_are_offered(result):
    found, _, _ = result
    assert set(found) == {"BugSack", "Enhance QoL", "GatherMate2", "Sexy Reputation", "TomTom", "ElvUI",
                          "Pawn", "AlreadyKnown", "GatherMate2_Data", "MogIt"}
    assert len(found["Enhance QoL"][1]) == 20 and len(found["GatherMate2"][1]) == 4
    assert found["Pawn"][0].id == "7296"                 # not the 2010 "Pawn(zhTW)" upload
    assert found["Sexy Reputation"][0].id == "23129"     # not the 2012 "continued" fork


def test_old_undated_upload_doesnt_block_current_github_copy(result):
    """WoWInterface's AlreadyKnown is from 2012 and lists no game versions; it used to be
    offered (and its version 121210 would have looked newer). The current GitHub copy wins."""
    found, skipped, _ = result
    assert found["AlreadyKnown"][0].key == "github:ahakola/AlreadyKnown"
    assert "Already Known" not in [n for n, _, _ in skipped]


def test_outdated_only_addons_are_explained_by_their_installed_names(result):
    _, skipped, _ = result
    reasons = {n: r for n, _, r in skipped}
    assert set(reasons) == {"Altoholic by Thaoky", "TipTac", "Auctionator", "Postal", "RareScanner"}
    assert reasons["Auctionator"].startswith("Only found as “Auctionator ClassicFix”")
    assert "2020-11-04" in reasons["TipTac"] and "made for 9.0.1" in reasons["TipTac"]
    tiptac_folders = next(f for n, f, _ in skipped if n == "TipTac")
    assert len(tiptac_folders) == 4                      # one entry, not one per TipTac upload


def test_addons_on_no_source_are_listed(result):
    _, _, unfound = result
    assert unfound == ["!BugGrabber", "Leatrix_Plus", "Plumber", "ZerethMortisPuzzleHelper"]


def test_every_folder_is_accounted_for(result):
    found, skipped, unfound = result
    covered = {f.lower() for a, fs in found.values() for f in fs} | {f.lower() for _, fs, _ in skipped for f in fs}
    leftover = [f for f in ADDONS if f.lower() not in covered]
    assert addon_roots(leftover) == unfound


def test_different_numbering_isnt_mistaken_for_newer():
    # 121210 (a 2012 date-style version) vs 359, where the installed copy is far newer.
    assert not is_newer("121210", 1355099174, "359", 1797424549)
    # A genuinely newer release still counts.
    assert is_newer("13.30.2", 1797366165, "13.30.0", 1797334071)
