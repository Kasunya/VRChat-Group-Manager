"""Hintergrund-Aufgaben: Netzwerk läuft nie im UI-Thread. Ergebnisse kommen per Signal zurück.

Wichtig für die Stabilität: Pro Aufgabe wird KEIN eigenes QObject angelegt. Alle Ergebnisse laufen über
einen einzigen, dauerhaft lebenden Dispatcher im UI-Thread. Früher konnte Pythons Speicherbereinigung
kurzlebige Signal-Objekte in einem Hintergrund-Thread löschen – das führte zu nativen Abstürzen in Qt6Core.
"""
from __future__ import annotations

import logging
from functools import partial
from typing import Any, Callable

import shiboken6
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot

log = logging.getLogger(__name__)

_pool = QThreadPool()
_pool.setMaxThreadCount(6)


class _Dispatcher(QObject):
    """Lebt im UI-Thread. Aus Worker-Threads gesendete Funktionen werden im UI-Thread ausgeführt."""
    call = Signal(object)

    def __init__(self):
        super().__init__()
        self.call.connect(self._run)

    @Slot(object)
    def _run(self, fn: Callable[[], None]) -> None:
        try:
            fn()
        except RuntimeError as exc:  # Widget wurde inzwischen gelöscht
            log.debug("Callback verworfen: %s", exc)


_dispatcher: _Dispatcher | None = None


def dispatcher() -> _Dispatcher:
    """Muss zuerst im UI-Thread aufgerufen werden (passiert beim ersten ``run_async``)."""
    global _dispatcher
    if _dispatcher is None:
        _dispatcher = _Dispatcher()
    return _dispatcher


def in_ui_thread(fn: Callable[[], None]) -> None:
    """Führt ``fn`` im UI-Thread aus (sicher aus jedem Thread aufrufbar)."""
    dispatcher().call.emit(fn)


class _Task(QRunnable):
    def __init__(self, fn: Callable, done: Callable, fail: Callable, progress: Callable | None):
        super().__init__()
        self.fn, self.done, self.fail, self.progress = fn, done, fail, progress
        self.setAutoDelete(True)

    @Slot()
    def run(self) -> None:
        d = dispatcher()
        try:
            if self.progress is not None:
                result = self.fn(lambda v: d.call.emit(partial(self.progress, v)))
            else:
                result = self.fn()
        except BaseException as exc:  # noqa: BLE001 - jeder Fehler geht an den Aufrufer
            d.call.emit(partial(self.fail, exc))
        else:
            d.call.emit(partial(self.done, result))


def run_async(fn: Callable, on_ok: Callable[[Any], None] | None = None,
              on_err: Callable[[BaseException], None] | None = None, owner: QObject | None = None,
              on_progress: Callable[[Any], None] | None = None) -> None:
    """Führt ``fn`` im Thread-Pool aus. Callbacks laufen im UI-Thread, aber nur solange ``owner`` existiert.
    Mit ``on_progress`` bekommt ``fn`` eine ``progress(value)``-Funktion als Argument."""
    dispatcher()  # sicherstellen, dass der Dispatcher im UI-Thread entsteht

    def alive() -> bool:
        return owner is None or shiboken6.isValid(owner)

    def finish(cb, value):
        if cb and alive():
            cb(value)

    def progress(value):
        if on_progress and alive():
            on_progress(value)
    _pool.start(_Task(fn, partial(finish, on_ok), partial(finish, on_err),
                      progress if on_progress else None))


def wait_all(ms: int = 3000) -> None:
    _pool.waitForDone(ms)
