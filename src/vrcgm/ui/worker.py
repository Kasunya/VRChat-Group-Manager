"""Hintergrund-Aufgaben: Netzwerk läuft nie im UI-Thread. Ergebnisse kommen per Signal zurück."""
from __future__ import annotations

import logging
from typing import Any, Callable

import shiboken6
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot

log = logging.getLogger(__name__)

_pool = QThreadPool()
_pool.setMaxThreadCount(6)
_alive: set = set()


class _Signals(QObject):
    ok = Signal(object)
    err = Signal(object)
    progress = Signal(object)


class _Task(QRunnable):
    def __init__(self, fn: Callable, signals: _Signals, with_progress: bool):
        super().__init__()
        self.fn, self.signals, self.with_progress = fn, signals, with_progress
        self.setAutoDelete(True)

    @Slot()
    def run(self) -> None:
        try:
            result = self.fn(self.signals.progress.emit) if self.with_progress else self.fn()
        except BaseException as exc:  # noqa: BLE001 - jeder Fehler geht an den Aufrufer
            self.signals.err.emit(exc)
        else:
            self.signals.ok.emit(result)


def run_async(fn: Callable, on_ok: Callable[[Any], None] | None = None,
              on_err: Callable[[BaseException], None] | None = None, owner: QObject | None = None,
              on_progress: Callable[[Any], None] | None = None) -> None:
    """Führt ``fn`` im Thread-Pool aus. Callbacks laufen im UI-Thread, aber nur solange ``owner`` existiert.
    Mit ``on_progress`` bekommt ``fn`` eine ``progress(value)``-Funktion als Argument."""
    sig = _Signals()
    _alive.add(sig)

    def alive() -> bool:
        return owner is None or shiboken6.isValid(owner)

    def finish(cb, value):
        _alive.discard(sig)
        if cb and alive():
            try:
                cb(value)
            except RuntimeError as exc:  # Widget wurde inzwischen gelöscht
                log.debug("Callback verworfen: %s", exc)
    sig.ok.connect(lambda v: finish(on_ok, v))
    sig.err.connect(lambda e: finish(on_err, e))
    if on_progress:
        sig.progress.connect(lambda v: alive() and on_progress(v))
    _pool.start(_Task(fn, sig, on_progress is not None))


def wait_all(ms: int = 3000) -> None:
    _pool.waitForDone(ms)
