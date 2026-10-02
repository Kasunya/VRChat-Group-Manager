"""Export-/Import-Format ``.vrcgm`` (VRCGM-Datensicherung).

Aufbau (normale ZIP-Datei, mit jedem Entpacker lesbar):

    manifest.json          Formatkennung, Versionen, Erstellzeit, Anzahl Einträge je Tabelle
    data/<tabelle>.json    {"columns": [...], "rows": [{...}, ...]}
    LIESMICH.txt           Erklärung des Formats

Enthalten: Accounts (ohne Logins!), Einstellungen, zuletzt genutzte Gruppen, Moderationshistorie,
lokale Ban-Gründe, eigene Themes. Nie enthalten: Sessions/Cookies, Bild- und User-Cache.
"""
from __future__ import annotations

import json
import zipfile
from datetime import datetime
from pathlib import Path

from .. import __version__
from .db import EXPORT_TABLES, SCHEMA_VERSION, Database, now_iso

FORMAT_ID = "vrcgm-backup"
FORMAT_VERSION = 1
EXTENSION = ".vrcgm"

README = """VRChat Group Manager – Datensicherung (.vrcgm)
================================================

Diese Datei ist ein normales ZIP-Archiv.
- manifest.json: Formatkennung "vrcgm-backup", Formatversion, App-Version, Erstellzeit
- data/*.json:   eine Datei je Tabelle, Zeilen als JSON-Objekte (UTF-8)

Enthalten: Moderationshistorie (Case-IDs), lokale Ban-Gründe, Einstellungen, Themes,
zuletzt genutzte Gruppen, Accountnamen.
NICHT enthalten: Logins/Sessions, Passwörter, Cache.

Import: App > Einstellungen > Daten > "Sicherung importieren".
"""

PRIMARY_KEYS = {
    "accounts": ("user_id",),
    "settings": ("key",),
    "recent_groups": ("account_id", "group_id"),
    "mod_cases": ("case_id",),
    "ban_notes": ("group_id", "user_id"),
    "themes": ("name",),
}


class BackupError(Exception):
    pass


def export_backup(db: Database, target: Path | str) -> dict:
    target = Path(target)
    if target.suffix.lower() != EXTENSION:
        target = target.with_suffix(EXTENSION)
    counts: dict[str, int] = {}
    tmp = target.with_suffix(target.suffix + ".tmp")
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for table in EXPORT_TABLES:
            cur = db.execute(f"SELECT * FROM {table}")
            columns = [c[0] for c in cur.description]
            rows = [dict(zip(columns, r)) for r in cur.fetchall()]
            if table == "mod_cases":
                for r in rows:
                    r.pop("id", None)
                columns = [c for c in columns if c != "id"]
            counts[table] = len(rows)
            zf.writestr(f"data/{table}.json", json.dumps({"columns": columns, "rows": rows},
                                                          ensure_ascii=False, indent=1))
        manifest = {"format": FORMAT_ID, "format_version": FORMAT_VERSION, "schema_version": SCHEMA_VERSION,
                    "app_version": __version__, "created_at": now_iso(), "tables": counts}
        zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        zf.writestr("LIESMICH.txt", README)
    tmp.replace(target)
    return {"path": str(target), **manifest}


def read_backup(path: Path | str) -> tuple[dict, dict[str, list[dict]]]:
    try:
        with zipfile.ZipFile(path) as zf:
            manifest = json.loads(zf.read("manifest.json"))
            if manifest.get("format") != FORMAT_ID:
                raise BackupError("Die Datei ist keine VRCGM-Datensicherung.")
            if int(manifest.get("format_version", 0)) > FORMAT_VERSION:
                raise BackupError("Die Sicherung stammt aus einer neueren App-Version. Bitte App aktualisieren.")
            data = {}
            for table in EXPORT_TABLES:
                name = f"data/{table}.json"
                if name in zf.namelist():
                    data[table] = json.loads(zf.read(name)).get("rows", [])
            return manifest, data
    except (zipfile.BadZipFile, KeyError, ValueError) as exc:
        raise BackupError(f"Die Sicherung ist beschädigt oder unvollständig ({type(exc).__name__}).") from None


def import_backup(db: Database, path: Path | str, replace: bool = False) -> dict:
    """Importiert eine Sicherung. ``replace=False`` führt zusammen (vorhandene Daten bleiben)."""
    manifest, data = read_backup(path)
    stats: dict[str, int] = {}
    with db.transaction():
        conn = db.conn
        if replace:
            for table in EXPORT_TABLES:
                if table in data:
                    conn.execute(f"DELETE FROM {table}")
        cols_cache = {t: [r[1] for r in conn.execute(f"PRAGMA table_info({t})").fetchall()] for t in EXPORT_TABLES}
        for table in EXPORT_TABLES:
            rows = data.get(table) or []
            cols = [c for c in cols_cache[table] if c != "id"]
            n = 0
            for row in rows:
                row = {c: row.get(c) for c in cols}
                if table == "mod_cases":
                    same = conn.execute(
                        "SELECT 1 FROM mod_cases WHERE created_at=? AND IFNULL(user_id,'')=IFNULL(?,'') "
                        "AND action=? AND IFNULL(reason,'')=IFNULL(?,'')",
                        (row["created_at"], row["user_id"], row["action"], row["reason"])).fetchone()
                    if same:
                        continue  # identischer Eintrag bereits vorhanden
                    if conn.execute("SELECT 1 FROM mod_cases WHERE case_id=?", (row["case_id"],)).fetchone():
                        max_id = conn.execute("SELECT COALESCE(MAX(id),0) FROM mod_cases").fetchone()[0]
                        old = row["case_id"]
                        k = max_id + 1
                        while conn.execute("SELECT 1 FROM mod_cases WHERE case_id=?", (f"C-{k:05d}",)).fetchone():
                            k += 1
                        row["case_id"] = f"C-{k:05d}"
                        row["details"] = ((row.get("details") or "") + f" [importiert, ursprünglich {old}]").strip()
                    conn.execute(f"INSERT INTO mod_cases({','.join(cols)}) VALUES({','.join('?' * len(cols))})",
                                 tuple(row[c] for c in cols))
                else:
                    keys = PRIMARY_KEYS[table]
                    updates = ",".join(f"{c}=excluded.{c}" for c in cols if c not in keys) or f"{keys[0]}={keys[0]}"
                    conn.execute(f"INSERT INTO {table}({','.join(cols)}) VALUES({','.join('?' * len(cols))}) "
                                 f"ON CONFLICT({','.join(keys)}) DO UPDATE SET {updates}",
                                 tuple(row[c] for c in cols))
                n += 1
            stats[table] = n
    return {"manifest": manifest, "imported": stats}


def auto_backup(db: Database, folder: Path, keep: int = 10) -> Path | None:
    """Tägliche automatische Sicherung beim Start (die letzten ``keep`` Dateien bleiben erhalten)."""
    folder.mkdir(parents=True, exist_ok=True)
    today = datetime.now().strftime("%Y-%m-%d")
    target = folder / f"auto-{today}{EXTENSION}"
    if target.exists():
        return None
    export_backup(db, target)
    for old in sorted(folder.glob(f"auto-*{EXTENSION}"))[:-keep]:
        try:
            old.unlink()
        except OSError:
            pass
    return target
