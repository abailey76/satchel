"""Offline tests: a fake HTTP layer serves canned API responses and zip files."""

from __future__ import annotations

import hashlib
import io
import os
import zipfile
from pathlib import Path

import pytest

os.environ.setdefault("SATCHEL_HOME", "/tmp/satchel-test-home")

from satchel.config import Settings, SettingsStore
from satchel.flavors import Flavor, flavor_for_version_string, parse_version
from satchel.installs import detect_installations, installation_from_path
from satchel.manager import AddonError, Manager, safe_extract
from satchel.net import Digests, NetworkBlocked, host_allowed
from satchel.state import StateStore
from satchel.toc import pick_toc, scan_addons_dir


def make_zip(files: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, content in files.items():
            z.writestr(name, content)
    return buf.getvalue()


ELVUI_V1 = make_zip({
    "ElvUI/ElvUI_Mainline.toc": "## Interface: 110207\n## Title: |cff1784d1ElvUI|r\n## Version: 13.90\n",
    "ElvUI_Options/ElvUI_Options_Mainline.toc": "## Title: ElvUI Options\n## Version: 13.90\n## Dependencies: ElvUI\n",
    "ElvUI_Libraries/ElvUI_Libraries_Mainline.toc": "## Title: ElvUI Libraries\n",
})
ELVUI_V2 = make_zip({
    "ElvUI/ElvUI_Mainline.toc": "## Title: ElvUI\n## Version: 13.91\n",
    "ElvUI_Options/ElvUI_Options_Mainline.toc": "## Title: ElvUI Options\n## Version: 13.91\n",
})
WOWI_ZIP = make_zip({
    "Wrapper-1.0/Bagnon/Bagnon.toc": "## Title: Bagnon\n## Version: 1.0\n## X-WoWI-ID: 4459\n",
    "Wrapper-1.0/Bagnon/core.lua": "-- hi",
})
WOWI_MD5 = hashlib.md5(WOWI_ZIP).hexdigest()


class FakeHttp:
    def __init__(self):
        self.log = []
        self.offline = False
        self.tukui_version = "13.90"
        self.wowi_md5 = WOWI_MD5

    def get_json(self, url):
        if self.offline:
            raise NetworkBlocked("offline")
        self.log.append(url)
        if url.endswith("/v1/addons"):
            return [{
                "id": 2, "slug": "elvui", "name": "ElvUI", "author": "Elv", "version": self.tukui_version,
                "url": f"https://api.tukui.org/v1/download/elvui-{self.tukui_version}.zip",
                "web_url": "https://tukui.org/elvui", "patch": ["11.2.7"], "last_update": "2026-11-30",
                "small_desc": "UI replacement", "directories": ["ElvUI", "ElvUI_Options", "ElvUI_Libraries"],
                "changelog_url": "https://api.tukui.org/v1/changelog/elvui",
            }]
        if url.endswith("filelist.json"):
            return [
                {"UID": "4459", "UIName": "Bagnon", "UIVersion": "1.0", "UIAuthorName": "Jaliborc",
                 "UIDate": 1700000000000, "UIDownloadTotal": "999", "UIDir": ["Bagnon"],
                 "UICompatibility": [{"version": "11.2.7", "name": "x"}],
                 "UIFileInfoURL": "https://www.wowinterface.com/downloads/info4459"},
                {"UID": "1", "UIName": "OldClassicThing", "UIVersion": "1", "UIDate": 0,
                 "UIDownloadTotal": "5", "UIDir": ["OCT"], "UICompatibility": [{"version": "1.15.8"}]},
            ]
        if "filedetails/" in url:
            return [{"UID": "4459", "UIName": "Bagnon", "UIVersion": "1.0", "UIDate": 1700000000000,
                     "UIDownload": "https://cdn.wowinterface.com/downloads/getfile.php?id=4459",
                     "UIMD5": self.wowi_md5, "UIPending": "0", "UIDescription": "[b]Bags[/b]",
                     "UIChangeLog": "stuff"}]
        raise AssertionError(url)

    def download(self, url, dest, progress=None):
        self.log.append(url)
        if "elvui-13.90" in url:
            data = ELVUI_V1
        elif "elvui-13.91" in url:
            data = ELVUI_V2
        else:
            data = WOWI_ZIP
        Path(dest).write_bytes(data)
        return Digests(hashlib.md5(data).hexdigest(), hashlib.sha256(data).hexdigest())


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("SATCHEL_HOME", str(tmp_path / "home"))
    wow = tmp_path / "World of Warcraft"
    retail = wow / "_retail_"
    (retail / "Interface" / "AddOns").mkdir(parents=True)
    (retail / "WTF" / "Account").mkdir(parents=True)
    (retail / "WTF" / "Config.wtf").write_text("SET x 1")
    (wow / "_classic_era_" / "Interface" / "AddOns").mkdir(parents=True)
    store = SettingsStore(tmp_path / "home" / "settings.json")
    store.settings.enabled_sources = ["tukui", "wowi"]
    http = FakeHttp()
    mgr = Manager(store, StateStore(tmp_path / "home" / "state.json"), http=http)
    inst = installation_from_path(retail)
    return mgr, inst, http, wow


def test_versions():
    assert parse_version("11.0.7") == 110007
    assert flavor_for_version_string("11.2.7") == Flavor.RETAIL
    assert flavor_for_version_string("1.15.8") == Flavor.CLASSIC_ERA
    assert flavor_for_version_string("2.5.5") == Flavor.ANNIVERSARY
    assert flavor_for_version_string("5.5.1") == Flavor.CLASSIC


def test_allowlist():
    assert host_allowed("https://api.tukui.org/v1/addons")
    assert host_allowed("https://cdn.wowinterface.com/x.zip")
    assert not host_allowed("http://api.tukui.org/v1/addons")          # no plain http
    assert not host_allowed("https://evil-tukui.org/x")
    assert not host_allowed("https://tukui.org.evil.com/x")
    assert not host_allowed("https://www.google-analytics.com/collect")


def test_detect_and_flavors(env):
    mgr, inst, http, wow = env
    found = detect_installations([wow])
    assert {i.flavor for i in found} == {Flavor.RETAIL, Flavor.CLASSIC_ERA}
    assert installation_from_path(inst.addons_dir).path == inst.path


def test_toc_selection(tmp_path):
    d = tmp_path / "Foo"
    d.mkdir()
    (d / "Foo.toc").write_text("## Title: generic")
    (d / "Foo_Vanilla.toc").write_text("## Title: vanilla")
    assert pick_toc(d, Flavor.CLASSIC_ERA).name == "Foo_Vanilla.toc"
    assert pick_toc(d, Flavor.RETAIL).name == "Foo.toc"


def test_search_is_local_and_flavor_filtered(env):
    mgr, inst, http, wow = env
    mgr.catalog.refresh(force=True)
    n = len(http.log)
    assert [a.name for a in mgr.catalog.search("bag", Flavor.RETAIL)] == ["Bagnon"]
    assert mgr.catalog.search("OldClassic", Flavor.RETAIL) == []
    assert len(mgr.catalog.search("OldClassic", Flavor.CLASSIC_ERA)) == 1
    assert len(http.log) == n, "searching must not hit the network"


def test_install_update_rollback_remove(env):
    mgr, inst, http, wow = env
    mgr.catalog.refresh(force=True)
    elv = mgr.catalog.get("tukui:elvui")
    rec = mgr.install(inst, elv)
    assert rec.folders == ["ElvUI", "ElvUI_Libraries", "ElvUI_Options"]
    rows = {r.name: r for r in mgr.installed(inst)}
    assert rows["ElvUI"].managed and rows["ElvUI"].version == "13.90"

    assert mgr.check_updates(inst) == {}
    http.tukui_version = "13.91"
    updates = mgr.check_updates(inst)
    assert list(updates) == ["tukui:elvui"]
    assert mgr.update_all(inst, updates) == []
    assert mgr.wtf_backups(inst), "WTF should be backed up before updating"
    rec = mgr.state.managed(inst.path)["tukui:elvui"]
    assert rec.version == "13.91"
    assert not (inst.addons_dir / "ElvUI_Libraries").exists(), "folder dropped by update is removed"

    assert mgr.rollback(inst, "tukui:elvui") == "13.90"
    assert (inst.addons_dir / "ElvUI_Libraries").exists()
    assert mgr.state.managed(inst.path)["tukui:elvui"].pinned

    row = next(r for r in mgr.installed(inst) if r.managed)
    mgr.remove(inst, row)
    assert not (inst.addons_dir / "ElvUI").exists()
    assert mgr.state.managed(inst.path) == {}


def test_wowi_md5_and_wrapper_folder(env):
    mgr, inst, http, wow = env
    mgr.catalog.refresh(force=True)
    bag = mgr.catalog.get("wowi:4459")
    rec = mgr.install(inst, bag)
    assert rec.folders == ["Bagnon"]
    assert (inst.addons_dir / "Bagnon" / "core.lua").exists()

    http.wowi_md5 = "0" * 32
    mgr.state.remove(inst.path, "wowi:4459")
    with pytest.raises(AddonError, match="checksum"):
        mgr.install(inst, mgr.catalog.get("wowi:4459"))


def test_identify_and_adopt(env):
    mgr, inst, http, wow = env
    for name, toc in [("ElvUI", "## Version: 13.80"), ("ElvUI_Options", ""), ("ElvUI_Libraries", ""),
                      ("Bagnon", "## X-WoWI-ID: 4459\n## Version: 0.9"), ("MyOwnAddon", "")]:
        d = inst.addons_dir / name
        d.mkdir()
        (d / f"{name}.toc").write_text(f"## Title: {name}\n{toc}\n")
    mgr.catalog.refresh(force=True)
    matches = {a.key: f for f, a in mgr.identify(inst)}
    assert set(matches) == {"tukui:elvui", "wowi:4459"}
    assert sorted(matches["tukui:elvui"]) == ["ElvUI", "ElvUI_Libraries", "ElvUI_Options"]
    for f, a in mgr.identify(inst):
        mgr.adopt(inst, f, a)
    rows = {r.name: r for r in mgr.installed(inst)}
    assert rows["MyOwnAddon"].managed is None
    assert rows["ElvUI"].version == "13.80"
    assert "tukui:elvui" in mgr.check_updates(inst)


def test_conflicting_folders_refused(env):
    mgr, inst, http, wow = env
    mgr.catalog.refresh(force=True)
    mgr.install(inst, mgr.catalog.get("wowi:4459"))
    from satchel.sources import RemoteAddon
    impostor = RemoteAddon(source="tukui", id="elvui", name="Impostor", version="13.90",
                           download_url="https://api.tukui.org/v1/download/bagnon-clash.zip")
    http.download = lambda url, dest, progress=None: (Path(dest).write_bytes(WOWI_ZIP), Digests("", ""))[1]
    with pytest.raises(AddonError, match="owned by Bagnon"):
        mgr.install(inst, impostor)


def test_missing_dependency_warning(env):
    mgr, inst, http, wow = env
    d = inst.addons_dir / "Child"
    d.mkdir()
    (d / "Child.toc").write_text("## Title: Child\n## Dependencies: Parent, Blizzard_Thing\n")
    row = mgr.installed(inst)[0]
    assert "Parent" in row.missing_deps


@pytest.mark.parametrize("bad", ["../evil.lua", "/abs/evil.lua", "C:/evil.lua", "a/../../evil.lua"])
def test_zip_slip_rejected(tmp_path, bad):
    z = tmp_path / "x.zip"
    z.write_bytes(make_zip({"Ok/Ok.toc": "", bad: "x"}))
    with pytest.raises(AddonError):
        safe_extract(z, tmp_path / "out")


def test_wtf_restore_keeps_current(env):
    mgr, inst, http, wow = env
    b = mgr.backup_wtf(inst)
    (inst.wtf_dir / "Config.wtf").write_text("SET x 2")
    moved = mgr.restore_wtf(inst, b)
    assert (inst.wtf_dir / "Config.wtf").read_text() == "SET x 1"
    assert (moved / "Config.wtf").read_text() == "SET x 2"


def test_offline_mode_blocks_real_http(tmp_path):
    from satchel.net import Http
    h = Http(is_offline=lambda: True)
    with pytest.raises(NetworkBlocked):
        h.get_json("https://api.tukui.org/v1/addons")
    assert h.log[-1].status.startswith("blocked")


def test_non_allowlisted_host_blocked():
    from satchel.net import Http
    h = Http()
    with pytest.raises(NetworkBlocked):
        h.get_json("https://example.com/track")


def test_settings_roundtrip(tmp_path):
    s = SettingsStore(tmp_path / "s.json")
    s.settings.offline_mode = True
    s.save()
    assert SettingsStore(tmp_path / "s.json").settings.offline_mode is True
    assert Settings().check_updates_on_launch is False


def test_outdated_addons_hidden_and_new_flavors(env, monkeypatch):
    from satchel.catalog import Catalog
    from satchel.flavors import current_flavors
    from satchel.sources import RemoteAddon
    assert flavor_for_version_string("1.60.1") == Flavor.FOREVER
    assert flavor_for_version_string("3.80.2") == Flavor.TITAN
    assert flavor_for_version_string("1.15.9") == Flavor.CLASSIC_ERA
    cur = {Flavor.RETAIL: 12, Flavor.CLASSIC: 505}
    assert current_flavors(["12.1.7", "4.4.2"], cur) == ["retail"]   # Cata Classic is over
    assert current_flavors(["12.0.1"], cur) == ["retail"]            # any patch of the expansion
    assert current_flavors(["6.0.3"], cur) == []

    mgr, inst, http, wow = env
    monkeypatch.setattr(Catalog, "MIN_ADDONS_FOR_CURRENT", 2)
    cat = mgr.catalog
    import time as _t
    adds = [RemoteAddon("wowi", str(i), f"Live{i}", game_versions=["12.1.7"], updated=_t.time()) for i in range(3)]
    adds.append(RemoteAddon("wowi", "old", "AncientThing", game_versions=["6.0.3", "7.3.0"], updated=0))
    adds.append(RemoteAddon("wowi", "typo", "TypoThing", game_versions=["13.0.0"], updated=_t.time()))
    adds.append(RemoteAddon("wowi", "nocompat-old", "Mystery", updated=0))
    adds.append(RemoteAddon("wowi", "nocompat-new", "FreshMystery", updated=_t.time()))
    for a in adds:
        cat.addons[a.key] = a
    cat._recompute_flavors()
    assert cat.current[Flavor.RETAIL] == 12, "one addon listing 13.0 must not move the live line"
    names = {a.name for a in cat.search("", Flavor.RETAIL)}
    assert {"Live0", "TypoThing", "FreshMystery"} <= names
    assert "AncientThing" not in names and "Mystery" not in names
    assert "AncientThing" in {a.name for a in cat.search("", Flavor.RETAIL, include_outdated=True)}
    assert cat.get("wowi:old").supports(Flavor.RETAIL) is False


# ---- Real API response samples captured on 2026-12-13 -------------------------------
FIX = Path(__file__).parent / "fixtures"


class RecordedHttp:
    def get_json(self, url):
        import json
        if url.endswith("/v1/addons"):
            return json.loads((FIX / "tukui_addons_sample.json").read_text())
        if url.endswith("filelist.json"):
            return json.loads((FIX / "wowi_filelist_sample.json").read_text())
        if "filedetails/" in url:
            return json.loads((FIX / "wowi_filedetails_sample.json").read_text())
        raise AssertionError(url)


def test_parses_real_responses(tmp_path):
    from satchel.catalog import Catalog
    from satchel.sources import TukuiSource, WowiSource
    from satchel.net import host_allowed
    h = RecordedHttp()
    srcs = {"tukui": TukuiSource(h), "wowi": WowiSource(h)}
    cat = Catalog(srcs, directory=tmp_path)
    cat.refresh(force=True)
    elv = cat.get("tukui:elvui")
    assert elv.version == "16.04" and elv.folders == ["ElvUI", "ElvUI_Libraries", "ElvUI_Options"]
    assert {"retail", "forever", "classic", "classic_era", "anniversary"} <= set(elv.flavors)
    assert host_allowed(elv.download_url)
    tom = cat.get("wowi:7032")
    assert "titan" in tom.flavors and "retail" in tom.flavors
    assert cat.get("wowi:24994").supports(Flavor.CLASSIC_ERA) is False   # Questie: last listed for 1.13
    assert cat.get("wowi:3897").supports(Flavor.RETAIL) is None          # no compatibility data
    assert "FlightMap" not in {a.name for a in cat.search("", Flavor.RETAIL)}  # unknown and 2010
    fresh = srcs["wowi"].resolve(["7032", "11190"], cat.addons)
    assert fresh["11190"].md5 == "9a64650b929385dbc2a881d377b77722"
    assert host_allowed(fresh["11190"].download_url)
    assert fresh["11190"].folders == ["Bartender4"]      # merged from the list entry
    assert "[B]" not in fresh["11190"].summary


def test_ssl_context_prefers_system_trust_store(monkeypatch):
    import ssl
    import sys
    import types
    from satchel import net
    made = {}

    class FakeCtx(ssl.SSLContext):
        pass

    fake = types.SimpleNamespace(SSLContext=lambda proto: made.setdefault("ctx", FakeCtx(proto)))
    monkeypatch.setitem(sys.modules, "truststore", fake)
    assert net.make_ssl_context() is made["ctx"]


def test_certificate_failure_message():
    import ssl
    import urllib.error
    from satchel.net import _describe
    err = ssl.SSLCertVerificationError("certificate verify failed")
    err.verify_message = "unable to get local issuer certificate"
    msg = _describe("https://api.tukui.org/v1/addons", urllib.error.URLError(err))
    assert "Couldn't verify the secure connection to api.tukui.org" in msg
