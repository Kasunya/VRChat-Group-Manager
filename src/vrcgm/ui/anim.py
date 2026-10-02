"""Dezente Animationen (150–250 ms, ease-out). Respektiert die App-Einstellung und die
Windows-Systemeinstellung "Animationen in Windows anzeigen"."""
from __future__ import annotations

import sys

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QVariantAnimation, Qt
from PySide6.QtWidgets import QGraphicsOpacityEffect, QStackedWidget, QWidget

DURATION = 200
EASE = QEasingCurve.OutCubic

_settings = None


def bind_settings(settings) -> None:
    global _settings
    _settings = settings


def system_reduce_motion() -> bool:
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        value = ctypes.c_int(1)
        SPI_GETCLIENTAREAANIMATION = 0x1042
        if ctypes.windll.user32.SystemParametersInfoW(SPI_GETCLIENTAREAANIMATION, 0, ctypes.byref(value), 0):
            return not bool(value.value)
    except Exception:  # noqa: BLE001
        pass
    return False


_REDUCE = None


def enabled() -> bool:
    global _REDUCE
    if _REDUCE is None:
        _REDUCE = system_reduce_motion()
    if _REDUCE:
        return False
    return bool(_settings.get("animations")) if _settings is not None else True


def duration(ms: int = DURATION) -> int:
    return ms if enabled() else 0


def fade_in(widget: QWidget, ms: int = DURATION) -> None:
    if not enabled():
        return
    eff = QGraphicsOpacityEffect(widget)
    eff.setOpacity(0.0)
    widget.setGraphicsEffect(eff)
    a = QPropertyAnimation(eff, b"opacity", widget)
    a.setDuration(ms)
    a.setStartValue(0.0)
    a.setEndValue(1.0)
    a.setEasingCurve(EASE)

    def done():
        try:
            widget.setGraphicsEffect(None)  # Effekt entfernen: verhindert Renderfehler bei Scrollbereichen
        except RuntimeError:
            pass
    a.finished.connect(done)
    a.start(QPropertyAnimation.DeleteWhenStopped)


def variant(start, end, ms: int, on_value, parent=None, on_done=None) -> QVariantAnimation | None:
    if not enabled() or ms <= 0:
        on_value(end)
        if on_done:
            on_done()
        return None
    if isinstance(start, (int, float)) and isinstance(end, (int, float)):
        start, end = float(start), float(end)  # gemischte Typen interpoliert Qt nicht
    a = QVariantAnimation(parent)
    a.setDuration(ms)
    a.setStartValue(start)
    a.setEndValue(end)
    a.setEasingCurve(EASE)
    a.valueChanged.connect(on_value)
    if on_done:
        a.finished.connect(on_done)
    a.start(QVariantAnimation.DeleteWhenStopped)
    return a


class Fader:
    """Wiederverwendbare Übergangsanimation eines Werts (z. B. Hover 0…1).
    Die Animation gehört dem Widget und wird nie automatisch gelöscht – sicher bei schnellem Hin- und Herfahren."""

    def __init__(self, owner, on_value, ms: int = 150, value: float = 0.0):
        self.value = value
        self._on_value = on_value
        self._anim = QVariantAnimation(owner)
        self._anim.setDuration(ms)
        self._anim.setEasingCurve(EASE)
        self._anim.valueChanged.connect(self._set)

    def _set(self, v) -> None:
        self.value = float(v)
        self._on_value(self.value)

    def jump(self, value: float) -> None:
        """Sofort auf einen Wert setzen (ohne Animation)."""
        self._anim.stop()
        self._set(value)

    def to(self, target: float) -> None:
        self._anim.stop()
        if not enabled():
            self._set(target)
            return
        self._anim.setStartValue(self.value)
        self._anim.setEndValue(float(target))
        self._anim.start()


class FadeStack(QStackedWidget):
    """QStackedWidget mit weichem Einblenden beim Seitenwechsel."""

    def setCurrentWidget(self, w: QWidget) -> None:  # noqa: N802 (Qt-API)
        if w is self.currentWidget():
            return
        super().setCurrentWidget(w)
        fade_in(w, 180)

    def setCurrentIndex(self, i: int) -> None:  # noqa: N802
        self.setCurrentWidget(self.widget(i))
