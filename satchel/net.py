"""The only code in Satchel that talks to the network.

Privacy rules enforced here:
  * Requests may only go to an allowlist of addon-host domains (including after redirects).
  * No cookies, no accounts, no identifiers, no analytics. The User-Agent names the app
    and version only, so hosts can see traffic comes from an addon manager.
  * Every request is recorded in an in-memory log the user can inspect in the app.
  * Offline mode blocks everything.
"""

from __future__ import annotations

import hashlib
import json
import ssl
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlsplit

from . import APP_NAME, __version__
from .errors import log

ALLOWED_HOST_SUFFIXES = (
    "tukui.org",                # Tukui / ElvUI API and downloads
    "mmoui.com",                # WoWInterface API
    "wowinterface.com",         # WoWInterface downloads
    "github.com",               # GitHub API (api.github.com) and release download links
    "githubusercontent.com",    # where GitHub serves release files and the addon catalogue
)

USER_AGENT = f"{APP_NAME}/{__version__}"
MAX_JSON_BYTES = 64 * 1024 * 1024
MAX_DOWNLOAD_BYTES = 300 * 1024 * 1024
TIMEOUT = 30


class NetworkBlocked(Exception):
    pass


class NetworkError(Exception):
    pass


def make_ssl_context() -> ssl.SSLContext:
    """Verify HTTPS certificates against the operating system's own trust store.

    A packaged Python app can't rely on Python's default certificate location: on macOS it
    points into a python.org install that most Macs don't have, so every connection would
    fail. truststore asks macOS (Keychain) or Windows (certificate store) instead, the same
    way a browser does. Falls back to certifi, then to Python's default, when running from
    source without those packages.
    """
    try:
        import truststore
        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except ImportError:
        pass
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


def _describe(url: str, e: BaseException) -> str:
    host = urlsplit(url).hostname
    reason = getattr(e, "reason", e)
    if isinstance(reason, ssl.SSLCertVerificationError):
        return (f"Couldn't verify the secure connection to {host} ({reason.verify_message}). "
                "If you're on a work or school network, it may be inspecting secure traffic.")
    return f"Could not reach {host}: {reason}"


@dataclass
class Response:
    status: int
    headers: dict[str, str]
    body: bytes


@dataclass
class Digests:
    md5: str
    sha256: str


@dataclass
class LogEntry:
    when: float
    method: str
    url: str
    status: str
    bytes: int


def host_allowed(url: str) -> bool:
    parts = urlsplit(url)
    if parts.scheme != "https":
        return False
    host = (parts.hostname or "").lower()
    return any(host == s or host.endswith("." + s) for s in ALLOWED_HOST_SUFFIXES)


class _AllowlistRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401
        if not host_allowed(newurl):
            raise NetworkBlocked(f"Redirect to a non-allowlisted host was blocked: {newurl}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class Http:
    def __init__(self, is_offline: Callable[[], bool] = lambda: False) -> None:
        self._is_offline = is_offline
        self.log: deque[LogEntry] = deque(maxlen=500)
        self._lock = threading.Lock()
        ctx = make_ssl_context()
        # No cookie processor is installed, so cookies are never stored or sent.
        self._opener = urllib.request.build_opener(
            _AllowlistRedirect(), urllib.request.HTTPSHandler(context=ctx)
        )

    def _record(self, method: str, url: str, status: str, size: int) -> None:
        with self._lock:
            self.log.append(LogEntry(time.time(), method, url, status, size))
        if not (status[:1] in "23" or status.startswith("not modified")):
            log.warning("Request %s: %s", status, url)

    def _check(self, url: str) -> None:
        if self._is_offline():
            self._record("GET", url, "blocked (offline mode)", 0)
            raise NetworkBlocked("Offline mode is on.")
        if not host_allowed(url):
            self._record("GET", url, "blocked (host not allowed)", 0)
            raise NetworkBlocked(f"Host not on the allowlist: {url}")

    def _open(self, url: str, headers: dict[str, str] | None = None):
        self._check(url)
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*", **(headers or {})})
        try:
            return self._opener.open(req, timeout=TIMEOUT)
        except urllib.error.HTTPError as e:
            self._record("GET", url, f"HTTP {e.code}", 0)
            raise NetworkError(f"HTTP {e.code} from {urlsplit(url).hostname}") from e
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            self._record("GET", url, f"error: {getattr(e, 'reason', e)}", 0)
            raise NetworkError(_describe(url, e)) from e

    def request(self, url: str, headers: dict[str, str] | None = None, max_bytes: int = MAX_JSON_BYTES) -> Response:
        """GET that returns error statuses (304, 403, 404…) to the caller instead of raising."""
        self._check(url)
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*", **(headers or {})})
        try:
            resp = self._opener.open(req, timeout=TIMEOUT)
        except urllib.error.HTTPError as e:
            body = e.read(64 * 1024) if e.fp else b""
            self._record("GET", url, "not modified (cached)" if e.code == 304 else f"HTTP {e.code}", len(body))
            return Response(e.code, {k.lower(): v for k, v in e.headers.items()}, body)
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            self._record("GET", url, f"error: {getattr(e, 'reason', e)}", 0)
            raise NetworkError(_describe(url, e)) from e
        with resp:
            data = resp.read(max_bytes + 1)
            status = int(getattr(resp, "status", 200))
            hdrs = {k.lower(): v for k, v in resp.headers.items()}
        if len(data) > max_bytes:
            self._record("GET", url, "aborted (too large)", len(data))
            raise NetworkError("Response too large.")
        self._record("GET", url, str(status), len(data))
        return Response(status, hdrs, data)

    def get_text(self, url: str) -> str:
        resp = self.request(url)
        if resp.status != 200:
            raise NetworkError(f"HTTP {resp.status} from {urlsplit(url).hostname}")
        return resp.body.decode("utf-8", errors="replace")

    def get_json(self, url: str) -> Any:
        try:
            return json.loads(self.get_text(url))
        except ValueError as e:
            raise NetworkError(f"Invalid JSON from {urlsplit(url).hostname}") from e

    def download(self, url: str, dest: Path, progress: Callable[[int, int], None] | None = None,
                 headers: dict[str, str] | None = None) -> Digests:
        """Stream a file to dest and return its checksums (used to verify downloads)."""
        md5, sha256 = hashlib.md5(), hashlib.sha256()
        total = 0
        with self._open(url, headers) as resp:
            length = int(resp.headers.get("Content-Length") or 0)
            if length > MAX_DOWNLOAD_BYTES:
                self._record("GET", url, "aborted (too large)", 0)
                raise NetworkError("Download too large.")
            with open(dest, "wb") as fh:
                while True:
                    chunk = resp.read(64 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > MAX_DOWNLOAD_BYTES:
                        self._record("GET", url, "aborted (too large)", total)
                        raise NetworkError("Download too large.")
                    md5.update(chunk)
                    sha256.update(chunk)
                    fh.write(chunk)
                    if progress:
                        progress(total, length)
            status = str(getattr(resp, "status", 200))
        self._record("GET", url, status, total)
        return Digests(md5.hexdigest(), sha256.hexdigest())
