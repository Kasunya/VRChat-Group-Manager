"""Hauptfenster: Login → Gruppenauswahl → Arbeitsbereich (Seitenleiste + Seiten)."""
from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QByteArray, Qt, QTimer
from PySide6.QtWidgets import QApplication, QHBoxLayout, QMainWindow, QWidget

from .. import APP_NAME, DISPLAY_VERSION, IS_BETA, __version__
from ..api import SessionExpired, VRChatApi
from ..core import fields as F
from ..i18n import tr
from .anim import FadeStack
from .context import AppContext
from .icons import app_icon
from .modpanel import ModerationPanel
from .pages.audit import AuditPage
from .pages.dashboard import DashboardPage
from .pages.groups import GroupSelectPage
from .pages.groupsettings import GroupSettingsPage
from .pages.instances import InstancesPage
from .pages.lists import BansPage, InvitesPage, RequestsPage
from .pages.login import LoginPage
from .pages.events import EventsPage
from .pages.massban import MassBanPage
from .pages.members import MembersPage
from .pages.moderation import ModerationPage
from .pages.overview import OverviewPage
from .pages.players import PlayersPage
from .pages.posts import PostsPage
from .pages.profile import ProfilePage
from .pages.roles import RolesPage
from .pages.settings import SettingsPage
from .sidebar import Sidebar
from .theme import theme
from .widgets import ImageView, Skeleton, ToastHost, hbox, label, vbox

log = logging.getLogger(__name__)

NAV = [("overview", "nav.overview", "house"), ("dashboard", "nav.dashboard", "layout-dashboard"), ("members", "nav.members", "users"),
       ("instances", "nav.instances", "globe"), ("players", "nav.players", "user-check"), ("moderation", "nav.moderation", "gavel"),
       ("bans", "nav.bans", "ban"), ("requests", "nav.requests", "inbox"), ("invites", "nav.invites", "mail"),
       ("roles", "nav.roles", "shield"), ("posts", "nav.posts", "megaphone"), ("events", "nav.events", "calendar"),
       ("audit", "nav.audit", "scroll-text"),
       ("massban", "nav.massban", "user-x"), ("groupsettings", "nav.groupsettings", "sliders-horizontal")]
BOTTOM = [("settings", "nav.settings", "settings"), ("_switch", "nav.switch_group", "arrow-left-right"),
          ("_logout", "nav.logout", "log-out")]


class Shell(QWidget):
    """Arbeitsbereich mit Seitenleiste und Inhaltsseiten."""

    def __init__(self, ctx: AppContext, on_switch, on_logout):
        super().__init__()
        self.ctx, self.on_switch, self.on_logout = ctx, on_switch, on_logout
        self.sidebar = Sidebar([(k, tr(t), i) for k, t, i in NAV], [(k, tr(t), i) for k, t, i in BOTTOM],
                               collapsed=bool(ctx.settings.get("sidebar_collapsed")))
        self.sidebar.selected.connect(self.select)
        self.sidebar.collapsed_changed.connect(lambda c: ctx.settings.set("sidebar_collapsed", c))
        self.stack = FadeStack()
        self.stack.setObjectName("Content")
        self.pages = {}
        for cls in (OverviewPage, DashboardPage, MembersPage, InstancesPage, PlayersPage, ModerationPage, BansPage, RequestsPage,
                    InvitesPage, RolesPage, PostsPage, EventsPage, AuditPage, MassBanPage, GroupSettingsPage, SettingsPage, ProfilePage):
            page = cls(ctx)
            self.pages[page.key] = page
            self.stack.addWidget(page)
        # Kopfzeile rechts oben: eingeloggter Account
        self.me_avatar = ImageView(28, placeholder="?")
        self.me_name = label("")
        self.vr_dot = label("")
        top = hbox("stretch", self.vr_dot, 12, self.me_avatar, self.me_name, spacing=8, margins=(24, 12, 24, 0))
        right = vbox(spacing=0)
        right.addLayout(top)
        right.addWidget(self.stack, 1)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.sidebar)
        lay.addLayout(right, 1)
        self.current = ""
        self.history: list[tuple[str, object]] = []
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(1000)
        self._session_tick = 0
        ctx.navigate.connect(self.navigate)
        ctx.open_profile.connect(lambda uid: self.navigate("profile", uid))
        ctx.open_moderation.connect(self.open_moderation)
        self._panels: list = []

    def enter(self) -> None:
        g = self.ctx.group
        self.sidebar.set_group(F.group_name(g), g.get("iconUrl", ""))
        me = self.ctx.me
        self.me_name.setText(F.user_name(me))
        self.me_avatar.set_placeholder(F.user_name(me))
        self.me_avatar.set_url(F.user_icon(me))
        self.history.clear()
        self.current = ""
        self.navigate("overview")
        # Mitglieder im Hintergrund laden (Rollen in Instanz-/Profilansichten, Rechteprüfung)
        QTimer.singleShot(800, lambda: self.ctx.load_members(owner=self))

    def select(self, key: str) -> None:
        if key == "_switch":
            self.on_switch()
        elif key == "_logout":
            self.on_logout()
        else:
            self.navigate(key)

    def navigate(self, key: str, arg=None) -> None:
        if key == "_back":
            if self.history:
                prev, prev_arg = self.history.pop()
                self._show(prev, prev_arg if prev == "profile" else None, push=False)
            else:
                self._show("dashboard", None, push=False)
            return
        self._show(key, arg, push=True)

    def _show(self, key: str, arg, push: bool) -> None:
        page = self.pages.get(key)
        if not page:
            return
        old = self.pages.get(self.current)
        if old is page and arg is None:
            return
        if push and self.current and self.current != key:
            self.history.append((self.current, getattr(old, "uid", None)))
            self.history = self.history[-20:]
        if old is not None and old is not page:
            old.on_hide()
        self.current = key
        self.stack.setCurrentWidget(page)
        if key in self.sidebar.buttons:
            self.sidebar.set_active(key)
        page.on_show(arg)

    def open_moderation(self, uid: str, name: str) -> None:
        if not uid:
            return
        page = self.pages.get(self.current)
        source = page.title_label.text() if page and page.title_label.text() else self.current
        panel = ModerationPanel(self.ctx, uid, name or self.ctx.name_of(uid), source, self.window())
        self._panels = [p for p in self._panels if p.isVisible()] + [panel]
        panel.show()

    def _tick(self) -> None:
        page = self.pages.get(self.current)
        if page is not None and page.due():
            page.refresh(silent=True)
        running = self.ctx.watcher.vrchat_running
        state = (running, theme().hex("success" if running else "text_muted"))
        if state != getattr(self, "_vr_state", None):
            self._vr_state = state
            self.vr_dot.setText("●  " + (tr("shell.vrchat_on") if running else tr("shell.vrchat_off")))
            self.vr_dot.setStyleSheet(f"color: {state[1]};")
        self._session_tick += 1
        if self._session_tick % 300 == 0:  # alle 5 Minuten: Cookies (falls erneuert) verschlüsselt sichern
            self.ctx.refresh_saved_session()


class MainWindow(QMainWindow):
    def __init__(self, ctx: AppContext):
        super().__init__()
        self.ctx = ctx
        ctx.window = self
        self.restart_requested = False
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(app_icon())
        self.resize(1360, 860)
        self.setMinimumSize(1100, 700)
        geo = ctx.settings.get("window_geometry")
        if geo:
            try:
                self.restoreGeometry(QByteArray.fromBase64(geo.encode()))
            except Exception:  # noqa: BLE001
                pass
        self.toasts = ToastHost(self)
        ctx.toast = self.toasts.show
        from .update import UpdateManager
        self.updates = UpdateManager(ctx, self)
        self.updates.start()
        self.stack = FadeStack()
        self.stack.setObjectName("Root")
        self.setCentralWidget(self.stack)
        self.splash = QWidget()
        self.splash.setObjectName("Page")
        self.splash_text = label(tr("start.loading"), muted=True)
        sk = Skeleton(lines=2, avatar=True, rows=3)
        sk.setFixedWidth(420)
        self.splash.setLayout(vbox("stretch", hbox("stretch", label(APP_NAME, h1=True), "stretch"),
                                   hbox("stretch", self.splash_text, "stretch"), 16, hbox("stretch", sk, "stretch"),
                                   "stretch", margins=(32, 32, 32, 32)))
        self.login = LoginPage(ctx)
        self.groups = GroupSelectPage(ctx)
        self.shell = Shell(ctx, self.switch_group, self.logout)
        for w in (self.splash, self.login, self.groups, self.shell):
            self.stack.addWidget(w)
        self.groups.opened.connect(self.enter_group)
        ctx.session_started.connect(self.after_login)
        ctx.session_ended.connect(self.show_login)
        self.stack.setCurrentWidget(self.splash)
        QTimer.singleShot(50, self.autostart)

    # ---------------------------------------------------------------- Ablauf
    def autostart(self) -> None:
        s = self.ctx.settings
        uid = s.get("last_account")
        if not (uid and s.get("auto_login")):
            self.show_login("")
            return
        cookies = self.ctx.sessions.load(uid)
        acc = next((a for a in self.ctx.db.accounts() if a["user_id"] == uid), {"user_id": uid})
        if not cookies:
            if self.ctx.sessions.password(uid):
                self._relogin(uid, acc)
            else:
                self.show_login("")
            return
        self.splash_text.setText(tr("start.auto_login", name=acc.get("display_name") or ""))
        client = self.ctx.make_client(cookies)
        api = VRChatApi(client)

        def done(user):
            self.ctx.start_session(client, user, True)

        def failed(exc):
            if isinstance(exc, SessionExpired):
                self.ctx.sessions.discard(uid)
                if self.ctx.sessions.password(uid):
                    self._relogin(uid, acc)
                else:
                    self.show_login(tr("login.expired", name=acc.get("display_name", "")))
            else:
                self.show_login(tr("login.check_failed", error=str(exc)))
            return True
        self.ctx.run(lambda: api.auth.current_user(notify_expired=False), done, failed, owner=self)

    def _relogin(self, uid: str, acc: dict) -> None:
        self.splash_text.setText(tr("start.auto_login", name=acc.get("display_name") or ""))
        self.ctx.relogin(uid, lambda client, user: self.ctx.start_session(client, user, True),
                         lambda msg: self.show_login(msg or tr("login.expired", name=acc.get("display_name", ""))))

    def show_login(self, message: str = "") -> None:
        self.login.reset(message, error=bool(message))
        self.stack.setCurrentWidget(self.login)
        self.setWindowTitle(APP_NAME)
        if IS_BETA and self.ctx.settings.get("beta_notice_seen") != __version__:
            QTimer.singleShot(400, self.show_beta_notice)

    def show_beta_notice(self) -> None:
        """Hinweis beim ersten Start einer Beta-Version (einmal pro Beta-Version)."""
        if not self.isVisible() or self.ctx.settings.get("beta_notice_seen") == __version__:
            return
        from .widgets import Chip, Dialog, label
        d = Dialog(self, tr("beta.title"), 520)
        d.body.addWidget(Chip(f"BETA · {DISPLAY_VERSION}", "warning"), 0, Qt.AlignLeft)
        d.body.addWidget(label(tr("beta.text"), wrap=True))
        d.body.addWidget(label(tr("beta.feedback"), muted=True, wrap=True))
        d.add_button(tr("beta.ok"), "primary", "accept")
        d.exec()
        self.ctx.settings.set("beta_notice_seen", __version__)

    def after_login(self) -> None:
        self.stack.setCurrentWidget(self.groups)
        self.groups.load(auto_open=True)

    def enter_group(self) -> None:
        self.setWindowTitle(f"{APP_NAME} – {F.group_name(self.ctx.group)}")
        self.stack.setCurrentWidget(self.shell)
        self.shell.enter()

    def switch_group(self) -> None:
        self.stack.setCurrentWidget(self.groups)
        self.groups.load(auto_open=False)

    def logout(self) -> None:
        self.ctx.logout(forget=False)

    # ---------------------------------------------------------------- Neustart / Absturzhinweis
    def request_restart(self) -> None:
        """App sauber beenden und neu starten (z. B. nach Sprachwechsel)."""
        self.restart_requested = True
        self.close()

    def show_crash_notice(self, report: Path) -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        from .widgets import Button, Dialog, copy_text, label
        d = Dialog(self, tr("crash.title"), 520)
        d.body.addWidget(label(tr("crash.notice"), wrap=True))
        d.body.addWidget(label(str(report), muted=True, selectable=True, wrap=True))
        open_btn = Button(tr("crash.open_report"), "file-json")
        open_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(report))))
        copy_btn = Button(tr("crash.copy_report"), "copy")
        copy_btn.clicked.connect(lambda: (copy_text(report.read_text(encoding="utf-8", errors="replace")),
                                          copy_btn.setText(tr("common.copied"))))
        d.buttons.insertWidget(0, open_btn)
        d.buttons.insertWidget(1, copy_btn)
        d.add_button(tr("common.close"), "primary", "accept")
        d.exec()

    # ---------------------------------------------------------------- Fenster
    def resizeEvent(self, e):  # noqa: N802
        super().resizeEvent(e)
        self.toasts.relayout()

    def closeEvent(self, e):  # noqa: N802
        try:
            self.ctx.settings.set("window_geometry", bytes(self.saveGeometry().toBase64()).decode())
            self.ctx.refresh_saved_session()
        except Exception:  # noqa: BLE001
            log.exception("Error while closing")
        self.ctx.watcher.stop()
        try:
            self.updates.install_on_exit()  # geladenes Update beim Beenden still installieren
        except Exception:  # noqa: BLE001
            log.exception("Update on exit failed")
        super().closeEvent(e)
        QApplication.quit()  # offene Moderationspanels schließen mit (auch beim Beenden durch den Installer)
