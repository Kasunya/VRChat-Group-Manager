"""Einmalige Übernahme der Daten aus dem Altbestand (customtkinter-Version).

- accounts.json   -> Accounts + DPAPI-verschlüsselte Sessions, danach wird die Klartextdatei GELÖSCHT
- groups.json     -> zuletzt genutzte Gruppen (dem zuletzt genutzten Account zugeordnet)
- moderation.json -> Moderationshistorie mit neuen Case-IDs
Die übrigen Altdateien werden in ``*.migriert`` umbenannt (nicht gelöscht).
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

from .db import Database
from .modstore import ModStore
from .sessions import SessionStore

log = logging.getLogger(__name__)


def migrate_legacy(db: Database, folder: Path) -> dict:
    done = db.query("SELECT value FROM meta WHERE key='legacy_migrated'")
    if done:
        return {}
    result = {"accounts": 0, "groups": 0, "cases": 0}
    sessions, store = SessionStore(db), ModStore(db)
    first_account = ""

    acc_file = folder / "accounts.json"
    if acc_file.exists():
        try:
            data = json.loads(acc_file.read_text(encoding="utf-8"))
            for a in data.get("accounts", []):
                cookies = {k: v for k, v in (a.get("cookies") or {}).items() if k in ("auth", "twoFactorAuth")}
                user = {"id": a.get("id"), "displayName": a.get("display_name", ""),
                        "username": a.get("username", ""), "userIcon": a.get("avatar_url", "")}
                if user["id"] and sessions.save(user, cookies):
                    result["accounts"] += 1
                    first_account = first_account or user["id"]
            acc_file.unlink()  # Klartext-Cookies nicht liegen lassen
        except (OSError, ValueError):
            log.exception("Migration accounts.json fehlgeschlagen")

    grp_file = folder / "groups.json"
    if grp_file.exists():
        try:
            for g in json.loads(grp_file.read_text(encoding="utf-8")):
                if isinstance(g, dict) and str(g.get("id", "")).startswith("grp_") and first_account:
                    db.touch_group(first_account, g["id"], g.get("name", ""), g.get("icon_url", ""))
                    result["groups"] += 1
            grp_file.replace(grp_file.with_suffix(".json.migriert"))
        except (OSError, ValueError):
            log.exception("Migration groups.json fehlgeschlagen")

    mod_file = folder / "moderation.json"
    if mod_file.exists():
        try:
            entries = json.loads(mod_file.read_text(encoding="utf-8")).get("entries", [])
            for e in sorted(entries, key=lambda x: x.get("date", "")):
                entry = store.add(user_id=e.get("user_id", ""), user_name=e.get("user_name", ""),
                                  action=str(e.get("action", "")).upper(),
                                  kind=e.get("source", "LOCAL") or "LOCAL", reason=e.get("reason", ""),
                                  moderator_name=e.get("moderator", ""), source="Altbestand",
                                  group_id=e.get("group_id", ""), details=f"legacy-id {e.get('id', '')}")
                if e.get("date"):
                    db.execute("UPDATE mod_cases SET created_at=? WHERE case_id=?", (e["date"], entry["case_id"]))
                result["cases"] += 1
            mod_file.replace(mod_file.with_suffix(".json.migriert"))
        except (OSError, ValueError):
            log.exception("Migration moderation.json fehlgeschlagen")

    for stale in ("session.json",):
        try:
            (folder / stale).unlink()
        except OSError:
            pass
    db.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('legacy_migrated', ?)", (json.dumps(result),))
    if any(result.values()):
        log.info("Altbestand übernommen: %s", result)
    return result
