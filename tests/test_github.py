"""GitHub source tests, using responses captured from the live GitHub API on 2026-12-13."""

from __future__ import annotations

import hashlib
import io
import json
import zipfile
from pathlib import Path

import pytest

from satchel.config import SettingsStore
from satchel.flavors import Flavor
from satchel.installs import installation_from_path
from satchel.manager import AddonError, Manager
from satchel.net import Digests, NetworkError, Response, host_allowed
from satchel.sources.github import GithubSource, pick_asset, pick_from_release_json
from satchel.state import StateStore

FIX = Path(__file__).parent / "fixtures"
API = "https://api.github.com/repos/"


def _zip(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for n, c in files.items():
            z.writestr(n, c)
    return buf.getvalue()


BIGWIGS_ZIP = _zip({"BigWigs/BigWigs.toc": "## Title: BigWigs\n## Version: v430.1\n",
                    "BigWigs_Core/BigWigs_Core.toc": "## Title: Core\n"})


class GhHttp:
    """Serves the captured responses. Tracks ETag use and can simulate the rate limit."""

    def __init__(self):
        self.calls = []
        self.etag_hits = 0
        self.rate_limited = False
        self.zip_bytes = BIGWIGS_ZIP

    def request(self, url, headers=None, max_bytes=0):
        self.calls.append(url)
        headers = headers or {}
        if self.rate_limited and url.startswith(API):
            return Response(403, {"x-ratelimit-remaining": "0", "x-ratelimit-reset": "1797180000"}, b"")
        routes = {
            API + "BigWigsMods/BigWigs/releases/latest": "github_bigwigs_latest.json",
            API + "Questie/Questie/releases/latest": "github_questie_latest.json",
            API + "zxxdev/DispelGlow/releases/latest": "github_dispelglow_latest.json",
            "https://github.com/BigWigsMods/BigWigs/releases/download/v430.1/release.json":
                "github_bigwigs_release_json.json",
            "https://github.com/Questie/Questie/releases/download/bundle/v12.20.0%2Bv1.1.14/release.json":
                "github_questie_release_json.json",
        }
        if url in routes:
            if headers.get("If-None-Match") == '"etag-1"':
                self.etag_hits += 1
                return Response(304, {}, b"")
            return Response(200, {"etag": '"etag-1"'}, (FIX / routes[url]).read_bytes())
        return Response(404, {}, b'{"message":"Not Found"}')

    def get_text(self, url):
        self.calls.append(url)
        assert "github-wow-addon-catalogue" in url
        return (FIX / "github_catalogue_sample.csv").read_text(encoding="utf-8")

    def download(self, url, dest, progress=None, headers=None):
        self.calls.append(url)
        Path(dest).write_bytes(self.zip_bytes)
        return Digests(hashlib.md5(self.zip_bytes).hexdigest(), hashlib.sha256(self.zip_bytes).hexdigest())


@pytest.fixture
def gh(tmp_path):
    return GithubSource(GhHttp(), cache_file=tmp_path / "etags.json")


def test_allowlist_covers_github_download_redirect():
    assert host_allowed("https://api.github.com/repos/a/b/releases/latest")
    assert host_allowed("https://release-assets.githubusercontent.com/github-production-release-asset/1/x")
    assert host_allowed("https://raw.githubusercontent.com/layday/github-wow-addon-catalogue/main/addons.csv")
    assert not host_allowed("https://github.com.evil.io/x")
    assert not host_allowed("https://gist-github.com/x")


def test_catalogue_parsing(gh):
    cat = {a.id: a for a in gh.fetch_catalog()}
    bw = cat["BigWigsMods/BigWigs"]
    assert bw.web_url == "https://github.com/BigWigsMods/BigWigs"
    assert {"retail", "classic_era", "anniversary", "classic", "forever", "titan"} <= set(bw.flavors)
    wa = cat["WeakAuras/WeakAuras2"]
    assert "retail" not in wa.flavors      # true: WeakAuras doesn't support Midnight
    assert "Questie/Questie" in cat and "retail" not in cat["Questie/Questie"].flavors


def test_resolve_with_release_json(gh):
    r = gh.resolve(["BigWigsMods/BigWigs"], {}, Flavor.RETAIL)["BigWigsMods/BigWigs"]
    assert r.version == "v430.1"
    assert r.download_url.endswith("/BigWigs-v430.1.zip")
    assert r.sha256 == "8922c4060871e5a08995316c5cbfc9981d14ba814e63ed14d8bda261f4e96d43"
    assert "forever" in r.flavors


def test_release_json_without_matching_flavor_gives_no_download(gh):
    r = gh.resolve(["Questie/Questie"], {}, Flavor.RETAIL)["Questie/Questie"]
    assert r.download_url == ""            # Questie's release.json has no Retail file
    ok = gh.resolve(["Questie/Questie"], {}, Flavor.CLASSIC_ERA)["Questie/Questie"]
    assert ok.download_url.endswith(".zip")


def test_release_without_release_json(gh):
    r = gh.resolve(["zxxdev/DispelGlow"], {}, Flavor.RETAIL)["zxxdev/DispelGlow"]
    assert r.download_url.endswith("DispelGlow-1.1.0.zip") and r.sha256 == ""


def test_missing_repo_is_skipped(gh):
    assert gh.resolve(["nobody/nothing"], {}, Flavor.RETAIL) == {}


def test_etag_cache_used_on_second_check(gh):
    gh.resolve(["BigWigsMods/BigWigs"], {}, Flavor.RETAIL)
    n_release_json = sum("release.json" in c for c in gh.http.calls)
    again = gh.resolve(["BigWigsMods/BigWigs"], {}, Flavor.RETAIL)["BigWigsMods/BigWigs"]
    assert gh.http.etag_hits == 1 and again.version == "v430.1"
    assert sum("release.json" in c for c in gh.http.calls) == n_release_json, "release.json cached for good"


def test_rate_limit_message(gh):
    gh.http.rate_limited = True
    with pytest.raises(NetworkError, match="60 update checks an hour"):
        gh.resolve(["BigWigsMods/BigWigs"], {}, Flavor.RETAIL)


def test_url_parsing(gh):
    assert gh.id_from_url("https://github.com/BigWigsMods/BigWigs/releases") == "BigWigsMods/BigWigs"
    assert gh.id_from_url("https://github.com/a/b.git") == "a/b"
    assert gh.id_from_url("BigWigsMods/BigWigs") == "BigWigsMods/BigWigs"
    assert gh.id_from_url("https://www.wowinterface.com/downloads/info5086") is None


def test_pick_asset_by_name():
    assets = [{"name": n, "state": "uploaded", "browser_download_url": n} for n in
              ["Foo-1.0.zip", "Foo-1.0-classic.zip", "Foo-1.0-bcc.zip", "Foo-1.0-nolib.zip", "notes.txt"]]
    assert pick_asset(assets, Flavor.RETAIL)["name"] == "Foo-1.0.zip"
    assert pick_asset(assets, Flavor.CLASSIC_ERA)["name"] == "Foo-1.0-classic.zip"
    assert pick_asset(assets, Flavor.ANNIVERSARY)["name"] == "Foo-1.0-bcc.zip"
    assert pick_asset(assets, Flavor.TITAN) is None


def test_pick_from_release_json_prefers_full_over_nolib():
    data = {"releases": [
        {"filename": "X-nolib.zip", "nolib": True, "metadata": [{"flavor": "mainline"}]},
        {"filename": "X.zip", "nolib": False, "metadata": [{"flavor": "mainline"}]}]}
    assert pick_from_release_json(data, Flavor.RETAIL)[0] == "X.zip"


@pytest.fixture
def mgr(tmp_path, monkeypatch):
    monkeypatch.setenv("SATCHEL_HOME", str(tmp_path / "home"))
    retail = tmp_path / "World of Warcraft" / "_retail_"
    (retail / "Interface" / "AddOns").mkdir(parents=True)
    store = SettingsStore(tmp_path / "home" / "settings.json")
    store.settings.enabled_sources = ["github"]
    http = GhHttp()
    m = Manager(store, StateStore(tmp_path / "home" / "state.json"), http=http)
    m.sources["github"]._cache_file = tmp_path / "etags.json"
    return m, installation_from_path(retail), http


def test_install_verifies_sha256(mgr):
    m, inst, http = mgr
    m.catalog.refresh(force=True)
    # Captured digest is for the real 4.6 MB zip, so our stand-in zip must be rejected...
    with pytest.raises(AddonError, match="checksum"):
        m.install(inst, m.catalog.get("github:BigWigsMods/BigWigs"))
    assert not (inst.addons_dir / "BigWigs").exists()
    # ...and a release with no published digest installs normally.
    rec = m.install(inst, m.catalog.get("github:zxxdev/DispelGlow"))
    assert rec.version == "v1.1.0"


def test_identify_by_repo_name_and_update_errors(mgr):
    m, inst, http = mgr
    d = inst.addons_dir / "BigWigs"
    d.mkdir()
    (d / "BigWigs.toc").write_text("## Title: BigWigs\n## Version: v429.0\n")
    m.catalog.refresh(force=True)
    matches = m.identify(inst)
    assert [(f, a.key) for f, a in matches] == [(["BigWigs"], "github:BigWigsMods/BigWigs")]
    m.adopt(inst, *matches[0])
    assert "github:BigWigsMods/BigWigs" in m.check_updates(inst)
    http.rate_limited = True
    assert m.check_updates(inst) == {} and "github" in m.update_errors
