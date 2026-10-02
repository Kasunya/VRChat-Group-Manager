"""Einstiegspunkt der Desktop-App."""
from __future__ import annotations

import argparse
import logging
import sys
import traceback
from pathlib import Path

from . import APP_ID, APP_NAME, __version__

log = logging.getLogger("vrcgm")
_MUTEX = None


def _single_instance() -> bool:
    """Benannter Mutex: verhindert Doppelstart; der Installer erkennt darüber die laufende App (AppMutex)."""
    global _MUTEX
    if sys.platform != "win32":
        return True
    import ctypes
    _MUTEX = ctypes.windll.kernel32.CreateMutexW(None, False, "VRChatGroupManager_Mutex")
    return ctypes.windll.kernel32.GetLastError() != 183  # ERROR_ALREADY_EXISTS


def _set_app_user_model_id() -> None:
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(f"{APP_ID}.App")
        except Exception:  # noqa: BLE001
            pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="VRChatGroupManager", add_help=False)
    parser.add_argument("--smoke-test", action="store_true", help="Start prüfen und nach kurzer Zeit beenden")
    parser.add_argument("--data-dir", default="")
    args, _ = parser.parse_known_args(argv if argv is not None else sys.argv[1:])
    if args.data_dir:
        import os
        os.environ["VRCGM_DATA_DIR"] = args.data_dir

    from .storage import paths
    paths.ensure_dirs()
    from .logsetup import setup_logging
    setup_logging(paths.logs_dir())
    log.info("%s %s startet (Python %s)", APP_NAME, __version__, sys.version.split()[0])

    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QApplication, QMessageBox

    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    _set_app_user_model_id()
    app = QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setOrganizationName(APP_ID)

    if not args.smoke_test and not _single_instance():
        QMessageBox.information(None, APP_NAME, "VRChat Group Manager läuft bereits.")
        return 0

    from .storage.backup import auto_backup
    from .storage.db import Database
    from .storage.migration import migrate_legacy
    from .storage.settings import Settings
    db = Database(paths.db_path())
    try:
        migrate_legacy(db, paths.data_dir())
    except Exception:  # noqa: BLE001
        log.exception("Migration fehlgeschlagen")
    try:
        auto_backup(db, paths.backups_dir())
    except Exception:  # noqa: BLE001
        log.exception("Automatische Sicherung fehlgeschlagen")
    settings = Settings(db)

    from . import i18n
    i18n.set_language(settings.get("language"))
    from .ui import anim
    anim.bind_settings(settings)
    from .ui.theme import ThemeManager, set_theme_manager
    tm = ThemeManager(settings, db)
    set_theme_manager(tm)
    tm.apply()
    from .ui.images import init_images
    images = init_images(paths.cache_dir())

    from .core.logwatcher import LogWatcher, default_log_dir
    custom_log_dir = settings.get("vrchat_log_dir")
    watcher = LogWatcher(Path(custom_log_dir) if custom_log_dir else default_log_dir())

    from .ui.context import AppContext
    from .ui.main_window import MainWindow
    ctx = AppContext(db, settings, watcher)
    images.client_getter = lambda: ctx.api.client if ctx.api else None
    window = MainWindow(ctx)

    def excepthook(exc_type, exc, tb):
        text = "".join(traceback.format_exception(exc_type, exc, tb))
        log.error("Unbehandelter Fehler:\n%s", text)
        try:
            from .ui.widgets import ErrorDialog
            from .i18n import tr
            ErrorDialog(window, tr("error.unexpected"), text).exec()
        except Exception:  # noqa: BLE001
            pass
    sys.excepthook = excepthook

    window.show()
    if args.smoke_test:
        def finish():
            log.info("Smoke-Test erfolgreich")
            print("SMOKE-TEST OK", flush=True)
            window.close()
            app.quit()
        QTimer.singleShot(2500, finish)
    code = app.exec()
    watcher.stop()
    from .ui.worker import wait_all
    wait_all(2000)
    db.close()
    log.info("Beendet (Code %s)", code)
    return code
