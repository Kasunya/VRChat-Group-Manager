"""Sprachen (Vollständigkeit, Platzhalter) und Absturzerfassung."""
import faulthandler
import re
import sys
import threading

import pytest

from vrcgm import i18n
from vrcgm.core.actions import ACTIONS
from vrcgm.core.permissions import KNOWN_PERMISSIONS
from vrcgm.i18n import de

PLACEHOLDER = re.compile(r"\{(\w+)\}")


@pytest.fixture
def english():
    i18n.set_language("en")
    yield
    i18n.set_language("de")


@pytest.mark.parametrize("lang", [code for code in i18n.languages() if code != "de"])
def test_language_complete_with_same_placeholders(lang):
    texts = i18n._CATALOGS[lang]
    assert set(texts) == set(de.TEXTS), (sorted(set(de.TEXTS) - set(texts)), sorted(set(texts) - set(de.TEXTS)))
    for key, value in de.TEXTS.items():
        if key.startswith("fmt."):
            continue
        assert set(PLACEHOLDER.findall(value)) == set(PLACEHOLDER.findall(texts[key])), key


def test_dynamic_keys_exist():
    for a in ACTIONS:
        assert f"action.{a}" in de.TEXTS and f"action.{a}.desc" in de.TEXTS
    for p in KNOWN_PERMISSIONS:
        assert f"perm.{p}" in de.TEXTS


def test_english_texts(english):
    from vrcgm.api.errors import error_for
    from vrcgm.core.fields import fmt_dt
    from vrcgm.core.location import region_label
    from vrcgm.core.permissions import GroupContext
    assert i18n.tr("nav.members") == "Members"
    assert str(error_for(401)) == "VRChat session expired. Please log in again."
    assert ACTIONS["group_ban"].label == "Group ban"
    assert GroupContext().check("group_ban").reason == "Your role is missing the permission “Manage bans”."
    assert region_label("eu") == "Europe"
    assert fmt_dt("2026-10-02T12:30:00") == "2026-10-02 12:30"


def test_unknown_language_falls_back_to_german():
    i18n.set_language("xx")
    assert i18n.current() == "de" and i18n.tr("nav.members") == "Mitglieder"


def test_crash_report_for_previous_session(tmp_path):
    from vrcgm.crash import SESSION_HEADER, CrashReporter
    crash_dir = tmp_path / "crash"
    crash_dir.mkdir()
    (crash_dir / "session.running").write_text('{"started": "2026-10-02T18:33:17", "version": "1.0.2"}')
    (crash_dir / "native.log").write_text(
        f"{SESSION_HEADER} 2026-10-02 18:33:17 · VRChat Group Manager 1.0.2 ===\n"
        "Windows fatal exception: access violation\n\nThread 0x1 (most recent call first):\n  File \"x.py\", line 1\n")
    (tmp_path / "vrcgm.log").write_text("INFO Cookie: auth=authcookie_secret-1234\n")
    rep = CrashReporter(tmp_path)
    old_hooks = (sys.excepthook, threading.excepthook, sys.unraisablehook)
    try:
        rep.start()
        assert rep.previous_crash is not None
        text = rep.previous_crash.read_text(encoding="utf-8")
        assert "access violation" in text and "1.0.2" in text
        assert "authcookie_secret" not in text  # Tokens geschwärzt
        assert (crash_dir / "session.running").exists()
        rep.clean_exit()
        assert not (crash_dir / "session.running").exists()
    finally:
        sys.excepthook, threading.excepthook, sys.unraisablehook = old_hooks
        faulthandler.enable()


def test_python_exception_writes_report(tmp_path):
    from vrcgm.crash import CrashReporter
    rep = CrashReporter(tmp_path)
    try:
        raise ValueError("kaputt")
    except ValueError:
        rep._excepthook(*sys.exc_info())
    reports = rep.reports()
    assert len(reports) == 1 and "kaputt" in reports[0].read_text(encoding="utf-8")


def test_worker_callbacks_run_in_ui_thread():
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QThread
    from PySide6.QtWidgets import QApplication
    from uiharness import wait_for
    from vrcgm.ui.worker import run_async
    app = QApplication.instance() or QApplication([])
    main = app.thread()
    seen = {}

    def work(progress):
        seen["worker"] = QThread.currentThread() != main
        progress(1)
        return 42
    run_async(work, lambda r: seen.update(ok=r, ok_main=QThread.currentThread() == main),
              on_progress=lambda v: seen.update(prog_main=QThread.currentThread() == main))
    run_async(lambda: 1 / 0, None, lambda e: seen.update(err=type(e).__name__))
    assert wait_for(lambda: "ok" in seen and "err" in seen)
    assert seen == {"worker": True, "ok": 42, "ok_main": True, "prog_main": True, "err": "ZeroDivisionError"}
