"""Einstiegspunkt der Desktop-App."""
from __future__ import annotations

import argparse
import logging
import sys
import traceback
from pathlib import Path

from . import APP_ID, APP_NAME, CHANNEL, __version__

log = logging.getLogger("vrcgm")
_MUTEX = None


def _single_instance(wait: bool = False) -> bool:
    """Benannter Mutex: verhindert Doppelstart; der Installer erkennt darüber die laufende App.
    Nach einem Neustart (``wait``) wird kurz gewartet, bis die alte Instanz beendet ist."""
    global _MUTEX
    if sys.platform != "win32":
        return True
    import ctypes
    import time
    k32 = ctypes.windll.kernel32
    for _ in range(50 if wait else 1):
        handle = k32.CreateMutexW(None, False, f"{APP_ID}_Mutex")
        if k32.GetLastError() != 183:  # ERROR_ALREADY_EXISTS
            _MUTEX = handle
            return True
        k32.CloseHandle(handle)
        time.sleep(0.2)
    return False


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
    parser.add_argument("--restarted", action="store_true", help=argparse.SUPPRESS)
    args, _ = parser.parse_known_args(argv if argv is not None else sys.argv[1:])
    if args.data_dir:
        import os
        os.environ["VRCGM_DATA_DIR"] = args.data_dir

    from .storage import paths
    paths.ensure_dirs()
    from .logsetup import setup_logging
    setup_logging(paths.logs_dir())
    from . import crash
    reporter = crash.init(paths.logs_dir())  # Absturzerfassung so früh wie möglich
    log.info("%s %s starting (channel %s, Python %s)", APP_NAME, __version__, CHANNEL, sys.version.split()[0])
    if reporter.previous_crash:
        log.warning("Previous session ended unexpectedly: %s", reporter.previous_crash.name)

    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QApplication, QMessageBox

    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    _set_app_user_model_id()
    app = QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setOrganizationName(APP_ID)
    reporter.install_qt_handler()

    # Speicherbereinigung nur im UI-Thread: Python soll Qt-Objekte nie in Hintergrund-Threads freigeben.
    import gc
    gc.disable()
    gc_timer = QTimer()
    gc_timer.timeout.connect(lambda: gc.collect())
    gc_timer.start(15000)

    if not args.smoke_test and not _single_instance(wait=args.restarted):
        reporter.clean_exit()
        QMessageBox.information(None, APP_NAME, "VRChat Group Manager läuft bereits. / is already running.")
        return 0

    from .storage.backup import auto_backup
    from .storage.db import Database
    from .storage.migration import migrate_legacy
    from .storage.settings import Settings
    db = Database(paths.db_path())
    try:
        migrate_legacy(db, paths.data_dir())
    except Exception:  # noqa: BLE001
        log.exception("Migration failed")
    try:
        auto_backup(db, paths.backups_dir())
    except Exception:  # noqa: BLE001
        log.exception("Automatic backup failed")
    settings = Settings(db)

    from . import i18n
    lang = settings.get("language") or i18n.detect_system_language()
    i18n.set_language(lang)
    log.info("Language: %s", i18n.current())
    from .ui import anim
    anim.bind_settings(settings)
    from .ui.theme import ThemeManager, set_theme_manager
    tm = ThemeManager(settings, db)
    set_theme_manager(tm)
    tm.apply()
    from .ui.images import init_images
    images = init_images(paths.cache_dir(settings.get("cache_dir") or ""))

    from .core.logwatcher import LogWatcher, default_log_dir
    custom_log_dir = settings.get("vrchat_log_dir")
    watcher = LogWatcher(Path(custom_log_dir) if custom_log_dir else default_log_dir())

    from .ui.context import AppContext
    from .ui.main_window import MainWindow
    ctx = AppContext(db, settings, watcher)
    images.client_getter = lambda: ctx.api.client if ctx.api else None
    window = MainWindow(ctx)

    # Fehlerdialog: nie verschachtelt (früher führte eine Fehlerkette zu einem Stack-Überlauf),
    # höchstens ein Dialog gleichzeitig, Folgefehler landen nur im Log/Bericht.
    dialog_state = {"open": False, "last": 0.0}

    def show_error(text: str) -> None:
        import time
        if dialog_state["open"] or time.monotonic() - dialog_state["last"] < 3:
            return
        dialog_state["open"] = True
        try:
            from .i18n import tr
            from .ui.widgets import ErrorDialog
            ErrorDialog(window, tr("error.unexpected"), text).exec()
        except Exception:  # noqa: BLE001
            log.exception("Error dialog could not be shown")
        finally:
            dialog_state["open"] = False
            dialog_state["last"] = time.monotonic()

    def excepthook(exc_type, exc, tb):
        reporter._excepthook(exc_type, exc, tb)
        text = "".join(traceback.format_exception(exc_type, exc, tb))
        QTimer.singleShot(0, lambda: show_error(text))  # außerhalb des fehlerhaften Event-Handlers
    sys.excepthook = excepthook

    window.show()
    if reporter.previous_crash and not args.smoke_test:
        QTimer.singleShot(800, lambda: window.show_crash_notice(reporter.previous_crash))
    if args.smoke_test:
        def finish():
            log.info("Smoke test passed")
            print("SMOKE-TEST OK", flush=True)
            window.close()
            app.quit()
        QTimer.singleShot(2500, finish)
    code = app.exec()
    watcher.stop()
    from .ui.worker import wait_all
    wait_all(2000)
    db.close()
    log.info("Exited (code %s)", code)
    reporter.clean_exit()
    if getattr(window, "restart_requested", False):
        _restart(args.data_dir)
    return code


def _restart(data_dir: str = "") -> None:
    """Startet die App neu (z. B. nach einem Sprachwechsel)."""
    import subprocess
    if getattr(sys, "frozen", False):
        cmd = [sys.executable, "--restarted"]
    else:
        cmd = [sys.executable, "-m", "vrcgm", "--restarted"]
    if data_dir:
        cmd += ["--data-dir", data_dir]
    log.info("Restart: %s", " ".join(cmd[1:]))
    subprocess.Popen(cmd, close_fds=True)
