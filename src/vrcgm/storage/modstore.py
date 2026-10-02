"""Moderationshistorie (LOCAL) mit Case-IDs – Nachfolger von ``ModStore`` aus dem Altbestand.

Jede Moderationsaktion (lokal oder über die API, aus jeder Ansicht) landet hier.
"""
from __future__ import annotations

import csv
import io
import json
from typing import Iterable

from .db import Database, now_iso

FIELDS = ("case_id", "created_at", "group_id", "user_id", "user_name", "action", "kind", "reason",
          "moderator_id", "moderator_name", "source", "result", "details")


class ModStore:
    def __init__(self, db: Database):
        self.db = db
        self.listeners: list = []

    def _next_case_id(self) -> str:
        row = self.db.query("SELECT MAX(id) AS m FROM mod_cases")
        n = (row[0]["m"] or 0) + 1
        while self.db.query("SELECT 1 FROM mod_cases WHERE case_id=?", (f"C-{n:05d}",)):
            n += 1
        return f"C-{n:05d}"

    def add(self, *, user_id: str, user_name: str, action: str, kind: str, reason: str = "",
            moderator_id: str = "", moderator_name: str = "", source: str = "", group_id: str = "",
            result: str = "ok", details: str = "") -> dict:
        with self.db.transaction():
            entry = {"case_id": self._next_case_id(), "created_at": now_iso(), "group_id": group_id,
                     "user_id": user_id, "user_name": user_name, "action": action, "kind": kind,
                     "reason": reason or "", "moderator_id": moderator_id, "moderator_name": moderator_name,
                     "source": source, "result": result, "details": details}
            self.db.conn.execute(f"INSERT INTO mod_cases({','.join(FIELDS)}) VALUES({','.join('?' * len(FIELDS))})",
                                 tuple(entry[f] for f in FIELDS))
        for cb in list(self.listeners):
            try:
                cb(entry)
            except Exception:  # noqa: BLE001
                pass
        return entry

    def history(self, user_id: str) -> list[dict]:
        return self.db.query("SELECT * FROM mod_cases WHERE user_id=? ORDER BY created_at DESC, id DESC", (user_id,))

    def search(self, text: str = "", group_id: str = "", kinds: Iterable[str] = (), actions: Iterable[str] = (),
               date_from: str = "", date_to: str = "", limit: int = 5000) -> list[dict]:
        sql, params = ["SELECT * FROM mod_cases WHERE 1=1"], []
        if group_id:
            sql.append("AND (group_id=? OR group_id='' OR group_id IS NULL)")
            params.append(group_id)
        kinds, actions = list(kinds), list(actions)
        if kinds:
            sql.append(f"AND kind IN ({','.join('?' * len(kinds))})")
            params += kinds
        if actions:
            sql.append(f"AND action IN ({','.join('?' * len(actions))})")
            params += actions
        if date_from:
            sql.append("AND created_at >= ?")
            params.append(date_from)
        if date_to:
            sql.append("AND created_at <= ?")
            params.append(date_to + "T23:59:59")
        if text:
            like = f"%{text}%"
            sql.append("AND (case_id LIKE ? OR user_id LIKE ? OR user_name LIKE ? OR reason LIKE ? "
                       "OR moderator_name LIKE ? OR action LIKE ?)")
            params += [like] * 6
        sql.append("ORDER BY created_at DESC, id DESC LIMIT ?")
        params.append(limit)
        return self.db.query(" ".join(sql), params)

    def count_for_user(self, user_id: str, action: str) -> int:
        row = self.db.query("SELECT COUNT(*) AS c FROM mod_cases WHERE user_id=? AND action=?", (user_id, action))
        return row[0]["c"]

    def actions(self) -> list[str]:
        return [r["action"] for r in self.db.query("SELECT DISTINCT action FROM mod_cases ORDER BY action")]

    # ---------------------------------------------------------------- Export
    @staticmethod
    def to_csv(rows: list[dict]) -> str:
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=FIELDS, extrasaction="ignore", delimiter=";")
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in FIELDS})
        return "﻿" + buf.getvalue()  # BOM, damit Excel Umlaute korrekt anzeigt

    @staticmethod
    def to_json(rows: list[dict]) -> str:
        return json.dumps({"format": "vrcgm-moderation", "version": 1, "exported_at": now_iso(),
                           "entries": [{k: r.get(k, "") for k in FIELDS} for r in rows]},
                          ensure_ascii=False, indent=2)
