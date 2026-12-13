"""Error capture and reporting, kept entirely on this computer.

* Errors, warnings and key actions are written to a small rotating log file in Satchel's
  data folder (logs/satchel.log). Your home folder and username are replaced with
  placeholders before anything is written.
* Unexpected crashes (on the main thread, in background work, and in the window) are
  caught and logged with their traceback.
* Nothing is ever sent anywhere. The user can build a report, see exactly what it
  contains, then copy it or save it and paste it into a GitHub issue themselves.
"""

from __future__ import annotations

import getpass
import logging
import logging.handlers
import os
import platform
import re
import sys
import threading
import time
import traceback
from pathlib import Path
from urllib.parse import quote

from . import APP_NAME, ISSUES_URL, __version__
from .paths import app_data_dir

log = logging.getLogger("satchel")
LOG_LINES_IN_REPORT = 150
_installed = False


# --------------------------------------------------------------------- redaction
def _home_variants() -> list[str]:
    home = str(Path.home())
    variants = {home, home.replace("\\", "/"), home.replace("/", "\\")}
    try:
        variants.add(str(Path.home().resolve()))
    except OSError:
        pass
    return sorted((v for v in variants if len(v) > 3), key=len, reverse=True)


def _username() -> str:
    try:
        return getpass.getuser()
    except Exception:
        return os.environ.get("USER") or os.environ.get("USERNAME") or ""


def redact(text: str) -> str:
    """Remove the home folder path and the account name from text."""
    for h in _home_variants():
        text = text.replace(h, "~")
    user = _username()
    if user and len(user) >= 3:
        # Whole-word only, so an addon that happens to contain the name isn't mangled.
        text = re.sub(rf"(?<![A-Za-z0-9]){re.escape(user)}(?![A-Za-z0-9])", "<user>", text,
                      flags=re.IGNORECASE)
    return text


class _RedactingFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return redact(super().format(record))


# ----------------------------------------------------------------------- set-up
def log_dir() -> Path:
    d = app_data_dir() / "logs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def log_file() -> Path:
    return log_dir() / "satchel.log"


def setup_logging() -> None:
    """Start the local log and catch unexpected crashes. Safe to call more than once."""
    global _installed
    if _installed:
        return
    _installed = True
    log.setLevel(logging.INFO)
    log.propagate = False
    try:
        handler: logging.Handler = logging.handlers.RotatingFileHandler(
            log_file(), maxBytes=512 * 1024, backupCount=2, encoding="utf-8")
    except OSError:
        handler = logging.NullHandler()   # read-only disk: keep running without a log
    handler.setFormatter(_RedactingFormatter("%(asctime)s %(levelname)-7s %(message)s", "%Y-%m-%d %H:%M:%S"))
    log.addHandler(handler)
    log.info("%s %s started (%s, Python %s)", APP_NAME, __version__, platform_summary(),
             platform.python_version())

    previous = sys.excepthook

    def excepthook(exc_type, exc, tb):
        if not issubclass(exc_type, KeyboardInterrupt):
            log.critical("Unexpected error\n%s", "".join(traceback.format_exception(exc_type, exc, tb)))
        previous(exc_type, exc, tb)

    def thread_hook(args):
        if args.exc_type is not SystemExit:
            log.critical("Unexpected error in background task\n%s", "".join(
                traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback)))

    sys.excepthook = excepthook
    threading.excepthook = thread_hook


def log_exception(context: str, exc: BaseException) -> None:
    """Record an error the app handled itself, with its traceback."""
    tb = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    log.error("%s: %s\n%s", context, exc, tb)


# ---------------------------------------------------------------------- reports
def platform_summary() -> str:
    if sys.platform == "darwin":
        ver = platform.mac_ver()[0]
        return f"macOS {ver} ({platform.machine()})"
    if sys.platform == "win32":
        return f"Windows {platform.release()} ({platform.version()}, {platform.machine()})"
    return f"{platform.system()} {platform.release()} ({platform.machine()})"


def _ssl_backend() -> str:
    try:
        import truststore  # noqa: F401
        return "system certificates (truststore)"
    except ImportError:
        return "Python default certificates"


def recent_log_lines(n: int = LOG_LINES_IN_REPORT) -> list[str]:
    files = [log_file().with_name(log_file().name + ".1"), log_file()]
    lines: list[str] = []
    for f in files:
        try:
            lines += f.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
    return lines[-n:]


def build_report(context: dict[str, str] | None = None, error: str = "",
                 network_log: list | None = None) -> str:
    """A plain-text report for a bug report. Everything is redacted; nothing is sent."""
    lines = [
        f"{APP_NAME} error report",
        f"Created: {time.strftime('%Y-%m-%d %H:%M:%S %z')}",
        f"Version: {__version__}{' (built app)' if getattr(sys, 'frozen', False) else ' (from source)'}",
        f"System: {platform_summary()}",
        f"Python: {platform.python_version()}",
        f"HTTPS: {_ssl_backend()}",
    ]
    for k, v in (context or {}).items():
        lines.append(f"{k}: {v}")
    if error:
        lines += ["", "Error:", error.strip()]
    if network_log:
        lines += ["", "Recent network requests:"]
        for e in list(network_log)[-25:]:
            when = time.strftime("%H:%M:%S", time.localtime(e.when))
            lines.append(f"  {when} {e.status:<28} {e.bytes:>10} B  {e.url}")
    lines += ["", f"Log (last {LOG_LINES_IN_REPORT} lines):"]
    lines += [f"  {l}" for l in recent_log_lines()] or ["  (empty)"]
    return redact("\n".join(lines)) + "\n"


def save_report(report: str, folder: Path | None = None) -> Path:
    out = (folder or log_dir()) / f"satchel-report-{time.strftime('%Y%m%d-%H%M%S')}.txt"
    out.write_text(report, encoding="utf-8")
    return out


def new_issue_url() -> str:
    """Link to the bug-report form with only the app version filled in. The report itself is
    pasted by the user, so error details never end up in a URL or browser history."""
    return f"{ISSUES_URL}/new?template=bug_report.yml&version={quote(__version__)}"
