"""Speicherorte der App (alles pro Windows-Benutzer, keine Adminrechte nötig).

- Daten:  %APPDATA%\\VRChatGroupManager            (Datenbank, Backups)
- Cache:  %LOCALAPPDATA%\\VRChatGroupManager\\cache  (Bilder)
- Logs:   %LOCALAPPDATA%\\VRChatGroupManager\\logs
Der Uninstaller kennt dieselben Pfade (installer/vrcgm.iss).
"""
from __future__ import annotations

import os
from pathlib import Path

from .. import APP_ID

APP_DIR_NAME = APP_ID  # Beta: "VRChatGroupManagerBeta" – getrennte Daten


def _env_dir(var: str, fallback: Path) -> Path:
    value = os.environ.get(var)
    return Path(value) if value else fallback


def data_dir() -> Path:
    override = os.environ.get("VRCGM_DATA_DIR")  # für Tests/portable Nutzung
    if override:
        return Path(override)
    return _env_dir("APPDATA", Path.home() / "AppData" / "Roaming") / APP_DIR_NAME


def local_dir() -> Path:
    override = os.environ.get("VRCGM_DATA_DIR")
    if override:
        return Path(override) / "local"
    return _env_dir("LOCALAPPDATA", Path.home() / "AppData" / "Local") / APP_DIR_NAME


def cache_dir(custom: str = "") -> Path:
    """Standard-Cache oder ein eigener Unterordner im vom Nutzer gewählten Ordner (nie der Ordner selbst,
    damit "Cache leeren" keine fremden Dateien anfasst)."""
    if custom:
        return Path(custom) / f"{APP_DIR_NAME}-Cache"
    return local_dir() / "cache"


def logs_dir() -> Path:
    return local_dir() / "logs"


def backups_dir() -> Path:
    return data_dir() / "backups"


def db_path() -> Path:
    return data_dir() / "vrcgm.db"


def ensure_dirs() -> None:
    for d in (data_dir(), cache_dir(), logs_dir(), backups_dir()):
        d.mkdir(parents=True, exist_ok=True)
