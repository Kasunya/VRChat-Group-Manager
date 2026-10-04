"""Lokale Datenbank (SQLite, Datei ``vrcgm.db``).

Alle lokalen Daten liegen in einer einzigen, versionierten Datei. Schema-Änderungen laufen
über nummerierte Migrationen (``PRAGMA user_version``). Export/Import: siehe ``backup.py``.

Sessions (Cookies) liegen DPAPI-verschlüsselt in ``sessions`` und werden nie exportiert.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

SCHEMA_VERSION = 1

MIGRATIONS: dict[int, str] = {
    1: """
    CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
    CREATE TABLE IF NOT EXISTS accounts (
        user_id TEXT PRIMARY KEY, display_name TEXT, username TEXT, avatar_url TEXT, last_used TEXT);
    CREATE TABLE IF NOT EXISTS sessions (
        user_id TEXT PRIMARY KEY, blob BLOB NOT NULL, updated_at TEXT);
    CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
    CREATE TABLE IF NOT EXISTS recent_groups (
        account_id TEXT NOT NULL, group_id TEXT NOT NULL, name TEXT, icon_url TEXT, last_opened TEXT,
        PRIMARY KEY (account_id, group_id));
    CREATE TABLE IF NOT EXISTS mod_cases (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        case_id TEXT UNIQUE NOT NULL,
        created_at TEXT NOT NULL,
        group_id TEXT, user_id TEXT, user_name TEXT,
        action TEXT NOT NULL, kind TEXT NOT NULL,
        reason TEXT, moderator_id TEXT, moderator_name TEXT,
        source TEXT, result TEXT, details TEXT);
    CREATE INDEX IF NOT EXISTS ix_cases_user ON mod_cases(user_id);
    CREATE INDEX IF NOT EXISTS ix_cases_group ON mod_cases(group_id);
    CREATE TABLE IF NOT EXISTS ban_notes (
        group_id TEXT NOT NULL, user_id TEXT NOT NULL, user_name TEXT, reason TEXT, updated_at TEXT,
        PRIMARY KEY (group_id, user_id));
    CREATE TABLE IF NOT EXISTS themes (name TEXT PRIMARY KEY, data TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS user_cache (user_id TEXT PRIMARY KEY, data TEXT NOT NULL, fetched_at TEXT);
    """,
}

# Tabellen, die exportiert werden (Reihenfolge = Importreihenfolge). Nie: sessions, user_cache, meta.
EXPORT_TABLES = ("accounts", "settings", "recent_groups", "mod_cases", "ban_notes", "themes")


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


class Database:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        if str(path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.migrate()

    # ---------------------------------------------------------------- Basis
    def migrate(self) -> None:
        with self._lock:
            current = self.conn.execute("PRAGMA user_version").fetchone()[0]
            for version in sorted(MIGRATIONS):
                if version > current:
                    self.conn.execute("BEGIN")
                    try:
                        for stmt in MIGRATIONS[version].split(";"):
                            if stmt.strip():
                                self.conn.execute(stmt)
                        self.conn.execute(f"PRAGMA user_version={version}")
                        self.conn.execute("COMMIT")
                    except Exception:
                        self.conn.execute("ROLLBACK")
                        raise

    @property
    def schema_version(self) -> int:
        return self.conn.execute("PRAGMA user_version").fetchone()[0]

    def execute(self, sql: str, params: Iterable[Any] = ()) -> sqlite3.Cursor:
        with self._lock:
            return self.conn.execute(sql, tuple(params))

    def query(self, sql: str, params: Iterable[Any] = ()) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self.conn.execute(sql, tuple(params)).fetchall()]

    def transaction(self):
        db = self

        class _Tx:
            def __enter__(self):
                db._lock.acquire()
                db.conn.execute("BEGIN")
                return db

            def __exit__(self, exc_type, exc, tb):
                try:
                    db.conn.execute("ROLLBACK" if exc_type else "COMMIT")
                finally:
                    db._lock.release()
                return False
        return _Tx()

    def close(self) -> None:
        with self._lock:
            self.conn.close()

    # ---------------------------------------------------------------- Einstellungen
    def get_setting(self, key: str, default: Any = None) -> Any:
        row = self.query("SELECT value FROM settings WHERE key=?", (key,))
        if not row:
            return default
        try:
            return json.loads(row[0]["value"])
        except (TypeError, ValueError):
            return default

    def set_setting(self, key: str, value: Any) -> None:
        self.execute("INSERT INTO settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                     (key, json.dumps(value, ensure_ascii=False)))

    def all_settings(self) -> dict:
        out = {}
        for r in self.query("SELECT key, value FROM settings"):
            try:
                out[r["key"]] = json.loads(r["value"])
            except (TypeError, ValueError):
                pass
        return out

    # ---------------------------------------------------------------- Accounts
    def upsert_account(self, user_id: str, display_name: str, username: str, avatar_url: str) -> None:
        self.execute("""INSERT INTO accounts(user_id, display_name, username, avatar_url, last_used)
                        VALUES(?,?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET display_name=excluded.display_name,
                        username=excluded.username, avatar_url=excluded.avatar_url, last_used=excluded.last_used""",
                     (user_id, display_name, username, avatar_url, now_iso()))

    def accounts(self) -> list[dict]:
        return self.query("SELECT * FROM accounts ORDER BY last_used DESC")

    def remove_account(self, user_id: str) -> None:
        with self.transaction():
            self.conn.execute("DELETE FROM accounts WHERE user_id=?", (user_id,))
            self.conn.execute("DELETE FROM sessions WHERE user_id IN (?, ?, ?)",
                              (user_id, "2fa:" + user_id, "pw:" + user_id))

    # ---------------------------------------------------------------- Sessions (verschlüsselt)
    def save_session_blob(self, user_id: str, blob: bytes) -> None:
        self.execute("""INSERT INTO sessions(user_id, blob, updated_at) VALUES(?,?,?)
                        ON CONFLICT(user_id) DO UPDATE SET blob=excluded.blob, updated_at=excluded.updated_at""",
                     (user_id, blob, now_iso()))

    def session_blob(self, user_id: str) -> bytes | None:
        row = self.query("SELECT blob FROM sessions WHERE user_id=?", (user_id,))
        return bytes(row[0]["blob"]) if row else None

    def delete_session(self, user_id: str) -> None:
        self.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))

    # ---------------------------------------------------------------- Zuletzt genutzte Gruppen
    def touch_group(self, account_id: str, group_id: str, name: str, icon_url: str) -> None:
        self.execute("""INSERT INTO recent_groups(account_id, group_id, name, icon_url, last_opened) VALUES(?,?,?,?,?)
                        ON CONFLICT(account_id, group_id) DO UPDATE SET name=excluded.name,
                        icon_url=excluded.icon_url, last_opened=excluded.last_opened""",
                     (account_id, group_id, name, icon_url, now_iso()))

    def recent_groups(self, account_id: str) -> list[dict]:
        return self.query("SELECT * FROM recent_groups WHERE account_id=? ORDER BY last_opened DESC", (account_id,))

    # ---------------------------------------------------------------- Ban-Gründe (LOCAL)
    def set_ban_note(self, group_id: str, user_id: str, user_name: str, reason: str) -> None:
        self.execute("""INSERT INTO ban_notes(group_id, user_id, user_name, reason, updated_at) VALUES(?,?,?,?,?)
                        ON CONFLICT(group_id, user_id) DO UPDATE SET reason=excluded.reason,
                        user_name=excluded.user_name, updated_at=excluded.updated_at""",
                     (group_id, user_id, user_name, reason, now_iso()))

    def ban_notes(self, group_id: str) -> dict[str, dict]:
        return {r["user_id"]: r for r in self.query("SELECT * FROM ban_notes WHERE group_id=?", (group_id,))}

    # ---------------------------------------------------------------- Themes
    def save_theme(self, name: str, data: dict) -> None:
        self.execute("INSERT INTO themes(name, data) VALUES(?,?) ON CONFLICT(name) DO UPDATE SET data=excluded.data",
                     (name, json.dumps(data, ensure_ascii=False)))

    def themes(self) -> dict[str, dict]:
        out = {}
        for r in self.query("SELECT name, data FROM themes ORDER BY name"):
            try:
                out[r["name"]] = json.loads(r["data"])
            except ValueError:
                pass
        return out

    def delete_theme(self, name: str) -> None:
        self.execute("DELETE FROM themes WHERE name=?", (name,))

    # ---------------------------------------------------------------- User-Cache
    def cache_user(self, user: dict) -> None:
        uid = user.get("id")
        if uid:
            self.execute("""INSERT INTO user_cache(user_id, data, fetched_at) VALUES(?,?,?)
                            ON CONFLICT(user_id) DO UPDATE SET data=excluded.data, fetched_at=excluded.fetched_at""",
                         (uid, json.dumps(user, ensure_ascii=False), now_iso()))

    def cached_user(self, user_id: str) -> dict | None:
        row = self.query("SELECT data FROM user_cache WHERE user_id=?", (user_id,))
        return json.loads(row[0]["data"]) if row else None

    def clear_user_cache(self) -> None:
        self.execute("DELETE FROM user_cache")
