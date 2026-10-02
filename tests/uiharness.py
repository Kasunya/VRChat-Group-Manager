"""Startet die echte Oberfläche gegen die Fake-API (für UI-Tests und Screenshots)."""
from __future__ import annotations

import os
import shutil
import time
from pathlib import Path

import httpx

import fakeapi

DATA = Path(__file__).parent / "data"


def pump(ms: int = 300) -> None:
    from PySide6.QtWidgets import QApplication
    end = time.monotonic() + ms / 1000
    while time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(0.01)


def wait_for(pred, timeout_ms: int = 5000) -> bool:
    from PySide6.QtWidgets import QApplication
    end = time.monotonic() + timeout_ms / 1000
    while time.monotonic() < end:
        QApplication.processEvents()
        if pred():
            return True
        time.sleep(0.01)
    return False


def build(tmp: Path, theme_name: str | None = None):
    os.environ["VRCGM_DATA_DIR"] = str(tmp)
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from vrcgm.core.logwatcher import LogWatcher
    from vrcgm.storage import paths
    from vrcgm.storage.db import Database
    from vrcgm.storage.settings import Settings
    from vrcgm.ui import anim
    from vrcgm.ui.context import AppContext
    from vrcgm.ui.images import init_images
    from vrcgm.ui.main_window import MainWindow
    from vrcgm.ui.theme import ThemeManager, set_theme_manager
    paths.ensure_dirs()
    db = Database(paths.db_path())
    settings = Settings(db)
    if theme_name:
        settings.set("theme", theme_name)
    anim.bind_settings(settings)
    tm = ThemeManager(settings, db)
    set_theme_manager(tm)
    tm.apply()
    images = init_images(paths.cache_dir())
    logdir = tmp / "vrclogs"
    logdir.mkdir(exist_ok=True)
    shutil.copy(DATA / "output_log_2026-10-02_12-00-00.txt", logdir)
    watcher = LogWatcher(logdir, autostart=False)
    watcher.poll()
    ctx = AppContext(db, settings, watcher)
    ctx.client_options = {"transport": httpx.MockTransport(fakeapi.handler), "min_interval": 0}
    images.client_getter = lambda: ctx.api.client if ctx.api else None
    win = MainWindow(ctx)
    win.resize(1400, 880)
    return app, ctx, win


def login_and_open(ctx, win) -> None:
    from vrcgm.api import VRChatApi
    client = ctx.make_client({"auth": "authcookie_test"})
    user = VRChatApi(client).auth.current_user()
    ctx.start_session(client, user, save=True)
    assert wait_for(lambda: bool(win.groups.groups)), "Gruppen wurden nicht geladen"
    win.groups.open_group(fakeapi.GID)
    assert wait_for(lambda: win.stack.currentWidget() is win.shell), "Gruppe wurde nicht geöffnet"
    wait_for(lambda: ctx.members_complete, 5000)
