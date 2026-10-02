"""Fehlerklassen der API-Schicht. Meldungen enthalten nie Cookies oder Tokens."""
from __future__ import annotations

from ..i18n import tr

KNOWN_STATUS = (401, 403, 404, 429)


class ApiError(Exception):
    """Fehler eines VRChat-API-Aufrufs. ``status`` 0 bedeutet Netzwerkfehler."""

    def __init__(self, status: int, message: str, server_message: str = ""):
        super().__init__(message)
        self.status = status
        self.message = message
        self.server_message = server_message

    def __str__(self) -> str:
        return self.message


class SessionExpired(ApiError):
    pass


class Forbidden(ApiError):
    pass


class NotFound(ApiError):
    pass


class RateLimited(ApiError):
    pass


class NetworkError(ApiError):
    pass


class InvalidCredentials(ApiError):
    pass


def error_for(status: int, server_message: str = "") -> ApiError:
    """Erzeugt die passende Fehlerklasse mit deutschem Text."""
    text = tr(f"api.err.{status}") if status in KNOWN_STATUS else ""
    if status == 401:
        return SessionExpired(401, text, server_message)
    if status == 403:
        return Forbidden(403, text, server_message)
    if status == 404:
        return NotFound(404, text, server_message)
    if status == 429:
        return RateLimited(429, text, server_message)
    if status >= 500:
        return ApiError(status, tr("api.err.server", status=status), server_message)
    detail = f": {server_message}" if server_message else ""
    return ApiError(status, tr("api.err.other", status=status, detail=detail), server_message)
