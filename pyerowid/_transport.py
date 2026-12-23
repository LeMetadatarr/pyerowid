"""HTTP transport for pyerowid.

All fetches route through the org transport :mod:`unblock_requests` — its
:class:`~unblock_requests.CloudflareSession` is a drop-in ``requests.Session``
subclass that transparently picks how a page is fetched and (optionally) falls
back to the Internet Archive. Transport is configurable two ways — **constructor
kwargs** on :class:`Transport` (or the high-level :class:`pyerowid.Erowid`
client), or **environment variables** as fallback defaults. Explicit kwargs
always win over the environment.

Modes:

- ``curl_cffi`` *(default)* — live fetch with Chrome TLS impersonation when
  available (install the ``stealth`` extra), else plain ``requests``.
- ``requests`` — live fetch with plain ``requests``.
- ``wayback`` — never touch the live site; fetch the latest Internet Archive
  (Wayback Machine) snapshot. Stale but dependency-free.
- ``flaresolverr`` — fetch through a FlareSolverr proxy (a headless browser
  that clears any challenge) and return **live** HTML.

Environment fallbacks (prefix ``PYEROWID``): ``PYEROWID_TRANSPORT``,
``PYEROWID_FLARESOLVERR_URL``, ``PYEROWID_FLARESOLVERR_TIMEOUT`` (ms),
``PYEROWID_WAYBACK_FALLBACK``, ``PYEROWID_DELAY`` (base seconds between
requests), ``PYEROWID_BLOCK_RETRIES``, ``PYEROWID_BLOCK_BACKOFF`` (base
seconds for the exponential retry sleep on a soft block).

The parsing layer (``parse.py``) is independent of how the HTML was fetched.
"""
from __future__ import annotations

import logging
import os
import re
import time
from datetime import datetime
from typing import Any, Optional
from urllib.parse import urlencode

import requests
from unblock_requests import CloudflareSession

# Defer to shared block detection when available, fall back to erowid markers
try:
    from unblock_requests import is_blocked as _shared_is_blocked
except Exception:
    _shared_is_blocked = None

BASE = "https://erowid.org"

_ENV_PREFIX = "PYEROWID"
_VALID_MODES = {"requests", "curl_cffi", "wayback", "flaresolverr"}

# Politeness: Erowid is a small harm-reduction non-profit. Keep a base delay
# between requests and, when a block is seen, slow down adaptively rather than
# hammering. Tunable via env (PYEROWID_DELAY / _BLOCK_RETRIES / _BLOCK_BACKOFF).
_DEFAULT_DELAY = 2.0      # seconds between requests
_MAX_DELAY = 30.0         # ceiling for the adaptive back-off
_DEFAULT_BLOCK_RETRIES = 3
_DEFAULT_BLOCK_BACKOFF = 5.0   # base seconds for exponential retry sleep

# Erowid serves an IP block as an HTTP 200 body titled "403 - Blocked" rather
# than a real error status or a Cloudflare challenge, so neither raise_for_status
# nor the session's challenge heuristic catches it. Detect it by content; on a
# persistent block, recover from the Internet Archive.
_BLOCK_MARKERS = ("Vaults of Erowid : 403", "403 - Blocked")


def _is_block_page(text: str) -> bool:
    if _shared_is_blocked is not None and _shared_is_blocked(text):
        return True
    head = text[:1500]
    return any(marker in head for marker in _BLOCK_MARKERS)


LOG = logging.getLogger(__name__)


class BlockedError(RuntimeError):
    """erowid.org answered with its block page, and no archive copy was usable."""


class ArchivedHTML(str):
    """A page read from the Internet Archive.

    Attributes:
        archive_url: the snapshot that was read.
        archived_at: its date, ``YYYY-MM-DDTHH:MM:SSZ``, or ``""`` if unknown.
    """

    def __new__(cls, html: str, archive_url: str, archived_at: str):
        page = super().__new__(cls, html)
        page.archive_url, page.archived_at = archive_url, archived_at
        return page


def _archived(url: str) -> Optional[ArchivedHTML]:
    """The latest archive copy of *url*, or ``None`` if there is no usable one."""
    from unblock_requests import wayback_html

    fetched = [""]

    def fetch(address: str, **kwargs: Any) -> Any:
        resp = requests.get(address, **kwargs)
        fetched.append(resp.url)
        return resp

    html = wayback_html(url, get=fetch)
    if not html or _is_block_page(html):
        return None
    stamp = re.search(r"/web/(\d{14})", fetched[-1])
    when = datetime.strptime(stamp[1], "%Y%m%d%H%M%S").strftime("%Y-%m-%dT%H:%M:%SZ") if stamp else ""
    return ArchivedHTML(html, fetched[-1], when)


def _truthy(value: Optional[str]) -> bool:
    return (value or "").strip().lower() in {"1", "true", "yes", "on"}


def _env_float(suffix: str, default: float) -> float:
    try:
        return float(os.environ.get(f"{_ENV_PREFIX}_{suffix}", "").strip() or default)
    except ValueError:
        return default


def _env_int(suffix: str, default: int) -> int:
    try:
        return int(os.environ.get(f"{_ENV_PREFIX}_{suffix}", "").strip() or default)
    except ValueError:
        return default


class Transport:
    """Resolves *how* a page is fetched, from explicit kwargs with environment
    fallbacks. Wraps :class:`unblock_requests.CloudflareSession`.

    Args:
        mode:                 ``"requests"`` / ``"curl_cffi"`` / ``"wayback"`` /
                              ``"flaresolverr"``. ``None`` → resolve from the
                              environment, then auto (FlareSolverr if a URL is
                              configured, else curl_cffi).
        flaresolverr_url:     FlareSolverr base URL, e.g.
                              ``"http://localhost:8191"``. Setting this
                              alone selects the ``flaresolverr`` mode.
        flaresolverr_timeout_ms: per-request solve budget (default 60000).
        wayback_fallback:     fall back to the Wayback Machine on any live
                              failure. ``None`` → read the env flag.

    Example::

        from pyerowid import Transport
        t = Transport(flaresolverr_url="http://localhost:8191")
        t = Transport(mode="wayback")          # force the Internet Archive
    """

    def __init__(self, *, mode: Optional[str] = None,
                 flaresolverr_url: Optional[str] = None,
                 flaresolverr_timeout_ms: Optional[int] = None,
                 wayback_fallback: Optional[bool] = None,
                 delay: Optional[float] = None) -> None:
        if mode is not None and mode.lower() not in _VALID_MODES:
            raise ValueError(f"mode must be one of {sorted(_VALID_MODES)} or None, got {mode!r}")
        self.mode = mode.lower() if mode else None
        self.flaresolverr_url = flaresolverr_url
        self.flaresolverr_timeout_ms = flaresolverr_timeout_ms
        self.wayback_fallback = wayback_fallback
        self._session: Optional[CloudflareSession] = None
        # politeness / adaptive back-off
        self._min_delay = delay if delay is not None else _env_float("DELAY", _DEFAULT_DELAY)
        self._block_retries = _env_int("BLOCK_RETRIES", _DEFAULT_BLOCK_RETRIES)
        self._block_backoff = _env_float("BLOCK_BACKOFF", _DEFAULT_BLOCK_BACKOFF)
        self._last_request = 0.0

    def set_delay(self, seconds: float) -> None:
        """Set the minimum delay (seconds) enforced between requests."""
        self._min_delay = max(0.0, float(seconds))

    def _throttle(self) -> None:
        wait = self._min_delay - (time.monotonic() - self._last_request)
        if wait > 0:
            time.sleep(wait)
        self._last_request = time.monotonic()

    # -- resolution (explicit kwarg > env > default) -----------------------

    def _fs_url(self) -> str:
        return (self.flaresolverr_url
                or os.environ.get(f"{_ENV_PREFIX}_FLARESOLVERR_URL", "").strip())

    def _resolved_mode(self) -> str:
        if self.mode:
            return self.mode
        env = os.environ.get(f"{_ENV_PREFIX}_TRANSPORT", "").strip().lower()
        if env:
            return env
        if self._fs_url():
            return "flaresolverr"
        return "curl_cffi"

    def _wayback_fallback(self) -> bool:
        if self.wayback_fallback is not None:
            return self.wayback_fallback
        return _truthy(os.environ.get(f"{_ENV_PREFIX}_WAYBACK_FALLBACK"))

    def session(self) -> CloudflareSession:
        """The lazily-built, configured :class:`CloudflareSession` (reused)."""
        if self._session is None:
            self._session = CloudflareSession(
                mode=self.mode,
                flaresolverr_url=self.flaresolverr_url,
                flaresolverr_timeout_ms=self.flaresolverr_timeout_ms,
                wayback_fallback=False,  # get_html does it, after the back-off
                env_prefix=_ENV_PREFIX,
            )
        return self._session

    # -- fetch -------------------------------------------------------------

    def _fetch(self, url: str) -> str:
        r = self.session().get(url, timeout=30)
        r.raise_for_status()
        return r.text

    def get_html(self, path: str, **params: Any) -> str:
        """GET ``{BASE}{path}`` (with query *params*) and return the HTML.

        Requests are throttled to a polite base delay. If the live site answers
        with its IP-block page, the transport widens the delay for the rest of
        the run and retries with exponential sleep. When the block persists, it
        reads the latest Internet Archive snapshot, logs a warning and returns
        an :class:`ArchivedHTML`. Other failures use the archive only with
        ``wayback_fallback``.

        Raises:
            BlockedError: the block persists and the archive has no copy.
            Exception: the error of the live request.
        """
        url = path if path.startswith("http") else f"{BASE}{path}"
        if params:
            url = f"{url}?{urlencode(params)}"

        if self._resolved_mode() == "wayback":
            self._throttle()
            page = _archived(url)
            if page is None:
                raise RuntimeError(f"no Internet Archive copy of {url}")
            return page

        for attempt in range(self._block_retries + 1):
            self._throttle()
            try:
                text = self._fetch(url)
            except RuntimeError as e:
                # the session raises this for a block page
                if "bot challenge" not in str(e):
                    failure = e
                    break
                text = None
            except Exception as e:
                failure = e
                break
            if text is not None and not _is_block_page(text):
                return text
            failure = BlockedError(f"erowid.org answered {url} with its block page")
            # blocked: slow every later request (capped), then retry this one
            self._min_delay = min(_MAX_DELAY, max(self._min_delay, _DEFAULT_DELAY) * 2.0)
            if attempt < self._block_retries:
                time.sleep(self._block_backoff * (2 ** attempt))

        if not (isinstance(failure, BlockedError) or self._wayback_fallback()):
            raise failure
        try:
            page = _archived(url)
        except Exception:
            LOG.debug("Internet Archive lookup failed", exc_info=True)
            page = None
        if page is None:
            raise failure
        LOG.warning("live request failed (%s); using the Internet Archive copy of %s from %s",
                    failure, url, page.archived_at or "an unknown date")
        return page


_DEFAULT_TRANSPORT: Optional[Transport] = None


def default_transport() -> Transport:
    """Return the shared, environment-driven :class:`Transport`."""
    global _DEFAULT_TRANSPORT
    if _DEFAULT_TRANSPORT is None:
        _DEFAULT_TRANSPORT = Transport()
    return _DEFAULT_TRANSPORT


def get_html(path: str, **params: Any) -> str:
    """Module-level fetch using the shared env-driven transport."""
    return default_transport().get_html(path, **params)


def set_delay(seconds: float) -> None:
    """Set the minimum delay (seconds) between requests on the shared transport."""
    default_transport().set_delay(seconds)
