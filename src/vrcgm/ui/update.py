"""Update-Steuerung in der App: prüfen (Start + alle 6 Stunden), im Hintergrund laden, Hinweis anzeigen und auf
Wunsch installieren. Wird „Später“ gewählt, installiert sich das geladene Update beim nächsten Beenden."""
from __future__ import annotations

import logging

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QPlainTextEdit

from .. import __version__, updater
from ..i18n import tr
from ..storage import paths
from .widgets import Button, Dialog, label

log = logging.getLogger(__name__)

FIRST_CHECK_MS = 15_000
INTERVAL_MS = 6 * 60 * 60 * 1000


class UpdateManager(QObject):
    status_changed = Signal(str)

    def __init__(self, ctx, window):
        super().__init__(window)
        self.ctx, self.window = ctx, window
        self.info: updater.UpdateInfo | None = None
        self.ready_path = None       # geprüfter Installer, bereit zur Installation
        self.busy = False
        self.prompted = ""           # Version, für die schon gefragt wurde
        self.status = ""
        self.timer = QTimer(self)
        self.timer.timeout.connect(lambda: self.check(manual=False))

    def start(self) -> None:
        # Automatisch nur in der installierten App (Quellcode/Tests fragen GitHub nie von selbst)
        if updater.can_install() and self.ctx.settings.get("auto_update"):
            QTimer.singleShot(FIRST_CHECK_MS, lambda: self.check(manual=False))
            self.timer.start(INTERVAL_MS)

    def set_auto(self, on: bool) -> None:
        self.ctx.settings.set("auto_update", on)
        if on:
            self.timer.start(INTERVAL_MS)
        else:
            self.timer.stop()

    def _set_status(self, text: str) -> None:
        self.status = text
        self.status_changed.emit(text)

    # ---------------------------------------------------------------- Prüfen / Laden
    def check(self, manual: bool = True) -> None:
        if self.busy:
            return
        self.busy = True
        self._set_status(tr("upd.checking"))

        def done(info):
            self.busy = False
            self.info = info
            if not info:
                self._set_status(tr("upd.up_to_date", version=__version__))
                if manual:
                    self.ctx.toast(tr("upd.up_to_date", version=__version__), "success")
                return
            log.info("Update available: %s", info.version)
            if updater.can_install():
                self.download()
            else:
                self._set_status(tr("upd.available_manual", version=info.version))
                if manual:
                    self.ctx.toast(tr("upd.available_manual", version=info.version), "info")

        def failed(exc):
            self.busy = False
            log.info("Update check failed: %s", exc)
            self._set_status(tr("upd.check_failed"))
            if manual:
                self.ctx.toast(tr("upd.check_failed"), "warning")
            return True
        self.ctx.run(lambda: updater.check(), done, failed, owner=self, silent=True)

    def download(self) -> None:
        info = self.info
        if not info:
            return
        self.busy = True
        self._set_status(tr("upd.downloading", version=info.version, pct=0))
        folder = paths.local_dir() / "updates"

        def work(progress):
            return updater.download(info, folder, lambda d, t: progress((d, t)))

        def step(dt):
            d, t = dt
            if t:
                self._set_status(tr("upd.downloading", version=info.version, pct=int(d * 100 / t)))

        def done(path):
            self.busy = False
            self.ready_path = path
            self._set_status(tr("upd.ready", version=info.version))
            self.ctx.toast(tr("upd.ready", version=info.version), "success")
            self.prompt()

        def failed(exc):
            self.busy = False
            log.warning("Update download failed: %s", exc)
            self._set_status(tr("upd.download_failed"))
            return True
        self.ctx.run(work, done, failed, owner=self, silent=True, progress=step)

    # ---------------------------------------------------------------- Installieren
    def prompt(self, force: bool = False) -> None:
        """Hinweis mit Änderungen; einmal pro Version automatisch, über die Einstellungen jederzeit."""
        info = self.info
        if not info or not self.ready_path or (self.prompted == info.version and not force):
            return
        if not self.window.isVisible():
            return
        self.prompted = info.version
        d = Dialog(self.window, tr("upd.title"), 560)
        d.body.addWidget(label(tr("upd.text", old=__version__, new=info.version), wrap=True))
        if info.notes:
            notes = QPlainTextEdit(info.notes)
            notes.setReadOnly(True)
            notes.setFixedHeight(200)
            d.body.addWidget(notes)
        d.body.addWidget(label(tr("upd.later_hint"), muted=True, wrap=True))
        page = Button(tr("upd.open_page"), "external-link")
        page.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(info.page_url)))
        d.buttons.insertWidget(0, page)
        d.add_button(tr("upd.later"))
        d.add_button(tr("upd.install_now"), "primary", "accept", "download")
        if d.exec():
            self.install(relaunch=True)

    def install(self, relaunch: bool) -> None:
        if not self.ready_path or not updater.can_install():
            return
        path, self.ready_path = self.ready_path, None
        try:
            updater.launch_installer(path, relaunch)
        except OSError as exc:
            log.error("Could not start installer: %s", exc)
            self.ready_path = path
            self.ctx.toast(tr("upd.install_failed"), "error")
            return
        if relaunch:
            self.window.close()

    def install_on_exit(self) -> None:
        """Beim Beenden: geladenes Update still installieren (ohne Neustart der App)."""
        if self.ready_path:
            self.install(relaunch=False)
