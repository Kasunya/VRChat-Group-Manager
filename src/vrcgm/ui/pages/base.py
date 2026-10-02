"""Basisklasse für Seiten: Kopfzeile, Lade-/Leer-/Fehlerzustände, automatische Aktualisierung."""
from __future__ import annotations

import time

from PySide6.QtWidgets import QStackedWidget, QWidget

from ...i18n import tr
from .. import anim
from ..widgets import Button, EmptyState, Skeleton, hbox, label, vbox


class StateView(QStackedWidget):
    """Zeigt Skeleton (laden), Inhalt, Leer- oder Fehlerzustand."""

    def __init__(self, content: QWidget, skeleton: QWidget | None = None, empty_icon: str = "inbox"):
        super().__init__()
        self.content = content
        self.skeleton = skeleton or Skeleton(lines=2, avatar=True, rows=6)
        holder = QWidget()
        holder.setLayout(vbox(self.skeleton, "stretch"))
        self.empty = EmptyState(empty_icon, "")
        err = QWidget()
        self.err_state = EmptyState("triangle-alert", tr("state.error"))
        self.retry = Button(tr("common.retry"), "refresh-cw")
        err.setLayout(vbox(self.err_state, hbox("stretch", self.retry, "stretch"), "stretch"))
        for w in (holder, content, self.empty, err):
            self.addWidget(w)
        self._holder, self._err = holder, err
        self.setCurrentWidget(holder)

    def loading(self):
        self.setCurrentWidget(self._holder)

    def show_content(self):
        if self.currentWidget() is not self.content:
            self.setCurrentWidget(self.content)
            anim.fade_in(self.content, 180)

    def show_empty(self, title: str, text: str = ""):
        self.empty.set_text(title, text)
        self.setCurrentWidget(self.empty)

    def show_error(self, text: str):
        self.err_state.set_text(tr("state.error"), text)
        self.setCurrentWidget(self._err)


class Page(QWidget):
    key = ""
    interval_setting: str | None = None
    needs_group = True

    def __init__(self, ctx, title: str = "", subtitle: str = ""):
        super().__init__()
        self.ctx = ctx
        self.setObjectName("Page")
        self.loaded_at = 0.0
        self.loading = False
        self.root = vbox(spacing=16, margins=(24, 20, 24, 20))
        self.setLayout(self.root)
        head = hbox(spacing=12)
        titles = vbox(spacing=2)
        self.title_label = label(title, h1=True)
        self.subtitle_label = label(subtitle, muted=True)
        self.subtitle_label.setVisible(bool(subtitle))
        titles.addWidget(self.title_label)
        titles.addWidget(self.subtitle_label)
        head.addLayout(titles)
        head.addStretch(1)
        self.actions = hbox(spacing=8)
        head.addLayout(self.actions)
        self.root.addLayout(head)
        ctx.group_opened.connect(self._group_changed)

    def set_subtitle(self, text: str) -> None:
        self.subtitle_label.setText(text)
        self.subtitle_label.setVisible(bool(text))

    # ---------------------------------------------------------------- Lebenszyklus
    def _group_changed(self) -> None:
        self.loaded_at = 0.0
        self.on_group_changed()

    def on_group_changed(self) -> None:
        pass

    def on_show(self, arg=None) -> None:
        if self.loaded_at == 0.0 and not self.loading:
            self.refresh(silent=False)

    def on_hide(self) -> None:
        pass

    def due(self) -> bool:
        if not self.interval_setting or self.loading or self.loaded_at == 0.0:
            return False
        interval = int(self.ctx.settings.get(self.interval_setting) or 0)
        return interval > 0 and time.monotonic() - self.loaded_at > interval

    def mark_loaded(self) -> None:
        self.loaded_at = time.monotonic()
        self.loading = False

    def refresh(self, silent: bool = True) -> None:
        self.mark_loaded()

    def add_refresh_button(self) -> Button:
        b = Button(tr("common.refresh"), "refresh-cw")
        b.clicked.connect(lambda: self.refresh(silent=False))
        self.actions.addWidget(b)
        return b

    def kind_row(self, *badges) -> None:
        row = hbox(*badges, "stretch", spacing=6)
        self.root.addLayout(row)
