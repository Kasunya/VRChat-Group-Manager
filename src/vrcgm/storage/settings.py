"""Einstellungen mit Standardwerten (gespeichert in der Datenbank, Tabelle ``settings``)."""
from __future__ import annotations

from typing import Any, Callable

from .db import Database

DEFAULTS: dict[str, Any] = {
    "theme": "Dunkel (VRCX)",
    "theme_overrides": {},        # einzelne Token-Anpassungen (Farben, Schrift, Radius)
    "animations": True,
    "sidebar_collapsed": False,
    "last_account": "",
    "last_group": {},             # account_id -> group_id
    "auto_login": True,
    "refresh_dashboard": 60,      # Sekunden
    "refresh_members": 300,
    "refresh_instances": 30,
    "refresh_lists": 120,         # Bans, Requests, Invites
    "vrchat_log_dir": "",         # leer = automatisch
    "mass_ban_delay": 1.5,
    "language": "",               # leer = Systemsprache
    "window_geometry": "",
    "members_view": "list",       # list | cards
    "auto_update": True,          # Updates von GitHub suchen und im Hintergrund laden
    "auto_update": True,          # Updates von GitHub suchen und im Hintergrund laden
    "cache_dir": "",              # leer = Standard (%LOCALAPPDATA%), sonst selbst gewählter Ordner
}


class Settings:
    def __init__(self, db: Database):
        self.db = db
        self._values = {**DEFAULTS, **db.all_settings()}
        self.listeners: list[Callable[[str, Any], None]] = []

    def get(self, key: str, default: Any = None) -> Any:
        return self._values.get(key, DEFAULTS.get(key, default))

    def set(self, key: str, value: Any) -> None:
        self._values[key] = value
        self.db.set_setting(key, value)
        for cb in list(self.listeners):
            cb(key, value)

    def __getitem__(self, key: str) -> Any:
        return self.get(key)
