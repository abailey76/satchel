"""Error capture and reporting: everything stays local, and personal details are removed."""

from __future__ import annotations

import logging
import sys
import threading
from pathlib import Path

import pytest

from satchel import errors


@pytest.fixture
def logged(tmp_path, monkeypatch):
    monkeypatch.setenv("SATCHEL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(errors, "_installed", False)
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)
    monkeypatch.setattr(threading, "excepthook", threading.excepthook)
    for h in list(errors.log.handlers):
        errors.log.removeHandler(h)
    errors.setup_logging()
    yield errors.log_file()
    for h in list(errors.log.handlers):
        h.close()
        errors.log.removeHandler(h)


def test_redacts_home_and_username(monkeypatch):
    monkeypatch.setattr(errors, "_home_variants", lambda: ["/Users/alexb", "C:\\Users\\alexb"])
    monkeypatch.setattr(errors, "_username", lambda: "alexb")
    text = ("Could not write /Users/alexb/Applications/World of Warcraft/_retail_/WTF "
            "or C:\\Users\\alexb\\AppData; signed in as alexb; addon Alexbars stays")
    out = errors.redact(text)
    assert "alexb" not in out.replace("Alexbars", "")
    assert "~/Applications/World of Warcraft" in out and "~\\AppData" in out
    assert "signed in as <user>" in out and "Alexbars" in out


def test_log_file_written_and_redacted(logged):
    home = str(Path.home())
    errors.log.warning("Request failed: %s/secret-folder", home)
    for h in errors.log.handlers:
        h.flush()
    text = logged.read_text()
    assert "started" in text and "~/secret-folder" in text and home not in text


def test_uncaught_exceptions_are_logged(logged):
    try:
        raise ValueError("boom in main thread")
    except ValueError:
        sys.excepthook(*sys.exc_info())
    t = threading.Thread(target=lambda: (_ for _ in ()).throw(RuntimeError("boom in worker")))
    t.start()
    t.join()
    for h in errors.log.handlers:
        h.flush()
    text = logged.read_text()
    assert "boom in main thread" in text and "boom in worker" in text and "Traceback" in text


def test_report_contents(logged):
    from satchel.net import LogEntry
    errors.log.error("Updating Bagnon failed: checksum mismatch")
    for h in errors.log.handlers:
        h.flush()
    report = errors.build_report(
        {"Game": "Retail (_retail_)"}, f"Could not write {Path.home()}/x",
        [LogEntry(0, "GET", "https://api.tukui.org/v1/addons", "error: timed out", 0)])
    assert "Version: " in report and "System: " in report and "HTTPS: " in report
    assert "Game: Retail (_retail_)" in report
    assert "Updating Bagnon failed" in report and "api.tukui.org" in report
    assert str(Path.home()) not in report


def test_issue_link_carries_no_error_details():
    url = errors.new_issue_url()
    assert url.startswith("https://github.com/abailey76/satchel/issues/new?template=bug_report.yml")
    assert set(url.split("?", 1)[1].split("&")) == {"template=bug_report.yml", f"version={errors.__version__}"}


def test_save_report(tmp_path):
    p = errors.save_report("hello", tmp_path)
    assert p.read_text() == "hello" and p.name.startswith("satchel-report-")


def test_failed_update_is_logged(logged, tmp_path):
    """A failure inside the manager ends up in the log with its traceback."""
    from satchel.config import SettingsStore
    from satchel.installs import installation_from_path
    from satchel.manager import Manager
    from satchel.sources import RemoteAddon
    from satchel.state import StateStore
    retail = tmp_path / "wow" / "_retail_"
    (retail / "Interface" / "AddOns").mkdir(parents=True)
    store = SettingsStore(tmp_path / "s.json")
    store.settings.enabled_sources = ["tukui"]
    store.settings.backup_wtf_before_update = False

    class Broken:
        log = []

        def download(self, *a, **k):
            raise OSError("disk full")
    m = Manager(store, StateStore(tmp_path / "st.json"), http=Broken())
    bad = RemoteAddon("tukui", "elvui", "ElvUI", version="1", download_url="https://api.tukui.org/x.zip")
    failures = m.update_all(installation_from_path(retail), {"tukui:elvui": bad})
    assert failures and "disk full" in failures[0][1]
    for h in errors.log.handlers:
        h.flush()
    assert "Updating ElvUI failed" in logged.read_text()
