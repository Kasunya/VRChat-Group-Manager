import json
import zipfile

import pytest

from vrcgm.logsetup import redact
from vrcgm.storage import dpapi
from vrcgm.storage.backup import BackupError, auto_backup, export_backup, import_backup
from vrcgm.storage.db import Database
from vrcgm.storage.migration import migrate_legacy
from vrcgm.storage.modstore import ModStore
from vrcgm.storage.sessions import SessionStore


@pytest.fixture
def db(tmp_path):
    d = Database(tmp_path / "t.db")
    yield d
    d.close()


def test_schema_version(db):
    assert db.schema_version == 1


def test_case_ids_sequential(db):
    s = ModStore(db)
    a = s.add(user_id="usr_1", user_name="A", action="WARN", kind="LOCAL", reason="x")
    b = s.add(user_id="usr_1", user_name="A", action="GROUP_BAN", kind="VRCHAT API")
    assert (a["case_id"], b["case_id"]) == ("C-00001", "C-00002")
    assert [e["case_id"] for e in s.history("usr_1")] == ["C-00002", "C-00001"]
    assert len(s.search(text="GROUP_BAN")) == 1
    assert len(s.search(kinds=["LOCAL"])) == 1


def test_csv_and_json_export(db):
    s = ModStore(db)
    s.add(user_id="usr_1", user_name="Äpfel", action="WARN", kind="LOCAL", reason="Grund; mit Semikolon")
    rows = s.search()
    csv_text = ModStore.to_csv(rows)
    assert csv_text.startswith("﻿case_id;") and "Äpfel" in csv_text
    data = json.loads(ModStore.to_json(rows))
    assert data["format"] == "vrcgm-moderation" and data["entries"][0]["user_name"] == "Äpfel"


def test_session_encrypted_and_not_exported(db, tmp_path):
    ss = SessionStore(db)
    assert ss.save({"id": "usr_me", "displayName": "Me"}, {"auth": "authcookie_secret123"})
    raw = db.session_blob("usr_me")
    assert b"authcookie_secret123" not in raw
    assert ss.load("usr_me") == {"auth": "authcookie_secret123"}
    path = export_backup(db, tmp_path / "b.vrcgm")["path"]
    with zipfile.ZipFile(path) as zf:
        blob = b"".join(zf.read(n) for n in zf.namelist())
    assert b"authcookie_secret123" not in blob
    assert b"sessions" not in zf.namelist().__repr__().encode()


def test_backup_roundtrip_merge_and_replace(db, tmp_path):
    s = ModStore(db)
    s.add(user_id="usr_1", user_name="A", action="WARN", kind="LOCAL")
    db.set_setting("theme", "Hell")
    db.set_ban_note("grp_1", "usr_9", "X", "Spam")
    db.save_theme("Mein Theme", {"accent": "#ff0000"})
    info = export_backup(db, tmp_path / "sicherung")
    assert info["path"].endswith(".vrcgm") and info["tables"]["mod_cases"] == 1

    other = Database(tmp_path / "o.db")
    ModStore(other).add(user_id="usr_2", user_name="B", action="NOTE", kind="LOCAL")  # kollidiert mit C-00001
    res = import_backup(other, info["path"])
    assert res["imported"]["mod_cases"] == 1
    cases = ModStore(other).search()
    assert sorted(c["case_id"] for c in cases) == ["C-00001", "C-00002"]
    assert other.get_setting("theme") == "Hell"
    assert other.ban_notes("grp_1")["usr_9"]["reason"] == "Spam"
    # erneuter Import erzeugt keine Duplikate
    import_backup(other, info["path"])
    assert len(ModStore(other).search()) == 2
    import_backup(other, info["path"], replace=True)
    assert len(ModStore(other).search()) == 1
    other.close()


def test_invalid_backup(tmp_path, db):
    bad = tmp_path / "x.vrcgm"
    bad.write_bytes(b"kein zip")
    with pytest.raises(BackupError):
        import_backup(db, bad)
    with zipfile.ZipFile(tmp_path / "y.vrcgm", "w") as zf:
        zf.writestr("manifest.json", json.dumps({"format": "anderes"}))
    with pytest.raises(BackupError):
        import_backup(db, tmp_path / "y.vrcgm")


def test_auto_backup_once_per_day(db, tmp_path):
    assert auto_backup(db, tmp_path / "bk") is not None
    assert auto_backup(db, tmp_path / "bk") is None


def test_legacy_migration_deletes_plaintext(db, tmp_path):
    (tmp_path / "accounts.json").write_text(json.dumps({"accounts": [
        {"id": "usr_me", "display_name": "Me", "username": "me", "cookies": {"auth": "authcookie_x"}}]}),
        encoding="utf-8")
    (tmp_path / "groups.json").write_text(json.dumps([{"id": "grp_1", "name": "G"}]), encoding="utf-8")
    (tmp_path / "moderation.json").write_text(json.dumps({"entries": [
        {"id": "ab", "date": "2026-01-01T10:00:00", "user_id": "usr_2", "user_name": "B", "action": "warn",
         "reason": "r", "moderator": "Me", "source": "LOCAL", "group_id": "grp_1"}]}), encoding="utf-8")
    res = migrate_legacy(db, tmp_path)
    assert res == {"accounts": 1, "groups": 1, "cases": 1}
    assert not (tmp_path / "accounts.json").exists()
    assert SessionStore(db).load("usr_me") == {"auth": "authcookie_x"}
    assert db.recent_groups("usr_me")[0]["group_id"] == "grp_1"
    assert ModStore(db).history("usr_2")[0]["created_at"] == "2026-01-01T10:00:00"
    assert migrate_legacy(db, tmp_path) == {}  # nur einmal


def test_dpapi_roundtrip():
    assert dpapi.unprotect(dpapi.protect(b"geheim")) == b"geheim"


def test_log_redaction():
    text = redact("Cookie: auth=authcookie_1234abcd-0000; twoFactorAuth=xyz.abc and Authorization: Basic Zm9vOmJhcg==")
    assert "1234abcd" not in text and "xyz.abc" not in text and "Zm9v" not in text


def test_2fa_device_survives_expired_session(db):
    """Abgelaufene Sitzung: das gemerkte 2FA-Gerät bleibt, Login braucht dann nur das Passwort."""
    ss = SessionStore(db)
    user = {"id": "usr_dev", "displayName": "Dev", "username": "devname"}
    assert ss.save(user, {"auth": "authcookie_a", "twoFactorAuth": "tfa_b"})
    ss.discard("usr_dev")
    assert ss.load("usr_dev") is None
    assert ss.device_cookies("DevName") == {"twoFactorAuth": "tfa_b"}
    assert ss.device_cookies("someone") == {}
    assert [a["user_id"] for a in ss.accounts()] == ["usr_dev"]
    ss.forget("usr_dev")
    assert ss.device_cookies("devname") == {}


def test_saved_password_encrypted_and_forgotten(db):
    ss = SessionStore(db)
    assert ss.save_password("usr_pw", "name", "s3cret")
    raw = db.session_blob("pw:usr_pw")
    assert raw and b"s3cret" not in raw  # DPAPI-verschlüsselt
    assert ss.password("usr_pw") == ("name", "s3cret")
    db.remove_account("usr_pw")
    assert ss.password("usr_pw") is None
