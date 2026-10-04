"""Wiederverwendbare Widgets. Farben kommen ausschließlich aus Theme-Tokens."""
from __future__ import annotations

import json
from typing import Callable, Iterable

from PySide6.QtCore import QEasingCurve, QEvent, QObject, QPoint, QPropertyAnimation, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QFontMetrics, QGuiApplication, QImage, QLinearGradient, QPainter,
                           QPainterPath, QPen, QPixmap)
from PySide6.QtWidgets import (QApplication, QCheckBox, QColorDialog, QDialog, QFrame, QGraphicsOpacityEffect, QGridLayout,
                               QHBoxLayout, QLabel, QLayout, QLayoutItem, QLineEdit, QPlainTextEdit,
                               QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget)

from ..core.actions import API, LOCAL, NA
from ..i18n import tr
from . import anim
from .icons import pixmap
from .images import images
from .theme import theme

GRID = 8


def mix(a: QColor, b: QColor, t: float) -> QColor:
    return QColor(int(a.red() + (b.red() - a.red()) * t), int(a.green() + (b.green() - a.green()) * t),
                  int(a.blue() + (b.blue() - a.blue()) * t), int(a.alpha() + (b.alpha() - a.alpha()) * t))


def contrast(bg: QColor) -> QColor:
    """Lesbare Textfarbe (Schwarz/Weiß) für eine Hintergrundfarbe."""
    lum = 0.299 * bg.red() + 0.587 * bg.green() + 0.114 * bg.blue()
    return QColor(Qt.black) if lum > 160 else QColor(Qt.white)


def label(text: str = "", *, muted=False, h1=False, h2=False, section=False, mono=False, wrap=False,
          selectable=False, error=False) -> QLabel:
    lbl = QLabel(text)
    for prop, on in (("muted", muted), ("h1", h1), ("h2", h2), ("section", section), ("mono", mono),
                     ("error", error)):
        if on:
            lbl.setProperty(prop, True)
    lbl.setWordWrap(wrap)
    if selectable:
        lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return lbl


def hbox(*items, spacing=GRID, margins=(0, 0, 0, 0)) -> QHBoxLayout:
    lay = QHBoxLayout()
    lay.setSpacing(spacing)
    lay.setContentsMargins(*margins)
    for it in items:
        _add(lay, it)
    return lay


def vbox(*items, spacing=GRID, margins=(0, 0, 0, 0)) -> QVBoxLayout:
    lay = QVBoxLayout()
    lay.setSpacing(spacing)
    lay.setContentsMargins(*margins)
    for it in items:
        _add(lay, it)
    return lay


def _add(lay, it):
    if it is None:
        return
    if it == "stretch":
        lay.addStretch(1)
    elif isinstance(it, int):
        lay.addSpacing(it)
    elif isinstance(it, QLayout):
        lay.addLayout(it)
    else:
        lay.addWidget(it)


def clear_layout(lay: QLayout) -> None:
    while lay.count():
        item = lay.takeAt(0)
        w = item.widget()
        if w is not None:
            w.setParent(None)
            w.deleteLater()
        elif item.layout() is not None:
            clear_layout(item.layout())


# ============================================================================ Buttons
class Button(QPushButton):
    """Button mit weichem Hover-Übergang. Varianten: primary, secondary, ghost, danger, warning, subtle-danger."""

    def __init__(self, text: str = "", icon: str = "", variant: str = "secondary", small: bool = False,
                 parent=None, tooltip: str = ""):
        super().__init__(text, parent)
        self.variant, self.icon_name, self.small = variant, icon, small
        self._hover = 0.0
        self._fader = anim.Fader(self, self._set_hover, 150)
        self.setCursor(Qt.PointingHandCursor)
        # Kein automatischer Standard-Button in Dialogen: sonst löst Enter z. B. "Abbrechen" aus
        self.setAutoDefault(False)
        self.setFixedHeight(32 if small else 36)
        if tooltip:
            self.setToolTip(tooltip)
        theme().changed.connect(self.update)

    def _colors(self) -> tuple[QColor, QColor, QColor, QColor | None]:
        t = theme()
        v = self.variant
        if v == "primary":
            base = t.c("accent")
            return base, base.lighter(115), t.c("accent_text"), None
        if v == "danger":
            base = t.c("danger")
            return base, base.lighter(112), contrast(base), None
        if v == "warning":
            base = t.c("warning")
            return base, base.lighter(110), contrast(base), None
        if v == "ghost":
            return QColor(0, 0, 0, 0), t.c("hover"), t.c("text"), None
        if v == "subtle-danger":
            return QColor(0, 0, 0, 0), t.soft("danger", 0.18), t.c("danger"), t.soft("danger", 0.45)
        return t.c("panel_alt"), t.c("hover"), t.c("text"), t.c("border")

    def sizeHint(self) -> QSize:  # noqa: N802
        fm = QFontMetrics(self.font())
        w = fm.horizontalAdvance(self.text()) + (2 * 12 if self.text() else 0)
        if self.icon_name:
            w += 16 + (8 if self.text() else 18)
        return QSize(max(w, 36 if not self.small else 32), 32 if self.small else 36)

    def enterEvent(self, e):  # noqa: N802
        self._animate(1.0)
        super().enterEvent(e)

    def leaveEvent(self, e):  # noqa: N802
        self._animate(0.0)
        super().leaveEvent(e)

    def _animate(self, target: float) -> None:
        self._fader.to(target)

    def _set_hover(self, v) -> None:
        self._hover = float(v)
        self.update()

    def paintEvent(self, _):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        base, hover, fg, border = self._colors()
        bg = mix(base, hover, self._hover)
        if self.isDown():
            bg = bg.darker(108)
        if not self.isEnabled():
            p.setOpacity(0.45)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        rad = max(4, theme().radius - 3)
        p.setPen(QPen(border, 1) if border else Qt.NoPen)
        p.setBrush(bg)
        p.drawRoundedRect(r, rad, rad)
        fm = QFontMetrics(self.font())
        text_w = fm.horizontalAdvance(self.text())
        icon_w = 16 if self.icon_name else 0
        gap = 8 if (icon_w and self.text()) else 0
        x = (self.width() - (icon_w + gap + text_w)) / 2
        if self.icon_name:
            p.drawPixmap(int(x), int((self.height() - 16) / 2), pixmap(self.icon_name, fg.name(), 16))
        p.setPen(fg)
        p.drawText(QRectF(x + icon_w + gap, 0, text_w + 2, self.height()), Qt.AlignVCenter | Qt.AlignLeft,
                   self.text())


class IconButton(Button):
    def __init__(self, icon: str, tooltip: str = "", variant: str = "ghost", parent=None, size: int = 32):
        super().__init__("", icon, variant, small=True, parent=parent, tooltip=tooltip)
        self.setFixedSize(size, size)


def gate(btn: QWidget, check) -> None:
    """Aktion aus-/einschalten. Nicht erlaubte Aktionen bleiben sichtbar, aber ausgegraut mit Begründung."""
    btn.setEnabled(bool(check))
    if not check:
        btn.setToolTip(check.reason)
    btn.setProperty("gate_reason", "" if check else check.reason)


# ============================================================================ Karte
class Card(QFrame):
    """Panel mit abgerundeten Ecken und dezentem Rahmen. ``hoverable`` animiert den Rahmen."""
    clicked = Signal()

    def __init__(self, parent=None, hoverable: bool = False, padding: int = 16, alt: bool = False):
        super().__init__(parent)
        self.hoverable, self.alt = hoverable, alt
        self._hover = 0.0
        self._fader = anim.Fader(self, self._set, 180)
        self.setAttribute(Qt.WA_StyledBackground, False)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(padding, padding, padding, padding)
        self.lay.setSpacing(GRID)
        if hoverable:
            self.setCursor(Qt.PointingHandCursor)
        theme().changed.connect(self.update)

    def enterEvent(self, e):  # noqa: N802
        if self.hoverable:
            self._run(1.0)
        super().enterEvent(e)

    def leaveEvent(self, e):  # noqa: N802
        if self.hoverable:
            self._run(0.0)
        super().leaveEvent(e)

    def _run(self, target):
        self._fader.to(target)

    def _set(self, v):
        self._hover = float(v)
        self.update()

    def mouseReleaseEvent(self, e):  # noqa: N802
        if self.hoverable and e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(e)

    def paintEvent(self, _):  # noqa: N802
        t = theme()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        bg = t.c("panel_alt" if self.alt else "panel")
        if self.hoverable:
            bg = mix(bg, t.c("hover"), self._hover * 0.5)
        border = mix(t.c("border"), t.c("accent"), self._hover) if self.hoverable else t.c("border")
        p.setPen(QPen(border, 1))
        p.setBrush(bg)
        r = t.radius
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), r, r)


class SectionCard(Card):
    """Karte mit Überschrift (Großbuchstaben) und optionaler Kennzeichnung (Badge)."""

    def __init__(self, title: str, kind: str = "", parent=None, alt: bool = False):
        super().__init__(parent, alt=alt)
        self.header = QHBoxLayout()
        self.header.setSpacing(GRID)
        self.title_label = label(title.upper(), section=True)
        self.header.addWidget(self.title_label)
        if kind:
            self.header.addWidget(KindBadge(kind))
        self.header.addStretch(1)
        self.lay.addLayout(self.header)
        self.body = QVBoxLayout()
        self.body.setSpacing(GRID)
        self.lay.addLayout(self.body)


# ============================================================================ Badges
class Chip(QLabel):
    """Kleines abgerundetes Label (Rang, Plattform, Rolle, …)."""

    def __init__(self, text: str, token: str = "text_muted", filled: bool = False, parent=None, color: str = ""):
        super().__init__(text, parent)
        self.token, self.filled, self.color = token, filled, color
        self.setContentsMargins(8, 2, 8, 2)
        self.setAlignment(Qt.AlignCenter)
        self.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        theme().changed.connect(self._style)
        self._style()

    def _style(self):
        t = theme()
        col = QColor(self.color) if self.color else t.c(self.token)
        bg = QColor(col)
        bg.setAlphaF(0.16 if not self.filled else 1.0)
        fg = col if not self.filled else t.c("accent_text")
        self.setStyleSheet(f"QLabel {{ color: {fg.name()}; background: rgba({bg.red()},{bg.green()},{bg.blue()},"
                           f"{bg.alphaF():.2f}); border: 1px solid rgba({col.red()},{col.green()},{col.blue()},0.45);"
                           f" border-radius: 9px; font-size: {max(10, t.font_size - 2)}px; font-weight: 600; }}")


KIND_STYLE = {API: ("info", "kind.api"), LOCAL: ("success", "kind.local"), NA: ("warning", "kind.na")}


def kind_label(kind: str) -> str:
    """Anzeigename einer Kennzeichnung (intern bleibt die Kennung unverändert gespeichert)."""
    style = KIND_STYLE.get(kind)
    return tr(style[1]) if style else kind


class KindBadge(Chip):
    """Sichtbare Kennzeichnung: VRCHAT API / LOCAL / NICHT VERFÜGBAR."""

    def __init__(self, kind: str, suffix: str = "", parent=None):
        token = KIND_STYLE.get(kind, ("text_muted", ""))[0]
        super().__init__(kind_label(kind) + (f" · {suffix}" if suffix else ""), token, parent=parent)
        self.setToolTip({API: tr("kind.api.tip"), LOCAL: tr("kind.local.tip"), NA: tr("kind.na.tip")}.get(kind, ""))


# ============================================================================ Bilder
def rounded_pixmap(img: QImage, w: int, h: int, radius: float, circle: bool = False, dpr: float = 1.0) -> QPixmap:
    W, H = int(w * dpr), int(h * dpr)
    src = QPixmap.fromImage(img).scaled(W, H, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
    out = QPixmap(W, H)
    out.fill(Qt.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    path = QPainterPath()
    if circle:
        path.addEllipse(QRectF(0, 0, W, H))
    else:
        path.addRoundedRect(QRectF(0, 0, W, H), radius * dpr, radius * dpr)
    p.setClipPath(path)
    p.drawPixmap(int((W - src.width()) / 2), int((H - src.height()) / 2), src)
    p.end()
    out.setDevicePixelRatio(dpr)
    return out


class ImageView(QWidget):
    """Bild (rund oder abgerundet) mit Platzhalter und Einblenden beim Laden."""

    def __init__(self, w: int, h: int | None = None, circle: bool = True, radius: int | None = None,
                 placeholder: str = "", ring: int = 0, parent=None, expand: bool = False):
        super().__init__(parent)
        self.w, self.h = w, h or w
        self.circle, self.ring = circle, ring
        self.radius = radius
        self.placeholder = placeholder
        self.url = ""
        self.expand = expand
        self._img: QImage | None = None
        self._pm: QPixmap | None = None
        self._opacity = 1.0
        if expand:  # Breite folgt dem Layout (z. B. Banner)
            self.setFixedHeight(self.h)
            self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            self.setMinimumWidth(40)
        else:
            self.setFixedSize(self.w, self.h)
        images().loaded.connect(self._loaded)
        theme().changed.connect(self.update)

    def resizeEvent(self, e):  # noqa: N802
        super().resizeEvent(e)
        if self.expand:
            self.w = self.width()
            if self._img is not None:
                self._set_image(self._img, animate=False)

    def set_placeholder(self, text: str) -> None:
        self.placeholder = text
        self.update()

    def set_url(self, url: str) -> None:
        if url == self.url and self._pm is not None:
            return
        self.url = url or ""
        self._pm = None
        self._img = None
        img = images().get(self.url) if self.url else None
        if img is not None:
            self._set_image(img, animate=False)
        self.update()

    def _loaded(self, url: str, img: QImage) -> None:
        if url == self.url and self._pm is None:
            self._set_image(img, animate=True)

    def _set_image(self, img: QImage, animate: bool) -> None:
        self._img = img
        inner = self.ring
        rad = self.radius if self.radius is not None else theme().radius
        self._pm = rounded_pixmap(img, self.w - 2 * inner, self.h - 2 * inner, rad, self.circle,
                                  self.devicePixelRatioF())
        if animate:
            anim.variant(0.0, 1.0, 220, self._set_opacity, self)
        self.update()

    def _set_opacity(self, v):
        self._opacity = float(v)
        self.update()

    def paintEvent(self, _):  # noqa: N802
        t = theme()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rad = self.radius if self.radius is not None else t.radius
        rect = QRectF(0, 0, self.w, self.h)
        if self.ring:
            p.setPen(Qt.NoPen)
            p.setBrush(t.c("panel"))
            p.drawEllipse(rect) if self.circle else p.drawRoundedRect(rect, rad, rad)
        inner = rect.adjusted(self.ring, self.ring, -self.ring, -self.ring)
        if self._pm is None or self._opacity < 1:
            p.setPen(Qt.NoPen)
            p.setBrush(t.c("hover"))
            p.drawEllipse(inner) if self.circle else p.drawRoundedRect(inner, rad, rad)
            if self.placeholder:
                p.setPen(t.c("text_muted"))
                f = p.font()
                f.setPixelSize(max(9, int(min(self.w, self.h) * 0.4)))
                f.setBold(True)
                p.setFont(f)
                p.drawText(inner, Qt.AlignCenter, self.placeholder[:1].upper())
        if self._pm is not None:
            p.setOpacity(self._opacity)
            p.drawPixmap(int(inner.x()), int(inner.y()), self._pm)


# ============================================================================ Skeleton
class Skeleton(QWidget):
    """Platzhalter-Balken mit Schimmer-Effekt statt "Lade …"-Text."""

    def __init__(self, lines: int = 3, line_height: int = 14, avatar: bool = False, parent=None, rows: int = 1):
        super().__init__(parent)
        self.lines, self.line_height, self.avatar, self.rows = lines, line_height, avatar, rows
        self._phase = 0.0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self.setMinimumHeight(self.rows * (self.lines * (line_height + 10) + 16))
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def showEvent(self, e):  # noqa: N802
        if anim.enabled():
            self._timer.start(33)
        super().showEvent(e)

    def hideEvent(self, e):  # noqa: N802
        self._timer.stop()
        super().hideEvent(e)

    def _tick(self):
        self._phase = (self._phase + 0.025) % 1.6
        self.update()

    def paintEvent(self, _):  # noqa: N802
        t = theme()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        base, shine = t.c("panel_alt"), t.c("hover")
        y = 8
        for _ in range(self.rows):
            x = 0
            if self.avatar:
                p.setPen(Qt.NoPen)
                p.setBrush(base)
                p.drawEllipse(QRectF(0, y, 36, 36))
                x = 48
            for i in range(self.lines):
                w = (self.width() - x) * (0.9 if i == 0 else 0.6 if i == self.lines - 1 else 0.8)
                r = QRectF(x, y + i * (self.line_height + 10), w, self.line_height)
                g =QLinearGradient(r.left() - 200 + self._phase * (self.width() + 200), 0,
                                    r.left() + self._phase * (self.width() + 200), 0)
                g.setColorAt(0, base)
                g.setColorAt(0.5, shine)
                g.setColorAt(1, base)
                p.setPen(Qt.NoPen)
                p.setBrush(g)
                p.drawRoundedRect(r, 6, 6)
            y += self.lines * (self.line_height + 10) + 16


# ============================================================================ Toasts
class Toast(QFrame):
    def __init__(self, host: QWidget, text: str, kind: str):
        super().__init__(host)
        self.kind = kind
        token, ico = {"success": ("success", "circle-check"), "error": ("danger", "circle-x"),
                      "warning": ("warning", "triangle-alert")}.get(kind, ("info", "info"))
        self.token = token
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 10, 10, 10)
        lay.setSpacing(10)
        icon_lbl = QLabel()
        icon_lbl.setPixmap(pixmap(ico, theme().hex(token), 18))
        lay.addWidget(icon_lbl, 0, Qt.AlignTop)
        msg = QLabel(text)
        msg.setWordWrap(True)
        msg.setMaximumWidth(340)
        msg.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(msg, 1)
        close = IconButton("x", tr("common.close"), size=24)
        close.clicked.connect(self.dismiss)
        lay.addWidget(close, 0, Qt.AlignTop)
        self.setFixedWidth(400)
        self.adjustSize()
        self.effect = QGraphicsOpacityEffect(self)
        self.effect.setOpacity(1.0)
        self.setGraphicsEffect(self.effect)
        self._closing = False
        QTimer.singleShot(6000 if kind == "error" else 3500, self.dismiss)

    def paintEvent(self, _):  # noqa: N802
        t = theme()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(t.c("border"), 1))
        p.setBrush(t.c("panel_alt"))
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.drawRoundedRect(r, t.radius, t.radius)
        p.setPen(Qt.NoPen)
        p.setBrush(t.c(self.token))
        p.drawRoundedRect(QRectF(0, 8, 3, self.height() - 16), 1.5, 1.5)

    def dismiss(self):
        if self._closing:
            return
        self._closing = True
        host = self.parent()

        def gone():
            self.hide()
            self.deleteLater()
            if hasattr(host, "_toast_host"):
                QTimer.singleShot(0, host._toast_host.relayout)
        anim.variant(1.0, 0.0, 180, lambda v: self.effect.setOpacity(float(v)), self, gone)


class ToastHost:
    """Toast-Benachrichtigungen unten rechts im Hauptfenster (statt Messageboxen)."""

    def __init__(self, window: QWidget):
        self.window = window
        window._toast_host = self
        self.toasts: list[Toast] = []

    def show(self, text: str, kind: str = "info") -> None:
        t = Toast(self.window, text, kind)
        self.toasts.append(t)
        t.show()
        t.raise_()
        self.relayout(new=t)

    def relayout(self, new: Toast | None = None) -> None:
        self.toasts = [t for t in self.toasts if not t._closing]
        y = self.window.height() - 16
        for t in reversed(self.toasts):
            t.adjustSize()
            y -= t.height()
            target = QPoint(self.window.width() - t.width() - 16, y)
            if t is new and anim.enabled():
                start = QPoint(target.x() + 24, target.y())
                t.move(start)
                a = QPropertyAnimation(t, b"pos", t)
                a.setDuration(220)
                a.setStartValue(start)
                a.setEndValue(target)
                a.setEasingCurve(QEasingCurve.OutCubic)
                a.start(QPropertyAnimation.DeleteWhenStopped)
            else:
                t.move(target)
            y -= 8


# ============================================================================ Sonstiges
class SearchField(QLineEdit):
    def __init__(self, placeholder: str = "", parent=None):
        super().__init__(parent)
        self.setPlaceholderText(placeholder or tr("common.search"))
        self.setClearButtonEnabled(True)
        self.addAction(self._icon(), QLineEdit.LeadingPosition)
        theme().changed.connect(self._refresh_icon)
        self.setMinimumWidth(220)

    def _icon(self):
        from .icons import icon
        return icon("search", theme().hex("text_muted"), 16)

    def _refresh_icon(self):
        for a in self.actions():
            a.setIcon(self._icon())


class EmptyState(QWidget):
    def __init__(self, icon_name: str, title: str, text: str = "", parent=None):
        super().__init__(parent)
        lay = vbox(spacing=GRID, margins=(16, 32, 16, 32))
        self.setLayout(lay)
        self.icon = QLabel()
        self.icon.setAlignment(Qt.AlignCenter)
        self.icon_name = icon_name
        self.title = label(title, h2=True)
        self.title.setAlignment(Qt.AlignCenter)
        self.text = label(text, muted=True, wrap=True)
        self.text.setAlignment(Qt.AlignCenter)
        lay.addStretch(1)
        for w in (self.icon, self.title, self.text):
            lay.addWidget(w)
        lay.addStretch(1)
        theme().changed.connect(self._refresh)
        self._refresh()

    def set_text(self, title: str, text: str = "") -> None:
        self.title.setText(title)
        self.text.setText(text)

    def _refresh(self):
        self.icon.setPixmap(pixmap(self.icon_name, theme().hex("text_muted"), 40, 1.5))


class KVGrid(QWidget):
    """Schlüssel/Wert-Zeilen (links gedämpft, rechts Wert)."""

    def __init__(self, rows: Iterable[tuple[str, str]] = (), parent=None):
        super().__init__(parent)
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(16)
        self.grid.setVerticalSpacing(6)
        self.grid.setColumnStretch(1, 1)
        self.set_rows(rows)

    def set_rows(self, rows: Iterable[tuple[str, str]]) -> None:
        clear_layout(self.grid)
        for i, (k, v) in enumerate(rows):
            kl = label(k, muted=True)
            vl = label(str(v), selectable=True, wrap=True)
            vl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.grid.addWidget(kl, i, 0, Qt.AlignTop)
            self.grid.addWidget(vl, i, 1)


class FlowLayout(QLayout):
    """Zeilenumbrechendes Layout für Chips/Badges."""

    def __init__(self, parent=None, spacing: int = 6):
        super().__init__(parent)
        self._items: list[QLayoutItem] = []
        self._sp = spacing
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):  # noqa: N802
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, i):  # noqa: N802
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):  # noqa: N802
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def expandingDirections(self):  # noqa: N802
        return Qt.Orientation(0)

    def hasHeightForWidth(self):  # noqa: N802
        return True

    def heightForWidth(self, w):  # noqa: N802
        return self._do(QRect(0, 0, w, 0), True)

    def setGeometry(self, rect):  # noqa: N802
        super().setGeometry(rect)
        self._do(rect, False)

    def sizeHint(self):  # noqa: N802
        return self.minimumSize()

    def minimumSize(self):  # noqa: N802
        s = QSize()
        for it in self._items:
            s = s.expandedTo(it.minimumSize())
        return s

    def _do(self, rect, test):
        x, y, line_h = rect.x(), rect.y(), 0
        for it in self._items:
            sz = it.sizeHint()
            nx = x + sz.width() + self._sp
            if nx - self._sp > rect.right() and line_h > 0:
                x, y = rect.x(), y + line_h + self._sp
                nx = x + sz.width() + self._sp
                line_h = 0
            if not test:
                it.setGeometry(QRect(QPoint(x, y), sz))
            x, line_h = nx, max(line_h, sz.height())
        return y + line_h - rect.y()


class ColorButton(QPushButton):
    """Farbwähler-Button (zeigt die aktuelle Farbe)."""
    color_changed = Signal(str)

    def __init__(self, color: str, title: str = "", parent=None):
        super().__init__(parent)
        self.color, self.title = color, title
        self.setFixedSize(56, 28)
        self.setCursor(Qt.PointingHandCursor)
        self.clicked.connect(self._pick)

    def set_color(self, c: str):
        self.color = c
        self.update()

    def _pick(self):
        c = QColorDialog.getColor(QColor(self.color), self.window(), self.title)
        if c.isValid():
            self.set_color(c.name())
            self.color_changed.emit(c.name())

    def paintEvent(self, _):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(theme().c("border"), 1))
        p.setBrush(QColor(self.color))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 6, 6)


class Segmented(QWidget):
    """Umschalter (z. B. Info / Gruppen / JSON) mit gleitender Markierung."""
    changed = Signal(int)

    def __init__(self, items: list[str], parent=None):
        super().__init__(parent)
        self.items = items
        self.index = 0
        self._widths: list[int] = []
        self.setFixedHeight(36)
        self.setCursor(Qt.PointingHandCursor)
        self._measure()
        # Position der Markierung (immer float, wiederverwendbare Animation)
        self._pos = anim.Fader(self, lambda _v: self.update(), 200, value=self._seg_x(0))
        theme().changed.connect(self._relayout)

    def _measure(self) -> None:
        fm = QFontMetrics(self.font())  # tatsächliche Schrift (nach Stylesheet/Theme)
        self._widths = [fm.horizontalAdvance(t) + 32 for t in self.items]
        self.setFixedWidth(sum(self._widths) + 8)

    def _relayout(self) -> None:
        self._measure()
        self._pos.jump(self._seg_x(self.index))  # ohne Animation an die richtige Stelle

    def changeEvent(self, e):  # noqa: N802
        if hasattr(self, "_pos") and e.type() in (e.Type.FontChange, e.Type.StyleChange):
            self._relayout()
        super().changeEvent(e)

    def _seg_x(self, i: int) -> float:
        return 4.0 + float(sum(self._widths[:i]))

    def set_index(self, i: int, emit: bool = True) -> None:
        if i == self.index:
            return
        self.index = i
        self._pos.to(self._seg_x(i))
        if emit:
            self.changed.emit(i)
        self.update()

    def mousePressEvent(self, e):  # noqa: N802
        x = e.position().x()
        for i in range(len(self.items)):
            if self._seg_x(i) <= x < self._seg_x(i + 1):
                self.set_index(i)
                break

    def paintEvent(self, _):  # noqa: N802
        t = theme()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(t.c("border"), 1))
        p.setBrush(t.c("panel"))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), t.radius, t.radius)
        x = self._pos.value
        p.setPen(Qt.NoPen)
        p.setBrush(t.c("accent"))
        p.drawRoundedRect(QRectF(x, 4, self._widths[self.index], self.height() - 8), t.radius - 3, t.radius - 3)
        for i, text in enumerate(self.items):
            p.setPen(t.c("accent_text") if i == self.index else t.c("text_muted"))
            p.drawText(QRectF(self._seg_x(i), 0, self._widths[i], self.height()), Qt.AlignCenter, text)


def scroll_wrap(widget: QWidget) -> QScrollArea:
    sa = QScrollArea()
    sa.setWidgetResizable(True)
    sa.setFrameShape(QFrame.NoFrame)
    sa.setWidget(widget)
    sa.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    return sa


def copy_text(text: str) -> None:
    QGuiApplication.clipboard().setText(text)


# ============================================================================ Eingebettete Dialoge
_OPEN: list["_Backdrop"] = []  # offene eingebettete Dialoge, oberster zuletzt


class _ModalGuard(QObject):
    """Hält Tastatur und Fokus im obersten eingebetteten Dialog (die abgedunkelte Fläche fängt die Maus ab)."""
    KEYS = (QEvent.KeyPress, QEvent.KeyRelease, QEvent.ShortcutOverride)

    def eventFilter(self, obj, e):  # noqa: N802
        if not _OPEN or not isinstance(obj, QWidget) or e.type() not in (*self.KEYS, QEvent.FocusIn):
            return False
        top = _OPEN[-1]
        try:
            if obj.window() is not top.host or top.isAncestorOf(obj):
                return False
        except RuntimeError:
            return False
        if e.type() == QEvent.FocusIn:
            QTimer.singleShot(0, top.focus_dialog)
            return False
        top.focus_dialog()
        return True


_guard: _ModalGuard | None = None


class _Backdrop(QWidget):
    """Abgedunkelte Fläche über dem Hauptfenster, auf der ein Dialog liegt – kein eigenes Fenster.
    ``side``: als Seitenleiste rechts (volle Höhe) statt mittig."""

    def __init__(self, host: QWidget, dialog: QDialog, side: bool):
        super().__init__(host)
        self.host, self.dialog, self.side = host, dialog, side
        self._t = 0.0
        self._fader = anim.Fader(self, self._set, 180)
        dialog.setParent(self, Qt.Widget)
        dialog.setProperty("embedded", True)
        host.installEventFilter(self)
        dialog.installEventFilter(self)
        self.setGeometry(host.rect())
        self.hide()

    def _set(self, v: float) -> None:
        self._t = v
        self.place()
        self.update()

    def place(self) -> None:
        d, W, H = self.dialog, self.width(), self.height()
        if self.side:
            w = min(max(d.minimumWidth(), 560), W - 80)
            d.setGeometry(W - w + int((1 - self._t) * 48), 0, w, H)
            return
        w = min(max(d.minimumWidth(), d.sizeHint().width()), W - 48)
        lay = d.layout()
        h = lay.totalHeightForWidth(w) if lay is not None and lay.hasHeightForWidth() else d.sizeHint().height()
        h = min(max(h, d.minimumSizeHint().height()), H - 48)
        d.setGeometry((W - w) // 2, (H - h) // 2 + int((1 - self._t) * 12), w, h)

    def focus_dialog(self) -> None:
        try:
            fw = self.dialog.focusWidget()
            if fw is None or not fw.isVisible():
                fw = next((w for w in self.dialog.findChildren(QWidget) if w.isVisible() and w.isEnabled()
                           and w.focusPolicy() & Qt.TabFocus), self.dialog)
            fw.setFocus(Qt.OtherFocusReason)
        except RuntimeError:
            pass

    def eventFilter(self, obj, e):  # noqa: N802
        if obj is self.host and e.type() == QEvent.Resize:
            self.setGeometry(self.host.rect())
            self.place()
        elif obj is self.dialog:
            if e.type() == QEvent.ShowToParent:
                self._open()
            elif e.type() == QEvent.HideToParent:
                self._close()
        return False

    def _open(self) -> None:
        global _guard
        if _guard is None:
            _guard = _ModalGuard()
            QApplication.instance().installEventFilter(_guard)
        if self in _OPEN:
            _OPEN.remove(self)
        _OPEN.append(self)
        self.setGeometry(self.host.rect())
        self.show()
        self.raise_()
        host = getattr(self.host, "_toast_host", None)
        for t in getattr(host, "toasts", []):  # Toasts bleiben sichtbar
            t.raise_()
        self._fader.jump(0.0)
        self._fader.to(1.0)
        anim.fade_in(self.dialog, 180)
        QTimer.singleShot(0, self.focus_dialog)

    def _close(self) -> None:
        if self in _OPEN:
            _OPEN.remove(self)
        self.hide()
        if _OPEN:
            QTimer.singleShot(0, _OPEN[-1].focus_dialog)
        QTimer.singleShot(0, self._dispose)

    def _dispose(self) -> None:
        """Dialog wieder freigeben (gehört danach Python) und die Fläche löschen."""
        try:
            if self.dialog.isVisible():
                return
            self.host.removeEventFilter(self)
            self.dialog.removeEventFilter(self)
            self.dialog.setParent(None)
            self.deleteLater()
        except RuntimeError:
            pass

    def paintEvent(self, _):  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(0, 0, 0, int((150 if theme().is_dark() else 90) * self._t)))

    def mousePressEvent(self, e):  # noqa: N802
        if self.side and not self.dialog.geometry().contains(e.position().toPoint()):
            self.dialog.reject()  # Klick neben die Seitenleiste schließt sie
        e.accept()


def embed(dialog: QDialog, parent: QWidget | None, side: bool = False) -> None:
    """Dialog ins Hauptfenster einbetten statt als eigenes Fenster zu öffnen (ohne Elternfenster: normales Fenster)."""
    host = parent.window() if parent is not None else None
    if host is not None and host.isVisible():  # unsichtbares Fenster: sonst bliebe der Dialog unsichtbar
        _Backdrop(host, dialog, side)


def paint_embedded(dialog: QDialog, side: bool = False) -> None:
    t = theme()
    p = QPainter(dialog)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(t.c("border"), 1))
    p.setBrush(t.c("bg"))
    rect = QRectF(dialog.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
    if side:
        p.drawRect(rect.adjusted(0, -1, 1, 1))
    else:
        r = t.radius + 4
        p.drawRoundedRect(rect, r, r)


# ============================================================================ Dialoge
class Dialog(QDialog):
    """Basisdialog im App-Stil – liegt eingebettet im Hauptfenster."""

    def __init__(self, parent: QWidget | None, title: str, width: int = 460):
        super().__init__(parent)
        embed(self, parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(width)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self.root = vbox(spacing=12, margins=(24, 20, 24, 20))
        self.setLayout(self.root)
        self.title = label(title, h2=True)
        self.root.addWidget(self.title)
        self.body = vbox(spacing=GRID)
        self.root.addLayout(self.body)
        self.buttons = hbox()
        self.buttons.addStretch(1)
        self.root.addSpacing(4)
        self.root.addLayout(self.buttons)

    def paintEvent(self, e):  # noqa: N802
        if self.isWindow():
            super().paintEvent(e)
        else:
            paint_embedded(self)

    def add_button(self, text: str, variant: str = "secondary", role: str = "reject", icon: str = "") -> Button:
        b = Button(text, icon, variant)
        b.clicked.connect(self.accept if role == "accept" else self.reject)
        self.buttons.addWidget(b)
        return b


def confirm(parent: QWidget, title: str, text: str, ok_text: str = "", danger: bool = True,
            kind: str = "") -> bool:
    d = Dialog(parent, title)
    if kind:
        d.body.addWidget(KindBadge(kind), 0, Qt.AlignLeft)
    d.body.addWidget(label(text, wrap=True))
    d.add_button(tr("common.cancel"))
    ok = d.add_button(ok_text or tr("common.confirm"), "danger" if danger else "primary", "accept")
    ok.setDefault(True)
    return d.exec() == QDialog.Accepted


def ask_text(parent: QWidget, title: str, text: str, placeholder: str = "", required: bool = False,
             multiline: bool = True, initial: str = "", ok_text: str = "", kind: str = "") -> str | None:
    d = Dialog(parent, title)
    if kind:
        d.body.addWidget(KindBadge(kind), 0, Qt.AlignLeft)
    if text:
        d.body.addWidget(label(text, wrap=True, muted=True))
    edit: QLineEdit | QPlainTextEdit
    if multiline:
        edit = QPlainTextEdit()
        edit.setPlaceholderText(placeholder)
        edit.setPlainText(initial)
        edit.setFixedHeight(110)
    else:
        edit = QLineEdit(initial)
        edit.setPlaceholderText(placeholder)
    d.body.addWidget(edit)
    d.add_button(tr("common.cancel"))
    ok = d.add_button(ok_text or tr("common.ok"), "primary", "accept")
    get = (lambda: edit.toPlainText()) if multiline else (lambda: edit.text())
    if required:
        ok.setEnabled(bool(get().strip()))
        (edit.textChanged).connect(lambda *_: ok.setEnabled(bool(get().strip())))
    edit.setFocus()
    if d.exec() != QDialog.Accepted:
        return None
    return get().strip()


class ErrorDialog(Dialog):
    """Fehlerdialog mit "Details kopieren" (ohne sensible Daten)."""

    def __init__(self, parent, message: str, details: str):
        super().__init__(parent, tr("error.title"), 560)
        from ..logsetup import redact
        self.details = redact(details)
        self.body.addWidget(label(message, wrap=True))
        box = QPlainTextEdit(self.details)
        box.setReadOnly(True)
        box.setFixedHeight(200)
        box.setProperty("mono", True)
        self.body.addWidget(box)
        copy = Button(tr("error.copy"), "copy")
        copy.clicked.connect(lambda: (copy_text(self.details), copy.setText(tr("common.copied"))))
        self.buttons.insertWidget(0, copy)
        self.add_button(tr("common.close"), "primary", "accept")


def checkbox(text: str, checked: bool = False) -> QCheckBox:
    cb = QCheckBox(text)
    cb.setChecked(checked)
    return cb


def json_pretty(data) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False, default=str)


def call_later(ms: int, fn: Callable) -> None:
    QTimer.singleShot(ms, fn)


