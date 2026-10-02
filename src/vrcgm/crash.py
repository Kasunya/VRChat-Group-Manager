"""Absturzerfassung.

- Native Abstürze (z. B. Zugriffsverletzung in Qt): ``faulthandler`` schreibt die Python-Stacks aller Threads
  in ``logs/crash/native.log``.
- Unbehandelte Python-Fehler im UI-Thread, in Threads und in ``__del__`` werden als Bericht gespeichert.
- Qt-Warnungen/-Fehler landen im App-Log (``qt``-Logger).
- Beim Start wird eine Sitzungsmarkierung angelegt und beim sauberen Beenden entfernt. Existiert sie beim
  nächsten Start noch, wurde die App unerwartet beendet: dann entsteht ein Absturzbericht mit den letzten
  Logzeilen und dem nativen Stack.
Berichte enthalten keine Cookies, Tokens oder Passwörter (``logsetup.redact``).
"""
from __future__ import annotations

import faulthandler
import json
import logging
import platform
import sys
import threading
import traceback
from datetime import datetime
from pathlib import Path

from . import APP_NAME, __version__
from .logsetup import redact

log = logging.getLogger("vrcgm.crash")
SESSION_HEADER = "=== Session"


class CrashReporter:
    def __init__(self, logs_dir: Path):
        self.logs_dir = Path(logs_dir)
        self.dir = self.logs_dir / "crash"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.marker = self.dir / "session.running"
        self.native_log = self.dir / "native.log"
        self._native_fh = None
        self.previous_crash: Path | None = None
        self.on_report = None  # Callback(path) für die UI

    # ---------------------------------------------------------------- Start/Ende
    def start(self) -> None:
        if self.marker.exists():
            self.previous_crash = self._report_previous_session()
        self._rotate_native_log()
        self._native_fh = open(self.native_log, "a", encoding="utf-8", buffering=1)
        self._native_fh.write(f"\n{SESSION_HEADER} {datetime.now():%Y-%m-%d %H:%M:%S} · {APP_NAME} {__version__} ===\n")
        self._native_fh.flush()
        faulthandler.enable(file=self._native_fh, all_threads=True)
        self.marker.write_text(json.dumps({"started": datetime.now().isoformat(timespec="seconds"),
                                           "version": __version__}), encoding="utf-8")
        sys.excepthook = self._excepthook
        threading.excepthook = self._thread_excepthook
        sys.unraisablehook = self._unraisable

    def clean_exit(self) -> None:
        try:
            self.marker.unlink()
        except OSError:
            pass
        try:
            faulthandler.disable()
            if self._native_fh:
                self._native_fh.close()
        except Exception:  # noqa: BLE001
            pass

    def install_qt_handler(self) -> None:
        from PySide6.QtCore import QtMsgType, qInstallMessageHandler
        qt_log = logging.getLogger("qt")
        levels = {QtMsgType.QtDebugMsg: logging.DEBUG, QtMsgType.QtInfoMsg: logging.INFO,
                  QtMsgType.QtWarningMsg: logging.WARNING, QtMsgType.QtCriticalMsg: logging.ERROR,
                  QtMsgType.QtFatalMsg: logging.CRITICAL}

        def handler(mode, context, message):
            level = levels.get(mode, logging.WARNING)
            where = f" ({context.file}:{context.line})" if context and context.file else ""
            qt_log.log(level, "%s%s", message, where)
            if mode == QtMsgType.QtFatalMsg:
                self.write_report("Fatal Qt error", message)
        qInstallMessageHandler(handler)

    # ---------------------------------------------------------------- Berichte
    def _system_info(self) -> str:
        try:
            from PySide6 import __version__ as pyside
        except Exception:  # noqa: BLE001
            pyside = "?"
        return (f"App:      {APP_NAME} {__version__}\n"
                f"System:   {platform.platform()}\n"
                f"Python:   {sys.version.split()[0]}  PySide6: {pyside}\n"
                f"Build:    {'installed app' if getattr(sys, 'frozen', False) else 'source code'}\n")

    def _log_tail(self, lines: int = 150) -> str:
        path = self.logs_dir / "vrcgm.log"
        try:
            return "".join(path.read_text(encoding="utf-8", errors="replace").splitlines(True)[-lines:])
        except OSError:
            return "(no app log)"

    def write_report(self, title: str, details: str) -> Path | None:
        try:
            path = self.dir / f"crash-{datetime.now():%Y%m%d-%H%M%S-%f}.txt"
            text = (f"{APP_NAME} – crash report\n{'=' * 60}\n{title}\n"
                    f"Time:     {datetime.now():%Y-%m-%d %H:%M:%S}\n{self._system_info()}\n"
                    f"--- Details ---\n{details}\n\n--- Last lines of the app log ---\n{self._log_tail()}")
            path.write_text(redact(text), encoding="utf-8")
            self._cleanup()
            log.error("Crash report saved: %s", path.name)
            if self.on_report:
                try:
                    self.on_report(path)
                except Exception:  # noqa: BLE001
                    pass
            return path
        except OSError:
            return None

    def _report_previous_session(self) -> Path | None:
        try:
            info = json.loads(self.marker.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            info = {}
        native = "(no native stack information – the process was ended without a fault, e.g. killed)"
        try:
            text = self.native_log.read_text(encoding="utf-8", errors="replace")
            last = text.rsplit(SESSION_HEADER, 1)[-1]
            body = last.split("\n", 1)[1].strip() if "\n" in last else ""
            if body:
                native = body
        except OSError:
            pass
        return self.write_report(
            f"The app was closed unexpectedly (started {info.get('started', '?')}, version {info.get('version', '?')}).",
            "Native stack at the time of the crash:\n" + native)

    def _rotate_native_log(self) -> None:
        try:
            if self.native_log.exists() and self.native_log.stat().st_size > 2_000_000:
                self.native_log.replace(self.native_log.with_suffix(".old.log"))
        except OSError:
            pass

    def _cleanup(self, keep: int = 30) -> None:
        for old in sorted(self.dir.glob("crash-*.txt"))[:-keep]:
            try:
                old.unlink()
            except OSError:
                pass

    def reports(self) -> list[Path]:
        return sorted(self.dir.glob("crash-*.txt"), reverse=True)

    # ---------------------------------------------------------------- Hooks
    def _excepthook(self, exc_type, exc, tb) -> None:
        text = "".join(traceback.format_exception(exc_type, exc, tb))
        log.error("Unhandled error:\n%s", text)
        self.write_report(f"Unhandled error: {exc_type.__name__}", text)

    def _thread_excepthook(self, args) -> None:
        text = "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback))
        name = args.thread.name if args.thread else "?"
        log.error("Unhandled error in thread %s:\n%s", name, text)
        self.write_report(f"Unhandled error in thread {name}", text)

    def _unraisable(self, unraisable) -> None:
        text = "".join(traceback.format_exception(unraisable.exc_type, unraisable.exc_value,
                                                  unraisable.exc_traceback))
        log.warning("Unraisable error (%s):\n%s", unraisable.err_msg, text)


_reporter: CrashReporter | None = None


def init(logs_dir: Path) -> CrashReporter:
    global _reporter
    _reporter = CrashReporter(logs_dir)
    _reporter.start()
    return _reporter


def reporter() -> CrashReporter | None:
    return _reporter
