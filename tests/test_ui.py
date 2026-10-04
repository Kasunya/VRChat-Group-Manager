"""UI-Smoke-Tests: alle Seiten gegen die Fake-API öffnen, Theme live wechseln, Moderation protokollieren."""
import os
import re
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

import fakeapi  # noqa: E402
from uiharness import build, login_and_open, pump, wait_for  # noqa: E402

PAGES = ["dashboard", "members", "instances", "moderation", "bans", "requests", "invites", "roles", "posts",
         "audit", "massban", "groupsettings", "settings"]


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("ui")
    app, ctx, win = build(tmp)
    win.show()
    pump(200)
    login_and_open(ctx, win)
    yield app, ctx, win
    win.close()


def test_all_pages_open(env):
    _, ctx, win = env
    for key in PAGES:
        win.shell.navigate(key)
        pump(250)
        assert win.shell.stack.currentWidget() is win.shell.pages[key]


def test_members_loaded_with_roles(env):
    _, ctx, win = env
    assert len(ctx.members) == len(fakeapi.MEMBERS)
    win.shell.navigate("members")
    assert wait_for(lambda: win.shell.pages["members"].model.rowCount() == len(fakeapi.MEMBERS))


def test_permission_gating_from_api(env):
    _, ctx, _ = env
    assert ctx.check("group_ban", fakeapi.MEMBERS[1])            # Moderator darf Member bannen
    assert not ctx.check("group_ban", fakeapi.MEMBERS[3])        # gleich hohe Rolle (Moderator)
    assert not ctx.check("role_manage")                          # Recht fehlt
    assert ctx.check("role_manage").reason.startswith("Dafür fehlt deiner Rolle die Berechtigung")


def test_profile_and_moderation_panel(env):
    _, ctx, win = env
    uid = fakeapi.MEMBERS[1]["userId"]
    ctx.open_profile.emit(uid)
    assert wait_for(lambda: win.shell.pages["profile"].content.isVisible())
    prof = win.shell.pages["profile"]
    assert "Bio" in prof.bio.text() or "Musik" in prof.bio.text()
    from vrcgm.ui.modpanel import ModerationPanel
    panel = ModerationPanel(ctx, uid, "Bjarne", "Test", win)
    panel.show()
    panel.reason.setPlainText("Testwarnung")
    panel.do("warn")
    assert ctx.modstore.history(uid)[0]["action"] == "WARN"
    assert not panel.buttons["group_ban"].isEnabled() or ctx.check("group_ban", ctx.members[uid])
    panel.close()


def test_api_action_is_logged(env):
    _, ctx, _ = env
    uid = fakeapi.MEMBERS[2]["userId"]
    done = []
    ctx.perform("group_kick", uid, "Chiara", reason="Spam", source="Test", on_done=done.append)
    assert wait_for(lambda: done)
    assert done == [True]
    entry = ctx.modstore.history(uid)[0]
    assert entry["action"] == "GROUP_KICK" and entry["kind"] == "VRCHAT API" and entry["reason"] == "Spam"
    assert uid not in ctx.members


def test_theme_switch_live(env):
    _, ctx, win = env
    from vrcgm.ui.theme import theme
    from PySide6.QtWidgets import QApplication
    theme().set_preset("Hell")
    pump(50)
    assert "#f4f5f8" in QApplication.instance().styleSheet()
    theme().set_token("accent", "#ff0066")
    assert theme().hex("accent") == "#ff0066"
    assert ctx.settings.get("theme_overrides")["accent"] == "#ff0066"
    theme().set_preset("Dunkel (VRCX)")


def test_hover_repeated_after_animation_finished(env):
    """Regression: erneutes Hovern nach beendeter Animation stürzte ab (gelöschte QVariantAnimation)."""
    _, ctx, win = env
    from vrcgm.ui.sidebar import NavButton
    from vrcgm.ui.widgets import Button, Card
    ctx.settings.set("animations", True)
    from vrcgm.ui import anim
    anim._REDUCE = False
    widgets = [Button("x"), Card(hoverable=True), NavButton("k", "Test", "users")]
    for _ in range(3):
        for w in widgets:
            w._fader.to(1.0)
        pump(300)  # Animation läuft vollständig ab
        for w in widgets:
            w._fader.to(0.0)
        pump(300)
    assert all(w._hover == 0.0 for w in widgets)
    table = win.shell.pages["members"].table
    for row in (0, 1, 0, -1, 2):
        table._hover_to(row)
        pump(250)
    assert table.hover_value(2) == 1.0 and table.hover_value(0) == 0.0


def test_segmented_indicator_follows_selection(env):
    """Regression: Markierung blieb nach dem ersten Wechsel am alten Tab stehen."""
    from vrcgm.ui import anim
    anim._REDUCE = False
    _, ctx, win = env
    ctx.settings.set("animations", True)
    seg = win.shell.pages["settings"].tabs
    for i in (1, 0, 2, 3, 0):
        seg.set_index(i)
        pump(300)
        assert abs(seg._pos.value - seg._seg_x(i)) < 0.5, (i, seg._pos.value, seg._seg_x(i))


def test_2fa_enter_key_confirms_instead_of_cancel(env):
    """Regression: Enter im 2FA-Dialog löste "Abbrechen" aus – Login ging verloren."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from vrcgm.api import VRChatApi
    from vrcgm.ui.pages.login import TwoFADialog
    _, ctx, win = env
    api = VRChatApi(ctx.make_client())
    dlg = TwoFADialog(win, ctx, api, ["emailOtp"])
    dlg.show()
    dlg.code.setFocus()
    dlg.code.setText("123456")
    QTest.keyClick(dlg.code, Qt.Key_Return)
    assert wait_for(lambda: not dlg.isVisible())
    assert dlg.result() == dlg.DialogCode.Accepted
    assert dlg.user["id"] == fakeapi.ME


def test_massban_dry_run_sends_nothing(env, monkeypatch):
    _, ctx, win = env
    page = win.shell.pages["massban"]
    calls = []
    monkeypatch.setattr(ctx.api.groups, "ban", lambda *a: calls.append(a))
    before = len(ctx.modstore.search(text="GROUP_BAN"))
    page.model.set_rows([{"input": "a", "uid": fakeapi.MEMBERS[1]["userId"], "name": "A", "status": "member"},
                         {"input": "b", "uid": fakeapi.MEMBERS[3]["userId"], "name": "B", "status": "member"}])
    assert page.dry_run.isChecked()  # sicherer Standard
    page.ban()
    pump(200)
    assert calls == [] and len(ctx.modstore.search(text="GROUP_BAN")) == before
    assert [r["status"] for r in page.model.rows] == ["dry_ok", "denied"]  # B: gleich hohe Rolle


def test_session_expiry_returns_to_login(env):
    _, ctx, win = env
    ctx._expired.emit()
    assert wait_for(lambda: win.stack.currentWidget() is win.login)
    assert "abgelaufen" in win.login.msg.text()


def test_no_hardcoded_colors_in_widgets():
    """Alle Farben ausschließlich über Theme-Tokens: keine Hex-Farben außerhalb von theme.py."""
    root = Path(__file__).parents[1] / "src" / "vrcgm" / "ui"
    offenders = []
    for f in root.rglob("*.py"):
        if f.name == "theme.py":
            continue
        for i, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if re.search(r"#[0-9a-fA-F]{6}\b", line):
                offenders.append(f"{f.name}:{i}")
    assert offenders == []


def test_all_i18n_keys_exist():
    from vrcgm.i18n import de
    root = Path(__file__).parents[1] / "src" / "vrcgm"
    missing = set()
    for f in root.rglob("*.py"):
        for key in re.findall(r'\btr\("([a-zA-Z0-9_.]+)"', f.read_text(encoding="utf-8")):
            if not key.endswith(".") and key not in de.TEXTS:
                missing.add(key)
    assert not missing, sorted(missing)


def test_massban_parse_commas_and_lines():
    from vrcgm.ui.pages.massban import MassBanPage
    text = "Nutzer1, Nutzer2,Nutzer3\nusr_11111111-1111-1111-1111-111111111111; nutzer1\n# Kommentar, ignoriert\n\n,Nutzer4,"
    assert MassBanPage.parse_lines(text) == ["Nutzer1", "Nutzer2", "Nutzer3",
                                             "usr_11111111-1111-1111-1111-111111111111", "Nutzer4"]


def test_dialogs_embedded_in_main_window(env):
    """Dialoge und Moderationspanel liegen im Hauptfenster statt als eigene Fenster."""
    _, ctx, win = env
    from vrcgm.ui.widgets import Dialog
    d = Dialog(win, "Test")
    d.add_button("OK", "primary", "accept")
    d.show()
    pump(100)
    assert not d.isWindow() and d.window() is win and d.isVisible()
    d.accept()
    pump(100)
    win.shell.open_moderation(fakeapi.MEMBERS[1]["userId"], "Bjarne")
    pump(200)
    panel = win.shell._panels[-1]
    assert not panel.isWindow() and panel.window() is win and panel.isVisible()
    panel.reject()
    pump(100)
    assert not panel.isVisible()


def test_expired_session_relogin_with_saved_password(env):
    """Passwort merken: abgelaufene Sitzung wird automatisch erneuert statt zum Login zu springen."""
    _, ctx, win = env
    if not ctx.api:
        login_and_open(ctx, win)
    ctx.sessions.save_password(fakeapi.ME, "tester", "geheim")
    old_api = ctx.api
    ctx._expired.emit()
    assert wait_for(lambda: ctx.api is not None and ctx.api is not old_api)
    pump(100)
    assert win.stack.currentWidget() is not win.login and ctx.me["id"] == fakeapi.ME
    ctx.sessions.forget(fakeapi.ME)
    assert ctx.sessions.password(fakeapi.ME) is None
