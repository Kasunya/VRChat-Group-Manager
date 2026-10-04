"""Eigener VRChat-REST-Client (Weiterentwicklung von ``VRCRest`` aus dem Altbestand).

- Request-Queue: immer nur ein API-Request gleichzeitig, mit Mindestabstand
- Backoff bei 429/5xx (Retry-After wird beachtet)
- GET-Cache mit TTL, Cache-Reset nach Schreibzugriffen
- Cookies nur an vrchat.cloud / vrchat.com, nie an CDN-Weiterleitungen
- Cookies/Tokens werden nie geloggt und nie in Fehlermeldungen übernommen
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Any, Callable
from urllib.parse import urlparse

import httpx

from ..i18n import tr
from .errors import ApiError, NetworkError, SessionExpired, error_for

log = logging.getLogger(__name__)

API_BASE = "https://api.vrchat.cloud/api/1"
COOKIE_NAMES = ("auth", "twoFactorAuth")
ALLOWED_COOKIE_HOSTS = ("vrchat.cloud", "vrchat.com")
REDIRECTS = (301, 302, 303, 307, 308)


def cookie_allowed(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return any(host == h or host.endswith("." + h) for h in ALLOWED_COOKIE_HOSTS)


def _retry_after(resp: httpx.Response) -> float | None:
    value = resp.headers.get("Retry-After", "").strip()
    try:
        return max(0.0, float(value))
    except ValueError:
        return None


def _server_message(resp: httpx.Response) -> str:
    try:
        data = resp.json()
    except Exception:  # noqa: BLE001 - Antwort ist kein JSON
        return ""
    err = data.get("error") if isinstance(data, dict) else None
    msg = err.get("message", "") if isinstance(err, dict) else (err or "")
    return str(msg).strip().strip('"')[:200]


class VRCClient:
    def __init__(
        self,
        user_agent: str,
        cookies: dict | None = None,
        *,
        min_interval: float = 0.6,
        max_retries: int = 3,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        timeout: float = 20.0,
    ):
        self.user_agent = user_agent
        self.cookies: dict[str, str] = {k: v for k, v in (cookies or {}).items() if k in COOKIE_NAMES and v}
        self.min_interval = min_interval
        self.max_retries = max_retries
        self.on_session_expired: Callable[[], None] | None = None
        self._sleep, self._clock = sleep, clock
        self._http = httpx.Client(transport=transport, timeout=timeout, follow_redirects=False,
                                  headers={"User-Agent": user_agent})
        self._lock = threading.Lock()
        self._img_lock = threading.Lock()
        self._last = 0.0
        self._cache: dict[str, tuple[float, Any]] = {}
        self._cache_lock = threading.Lock()

    # ------------------------------------------------------------------ intern
    def _throttle(self) -> None:
        with self._lock:
            wait = self._last + self.min_interval - self._clock()
            if wait > 0:
                self._sleep(wait)
            self._last = self._clock()

    def _cookie_header(self) -> str:
        return "; ".join(f"{k}={v}" for k, v in self.cookies.items() if v)

    def _store_cookies(self, resp: httpx.Response) -> None:
        for name in COOKIE_NAMES:
            value = resp.cookies.get(name)
            if value:
                self.cookies[name] = value
        self._http.cookies.clear()  # httpx soll keine eigene Cookie-Verwaltung betreiben

    def clear_cache(self) -> None:
        with self._cache_lock:
            self._cache.clear()

    def close(self) -> None:
        self._http.close()

    # ------------------------------------------------------------------ API
    def request(
        self,
        method: str,
        path: str,
        *,
        params: dict | None = None,
        json: Any = None,
        cache_ttl: float = 0,
        headers: dict | None = None,
        notify_expired: bool = True,
        files: dict | None = None,
        data: dict | None = None,
    ) -> Any:
        method = method.upper()
        params = {k: v for k, v in (params or {}).items() if v is not None}
        url = API_BASE + path
        key = str(httpx.URL(url, params=params))
        if method == "GET" and cache_ttl:
            with self._cache_lock:
                hit = self._cache.get(key)
            if hit and hit[0] > self._clock():
                return hit[1]
        idempotent = method in ("GET", "PUT", "DELETE")
        for attempt in range(self.max_retries + 1):
            self._throttle()
            req_headers = dict(headers or {})
            if self.cookies:
                req_headers["Cookie"] = self._cookie_header()
            try:
                resp = self._http.request(method, url, params=params, json=json, headers=req_headers,
                                          files=files, data=data)
            except httpx.HTTPError as exc:
                if idempotent and attempt < self.max_retries:
                    self._sleep(min(2 ** (attempt + 1), 30))
                    continue
                log.warning("Network error on %s %s: %s", method, path, type(exc).__name__)
                raise NetworkError(0, tr("api.err.network")) from None
            self._store_cookies(resp)
            status = resp.status_code
            if 200 <= status < 300:
                result = None
                if resp.content:
                    try:
                        result = resp.json()
                    except ValueError:
                        result = None
                if method == "GET":
                    if cache_ttl:
                        with self._cache_lock:
                            self._cache[key] = (self._clock() + cache_ttl, result)
                else:
                    self.clear_cache()  # nach Änderungen keine veralteten Daten anzeigen
                return result
            retryable = status == 429 or (status >= 500 and idempotent)
            if retryable and attempt < self.max_retries:
                wait = _retry_after(resp)
                if wait is None:
                    wait = 2 ** (attempt + 1)
                log.info("%s %s -> %s, waiting %.1fs (attempt %d)", method, path, status, wait, attempt + 1)
                self._sleep(min(wait, 60))
                continue
            err = error_for(status, _server_message(resp))
            log.info("%s %s -> %s %s", method, path, status, err.server_message)
            if isinstance(err, SessionExpired) and notify_expired and self.on_session_expired:
                self.on_session_expired()
            raise err
        raise error_for(429)  # pragma: no cover - Schleife endet immer mit return/raise

    def get(self, path: str, **kw) -> Any:
        return self.request("GET", path, **kw)

    def paged(self, path: str, *, params: dict | None = None, n: int = 100, limit: int = 10000,
              on_page: Callable[[list], None] | None = None, cache_ttl: float = 0) -> list:
        """Lädt alle Seiten eines paginierten Endpunkts (max. 100 Einträge pro Seite)."""
        out: list = []
        offset = 0
        while offset < limit:
            page = self.request("GET", path, params={**(params or {}), "n": n, "offset": offset},
                                cache_ttl=cache_ttl)
            if isinstance(page, dict):
                page = page.get("results") or []
            page = page or []
            out.extend(page)
            if on_page:
                on_page(page)
            if len(page) < n:
                break
            offset += n
        return out

    # ------------------------------------------------------------------ Bilder
    def fetch_bytes(self, url: str, max_redirects: int = 5) -> bytes:
        """Lädt eine Datei (z. B. Bild). Cookie geht nur an vrchat.cloud/vrchat.com, nie an das CDN."""
        for _ in range(max_redirects + 1):
            headers = {}
            if cookie_allowed(url):
                with self._img_lock:  # API-Bild-Endpunkte sanft drosseln
                    self._sleep(0.05)
                if self.cookies:
                    headers["Cookie"] = self._cookie_header()
            try:
                resp = self._http.get(url, headers=headers)
            except httpx.HTTPError:
                raise NetworkError(0, tr("api.err.image")) from None
            finally:
                self._http.cookies.clear()
            if resp.status_code in REDIRECTS and resp.headers.get("Location"):
                url = str(httpx.URL(url).join(resp.headers["Location"]))
                continue
            if resp.status_code != 200:
                raise ApiError(resp.status_code, tr("api.err.image") + f" ({resp.status_code})")
            return resp.content
        raise ApiError(0, tr("api.err.redirects"))
