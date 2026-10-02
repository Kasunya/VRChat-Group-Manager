"""Gespeicherte Logins: Accounts (Name, Bild) in der Datenbank, Cookies DPAPI-verschlüsselt.
Passwörter werden nie gespeichert."""
from __future__ import annotations

import json
import logging

from . import dpapi
from .db import Database

log = logging.getLogger(__name__)


class SessionStore:
    def __init__(self, db: Database):
        self.db = db

    def save(self, user: dict, cookies: dict) -> bool:
        uid = user.get("id")
        if not uid or not cookies.get("auth"):
            return False
        try:
            blob = dpapi.protect(json.dumps(cookies).encode("utf-8"))
        except OSError:
            log.error("Session konnte nicht verschlüsselt werden")
            return False
        self.db.upsert_account(uid, user.get("displayName", ""), user.get("username", ""),
                               user.get("userIcon") or user.get("profilePicOverrideThumbnail")
                               or user.get("currentAvatarThumbnailImageUrl", ""))
        self.db.save_session_blob(uid, blob)
        return True

    def load(self, user_id: str) -> dict | None:
        blob = self.db.session_blob(user_id)
        if not blob:
            return None
        try:
            return json.loads(dpapi.unprotect(blob).decode("utf-8"))
        except (OSError, ValueError):
            log.warning("Gespeicherte Session konnte nicht entschlüsselt werden – wird verworfen")
            self.db.delete_session(user_id)
            return None

    def discard(self, user_id: str) -> None:
        self.db.delete_session(user_id)

    def accounts(self) -> list[dict]:
        rows = self.db.accounts()
        for r in rows:
            r["has_session"] = self.db.session_blob(r["user_id"]) is not None
        return rows
