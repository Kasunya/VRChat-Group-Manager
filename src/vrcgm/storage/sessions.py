"""Gespeicherte Logins: Accounts (Name, Bild) in der Datenbank, Cookies DPAPI-verschlüsselt.
Das Passwort nur, wenn "Passwort merken" aktiv ist (ebenfalls DPAPI, wie VRCX)."""
from __future__ import annotations

import json
import logging

from . import dpapi
from .db import Database

log = logging.getLogger(__name__)

PASSWORD = "pw:"  # optional: Zugangsdaten für automatisches Neu-Anmelden
DEVICE = "2fa:"  # eigener Eintrag für das 2FA-"Gerät merken"-Cookie: überlebt eine abgelaufene Sitzung


class SessionStore:
    def __init__(self, db: Database):
        self.db = db

    def _protect(self, data: dict) -> bytes | None:
        try:
            return dpapi.protect(json.dumps(data).encode("utf-8"))
        except OSError:
            log.error("Session could not be encrypted")
            return None

    def save(self, user: dict, cookies: dict) -> bool:
        uid = user.get("id")
        if not uid or not cookies.get("auth"):
            return False
        self.save_device(uid, cookies)
        blob = self._protect(cookies)
        if blob is None:
            return False
        self.db.upsert_account(uid, user.get("displayName", ""), user.get("username", ""),
                               user.get("userIcon") or user.get("profilePicOverrideThumbnail")
                               or user.get("currentAvatarThumbnailImageUrl", ""))
        self.db.save_session_blob(uid, blob)
        return True

    def save_device(self, uid: str, cookies: dict) -> None:
        """2FA-Cookie getrennt sichern: Läuft die Sitzung ab, reicht beim nächsten Login das Passwort (kein Code)."""
        if uid and cookies.get("twoFactorAuth"):
            blob = self._protect({"twoFactorAuth": cookies["twoFactorAuth"]})
            if blob is not None:
                self.db.save_session_blob(DEVICE + uid, blob)

    def device_cookies(self, login_name: str) -> dict:
        """Gemerktes 2FA-Cookie für einen eingegebenen Benutzernamen/Anzeigenamen (sonst leer)."""
        name = login_name.strip().lower()
        for acc in self.db.accounts():
            if name and name in ((acc.get("username") or "").lower(), (acc.get("display_name") or "").lower()):
                return self.load(DEVICE + acc["user_id"]) or {}
        return {}

    def load(self, user_id: str) -> dict | None:
        blob = self.db.session_blob(user_id)
        if not blob:
            return None
        try:
            return json.loads(dpapi.unprotect(blob).decode("utf-8"))
        except (OSError, ValueError):
            log.warning("Saved session could not be decrypted - discarded")
            self.db.delete_session(user_id)
            return None

    def discard(self, user_id: str) -> None:
        """Sitzung verwerfen (z. B. abgelaufen); das gemerkte 2FA-Gerät bleibt."""
        self.db.delete_session(user_id)

    def forget(self, user_id: str) -> None:
        """Alles zu diesem Account vergessen (Abmelden + vergessen)."""
        self.db.delete_session(user_id)
        self.db.delete_session(DEVICE + user_id)
        self.forget_password(user_id)

    # ---------------------------------------------------------------- Passwort merken (opt-in)
    def save_password(self, uid: str, username: str, password: str) -> bool:
        blob = self._protect({"u": username, "p": password}) if uid and username and password else None
        if blob is None:
            return False
        self.db.save_session_blob(PASSWORD + uid, blob)
        return True

    def password(self, uid: str) -> tuple[str, str] | None:
        d = self.load(PASSWORD + uid) if uid else None
        return (d["u"], d["p"]) if d and d.get("u") and d.get("p") else None

    def forget_password(self, uid: str) -> None:
        self.db.delete_session(PASSWORD + uid)

    def accounts(self) -> list[dict]:
        rows = self.db.accounts()
        for r in rows:
            r["has_session"] = self.db.session_blob(r["user_id"]) is not None
        return rows
