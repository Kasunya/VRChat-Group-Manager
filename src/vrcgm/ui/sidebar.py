"""Einklappbare Seitenleiste (wie VRCX) mit gleitendem Aktiv-Indikator."""
from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QPainter, QPen
from PySide6.QtWidgets import QAbstractButton, QFrame, QVBoxLayout, QWidget

from ..i18n import tr
from . import anim
from .icons import pixmap
from .theme import theme
from .widgets import ImageView, hbox, label, mix

EXPANDED, COLLAPSED = 232, 64


class NavButton(QAbstractButton):
    def __init__(self, key: str, text: str, icon: str, parent=None):
        super().__init__(parent)
        self.key, self.text_, self.icon_name = key, text, icon
        self.active = False
        self.collapsed = False
        self._hover = 0.0
        self._anim = None
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(40)
        self.setToolTip(text)

    def sizeHint(self):  # noqa: N802
        return QSize(EXPANDED - 16, 40)

    def enterEvent(self, e):  # noqa: N802
        self._run(1.0)
        super().enterEvent(e)

    def leaveEvent(self, e):  # noqa: N802
        self._run(0.0)
        super().leaveEvent(e)

    def _run(self, target):
        if self._anim:
            self._anim.stop()
        self._anim = anim.variant(self._hover, target, 150, self._set, self)

    def _set(self, v):
        self._hover = float(v)
        self.update()

    def paintEvent(self, _):  # noqa: N802
        t = theme()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        bg = mix(t.c("sidebar"), t.c("hover"), max(self._hover, 0.85 if self.active else 0.0))
        p.setPen(Qt.NoPen)
        p.setBrush(bg)
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0, 2, 0, -2), t.radius - 2, t.radius - 2)
        color = t.hex("accent") if self.active else t.hex("text") if self._hover > 0.5 else t.hex("text_muted")
        p.drawPixmap(14, 11, pixmap(self.icon_name, color, 18))
        if not self.collapsed:
            p.setPen(t.c("text") if self.active or self._hover > 0.5 else t.c("text_muted"))
            f = p.font()
            f.setWeight(f.Weight.DemiBold if self.active else f.Weight.Normal)
            p.setFont(f)
            p.drawText(QRectF(44, 0, self.width() - 48, self.height()), Qt.AlignVCenter | Qt.AlignLeft, self.text_)


class _Indicator(QWidget):
    def paintEvent(self, _):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(theme().c("accent"))
        p.drawRoundedRect(QRectF(self.rect()), 2, 2)


class Sidebar(QFrame):
    selected = Signal(str)
    collapsed_changed = Signal(bool)

    def __init__(self, items: list[tuple[str, str, str]], bottom: list[tuple[str, str, str]], collapsed=False):
        super().__init__()
        self.setObjectName("Sidebar")
        self.buttons: dict[str, NavButton] = {}
        self.collapsed = collapsed
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 12, 8, 12)
        lay.setSpacing(2)

        self.group_icon = ImageView(32, circle=False, radius=8, placeholder="G")
        self.group_name = label("", h2=False)
        self.group_name.setStyleSheet("font-weight: 600;")
        self.group_sub = label(tr("app.name"), muted=True)
        names = QVBoxLayout()
        names.setSpacing(0)
        names.addWidget(self.group_name)
        names.addWidget(self.group_sub)
        self.head = QWidget()
        self.head.setLayout(hbox(self.group_icon, names, "stretch", spacing=10, margins=(8, 0, 0, 12)))
        self._names = (self.group_name, self.group_sub)
        lay.addWidget(self.head)

        for key, text, icon in items:
            b = NavButton(key, text, icon)
            b.clicked.connect(lambda _=False, k=key: self.selected.emit(k))
            self.buttons[key] = b
            lay.addWidget(b)
        lay.addStretch(1)
        for key, text, icon in bottom:
            b = NavButton(key, text, icon)
            b.clicked.connect(lambda _=False, k=key: self.selected.emit(k))
            self.buttons[key] = b
            lay.addWidget(b)
        self.toggle = NavButton("_toggle", tr("nav.collapse"), "panel-left")
        self.toggle.clicked.connect(lambda: self.set_collapsed(not self.collapsed, animate=True))
        lay.addWidget(self.toggle)

        self.indicator = _Indicator(self)
        self.indicator.resize(3, 22)
        self.indicator.hide()
        self.active = ""
        self._ind_anim: QPropertyAnimation | None = None
        self.set_collapsed(collapsed, animate=False)
        theme().changed.connect(self.update)

    def paintEvent(self, _):  # noqa: N802
        t = theme()
        p = QPainter(self)
        p.fillRect(self.rect(), t.c("sidebar"))
        p.setPen(QPen(t.c("border"), 1))
        p.drawLine(self.width() - 1, 0, self.width() - 1, self.height())

    def set_group(self, name: str, icon_url: str) -> None:
        self.group_name.setText(name)
        self.group_icon.set_placeholder(name[:1] or "G")
        self.group_icon.set_url(icon_url)

    def set_collapsed(self, collapsed: bool, animate: bool = True) -> None:
        self.collapsed = collapsed
        for b in list(self.buttons.values()) + [self.toggle]:
            b.collapsed = collapsed
            b.update()
        for w in self._names:
            w.setVisible(not collapsed)
        self.toggle.text_ = tr("nav.expand") if collapsed else tr("nav.collapse")
        target = COLLAPSED if collapsed else EXPANDED
        if animate and anim.enabled():
            a = QPropertyAnimation(self, b"minimumWidth", self)
            a.setDuration(200)
            a.setStartValue(self.width())
            a.setEndValue(target)
            a.setEasingCurve(QEasingCurve.OutCubic)
            a.valueChanged.connect(lambda v: (self.setMaximumWidth(int(v)), self._place_indicator(False)))
            a.start(QPropertyAnimation.DeleteWhenStopped)
        else:
            self.setMinimumWidth(target)
            self.setMaximumWidth(target)
        self.collapsed_changed.emit(collapsed)

    def set_active(self, key: str) -> None:
        self.active = key
        for k, b in self.buttons.items():
            b.active = k == key
            b.update()
        self._place_indicator(True)

    def _place_indicator(self, animate: bool) -> None:
        b = self.buttons.get(self.active)
        if not b or not b.isVisible():
            self.indicator.hide()
            return
        target = b.mapTo(self, b.rect().topLeft())
        target.setX(2)
        target.setY(target.y() + (b.height() - self.indicator.height()) // 2)
        was_hidden = self.indicator.isHidden()
        self.indicator.show()
        self.indicator.raise_()
        if animate and not was_hidden and anim.enabled():
            if self._ind_anim:
                self._ind_anim.stop()
            self._ind_anim = QPropertyAnimation(self.indicator, b"pos", self)
            self._ind_anim.setDuration(220)
            self._ind_anim.setStartValue(self.indicator.pos())
            self._ind_anim.setEndValue(target)
            self._ind_anim.setEasingCurve(QEasingCurve.OutCubic)
            self._ind_anim.start()
        else:
            self.indicator.move(target)

    def resizeEvent(self, e):  # noqa: N802
        super().resizeEvent(e)
        self._place_indicator(False)

    def showEvent(self, e):  # noqa: N802
        super().showEvent(e)
        self._place_indicator(False)
