"""Login: links Formular, rechts gespeicherte Accounts. 2FA im eigenen Dialog."""
from __future__ import annotations

import logging

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QCheckBox, QDialog, QLineEdit, QWidget

from ...api import ApiError, InvalidCredentials, SessionExpired, VRChatApi
from ... import APP_NAME, DISPLAY_VERSION, IS_BETA
from ...i18n import tr
from ..icons import icon
from ..widgets import (Button, Card, Chip, Dialog, IconButton, ImageView, clear_layout, hbox, label, vbox)

log = logging.getLogger(__name__)


# E-Mail-Code zuerst; ist er nicht verfügbar, die Authenticator-App (Authy …), zuletzt Wiederherstellungscode
TWOFA_ORDER = ("emailOtp", "totp", "otp")


class TwoFADialog(Dialog):
    def __init__(self, parent, ctx, api: VRChatApi, kinds: list[str], resend=None):
        super().__init__(parent, tr("2fa.title"), 400)
        self.ctx, self.api = ctx, api
        self.kinds = [k for k in TWOFA_ORDER if k in kinds] + [k for k in kinds if k not in TWOFA_ORDER] or ["emailOtp"]
        self.kind = self.kinds[0]
        self.resend_fn = resend  # erneut anmelden -> VRChat schickt eine neue E-Mail
        self.info = label("", wrap=True, muted=True)
        self.body.addWidget(self.info)
        self.code = QLineEdit()
        self.code.setAlignment(Qt.AlignCenter)
        self.code.setPlaceholderText(tr("2fa.placeholder"))
        self.code.setMaxLength(12)
        f = self.code.font()
        f.setPixelSize(20)
        f.setLetterSpacing(f.SpacingType.AbsoluteSpacing, 4)
        self.code.setFont(f)
        self.code.setFixedHeight(48)
        self.body.addWidget(self.code)
        # andere Methode wählen (Authenticator / E-Mail / Wiederherstellungscode), E-Mail-Code neu anfordern
        self.switch = Button("", "", "ghost", small=True)
        self.switch.clicked.connect(self._next_kind)
        self.resend = Button(tr("2fa.resend"), "mail", "ghost", small=True)
        self.resend.clicked.connect(self._resend)
        self.body.addLayout(hbox(self.switch, self.resend, "stretch", spacing=6))
        self.msg = label("", wrap=True, error=True)
        self.body.addWidget(self.msg)
        self.add_button(tr("common.cancel"))
        self.ok = Button(tr("2fa.confirm"), "check", "primary")
        self.ok.clicked.connect(self.submit)
        self.buttons.addWidget(self.ok)
        self.code.returnPressed.connect(self.submit)
        self._update_text()

    def _next_kind(self):
        self.kind = self.kinds[(self.kinds.index(self.kind) + 1) % len(self.kinds)]
        self.msg.setText("")
        self.code.clear()
        self._update_text()
        self.code.setFocus()

    def _update_text(self):
        self.info.setText(tr({"emailOtp": "2fa.email", "totp": "2fa.totp", "otp": "2fa.otp"}.get(self.kind, "2fa.totp")))
        nxt = self.kinds[(self.kinds.index(self.kind) + 1) % len(self.kinds)]
        self.switch.setText(tr("2fa.use", m=tr("2fa.m." + nxt)) if nxt in TWOFA_ORDER else nxt)
        self.switch.setVisible(len(self.kinds) > 1)
        self.resend.setVisible(self.kind == "emailOtp" and self.resend_fn is not None)

    def _resend_ready(self):
        try:
            self.resend.setEnabled(True)
        except RuntimeError:  # Dialog schon geschlossen
            pass

    def _resend(self):
        if not self.resend_fn:
            return
        self.resend.setEnabled(False)

        def done(_res):
            self.msg.setProperty("error", False)
            self.msg.style().unpolish(self.msg)
            self.msg.style().polish(self.msg)
            self.msg.setText(tr("2fa.resent"))
            QTimer.singleShot(30000, self._resend_ready)  # nicht im Sekundentakt anfordern

        def fail(exc):
            self.resend.setEnabled(True)
            self.msg.setText(str(exc))
            return True
        self.ctx.run(self.resend_fn, done, fail, owner=self)

    def submit(self):
        code = self.code.text().strip().replace(" ", "").replace("-", "")
        if not code or not self.ok.isEnabled():  # kein Doppel-Absenden (ein Code gilt nur einmal)
            return
        log.info("Checking 2FA code (%s)", self.kind)
        self.ok.setEnabled(False)
        self.msg.setText("")

        def work():
            if not self.api.auth.verify_2fa(self.kind, code):
                raise ApiError(400, tr("2fa.rejected"))
            return self.api.auth.current_user(notify_expired=False)

        def done(user):
            self.user = user
            self.accept()

        def fail(exc):
            log.info("2FA failed: %s", exc)
            self.ok.setEnabled(True)
            self.msg.setText(tr("2fa.invalid") if isinstance(exc, (SessionExpired, InvalidCredentials))
                             else str(exc))
            return True
        self.ctx.run(work, done, fail, owner=self)


class AccountCard(Card):
    remove = Signal(str)

    def __init__(self, acc: dict):
        super().__init__(hoverable=True, padding=12)
        self.acc = acc
        av = ImageView(44, placeholder=acc.get("display_name") or "?")
        av.set_url(acc.get("avatar_url", ""))
        names = vbox(label(acc.get("display_name") or acc["user_id"]), spacing=2)
        names.itemAt(0).widget().setStyleSheet("font-weight: 600;")
        sub = hbox(label(acc.get("username", ""), muted=True), spacing=6)
        sub.addWidget(Chip(tr("login.session_saved"), "success") if acc.get("has_session")
                      else Chip(tr("login.session_none"), "text_muted"))
        sub.addStretch(1)
        names.addLayout(sub)
        rm = IconButton("trash-2", tr("login.remove_account"))
        rm.clicked.connect(lambda: self.remove.emit(acc["user_id"]))
        self.lay.addLayout(hbox(av, names, "stretch", rm, spacing=12))


class LoginPage(QWidget):
    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.setObjectName("Page")
        outer = vbox(margins=(32, 32, 32, 32))
        self.setLayout(outer)
        outer.addStretch(1)
        title = label(APP_NAME, h1=True)
        title.setAlignment(Qt.AlignCenter)
        sub = label(tr("login.subtitle"), muted=True)
        sub.setAlignment(Qt.AlignCenter)
        outer.addWidget(title)
        outer.addWidget(sub)
        if IS_BETA:
            outer.addLayout(hbox("stretch", Chip(f"BETA · {DISPLAY_VERSION}", "warning"), "stretch"))
        outer.addSpacing(24)

        # ---- links: Formular
        form = Card(padding=24)
        form.setFixedWidth(400)
        form.lay.setSpacing(10)
        form.lay.addWidget(label(tr("login.title"), h2=True))
        form.lay.addWidget(label(tr("login.user"), muted=True))
        self.user = QLineEdit()
        self.user.setPlaceholderText(tr("login.user"))
        self.user.setFixedHeight(40)
        form.lay.addWidget(self.user)
        form.lay.addWidget(label(tr("login.password"), muted=True))
        self.pw = QLineEdit()
        self.pw.setEchoMode(QLineEdit.Password)
        self.pw.setPlaceholderText(tr("login.password"))
        self.pw.setFixedHeight(40)
        self._eye = self.pw.addAction(icon("eye"), QLineEdit.TrailingPosition)
        self._eye.setToolTip(tr("login.show_pw"))
        self._eye.triggered.connect(self._toggle_pw)
        form.lay.addWidget(self.pw)
        self.save = QCheckBox(tr("login.save"))
        self.save.setChecked(True)
        self.save.setToolTip(tr("login.save_tip"))
        form.lay.addWidget(self.save)
        self.remember_pw = QCheckBox(tr("login.save_pw"))
        self.remember_pw.setToolTip(tr("login.save_pw_tip"))
        self.save.toggled.connect(self.remember_pw.setEnabled)
        self.save.toggled.connect(lambda on: on or self.remember_pw.setChecked(False))
        form.lay.addWidget(self.remember_pw)
        self.btn = Button(tr("login.button"), "", "primary")
        self.btn.setFixedHeight(40)
        self.btn.clicked.connect(self.do_login)
        form.lay.addWidget(self.btn)
        self.msg = label("", wrap=True, error=True)
        form.lay.addWidget(self.msg)
        hint = label(tr("login.hint"), muted=True, wrap=True)
        form.lay.addWidget(hint)
        self.user.returnPressed.connect(self.pw.setFocus)
        self.pw.returnPressed.connect(self.do_login)

        # ---- rechts: gespeicherte Accounts
        self.saved = QWidget()
        self.saved.setFixedWidth(400)
        self.saved_lay = vbox(spacing=8)
        self.saved.setLayout(self.saved_lay)

        row = hbox("stretch", form, 32, self.saved, "stretch")
        row.setAlignment(form, Qt.AlignTop)
        row.setAlignment(self.saved, Qt.AlignTop)
        outer.addLayout(row)
        outer.addStretch(2)

    def _toggle_pw(self):
        visible = self.pw.echoMode() == QLineEdit.Password
        self.pw.setEchoMode(QLineEdit.Normal if visible else QLineEdit.Password)
        self._eye.setIcon(icon("eye-off" if visible else "eye"))

    def reset(self, message: str = "", error: bool = True) -> None:
        self.pw.clear()
        self.btn.setEnabled(True)
        self.msg.setProperty("error", error)
        self.msg.setText(message)
        self.msg.style().unpolish(self.msg)
        self.msg.style().polish(self.msg)
        self.render_accounts()
        self.user.setFocus()

    def render_accounts(self) -> None:
        clear_layout(self.saved_lay)
        accounts = self.ctx.sessions.accounts()
        if not accounts:
            self.saved.setVisible(False)
            return
        self.saved.setVisible(True)
        self.saved_lay.addWidget(label(tr("login.saved"), h2=True))
        for acc in accounts:
            card = AccountCard(acc)
            card.clicked.connect(lambda a=acc: self.login_saved(a))
            card.remove.connect(self.remove_account)
            self.saved_lay.addWidget(card)
        self.saved_lay.addStretch(1)

    def remove_account(self, uid: str) -> None:
        self.ctx.db.remove_account(uid)
        self.render_accounts()

    # ---------------------------------------------------------------- Login
    def set_busy(self, busy: bool, text: str = "") -> None:
        self.btn.setEnabled(not busy)
        self.msg.setProperty("error", False)
        self.msg.style().unpolish(self.msg)
        self.msg.style().polish(self.msg)
        self.msg.setText(text)

    def fail(self, text: str) -> None:
        self.btn.setEnabled(True)
        self.msg.setProperty("error", True)
        self.msg.style().unpolish(self.msg)
        self.msg.style().polish(self.msg)
        self.msg.setText(text)

    def do_login(self) -> None:
        u, p = self.user.text().strip(), self.pw.text()
        if not (u and p):
            self.fail(tr("login.missing"))
            return
        self.set_busy(True, tr("login.busy"))
        client = self.ctx.make_client(self.ctx.sessions.device_cookies(u))  # gemerktes Gerät: kein 2FA-Code
        api = VRChatApi(client)
        save = self.save.isChecked()
        creds = (u, p, save and self.remember_pw.isChecked())

        def done(res):
            self.pw.clear()
            if res.needs_2fa:
                log.info("Login: 2FA required (%s)", ", ".join(res.two_factor))
                self.set_busy(False, "")
                dlg = TwoFADialog(self.window(), self.ctx, api, res.two_factor, resend=lambda: api.auth.login(u, p))
                if dlg.exec() == QDialog.Accepted:
                    self.finish(client, dlg.user, save, creds)
                else:
                    log.info("Login: 2FA dialog cancelled")
                    self.fail(tr("login.2fa_cancelled"))
            else:
                self.finish(client, res.user, save, creds)

        def failed(exc):
            self.fail(str(exc) if isinstance(exc, ApiError) else tr("login.failed", error=str(exc)))
            return True
        self.ctx.run(lambda: api.auth.login(u, p), done, failed, owner=self)

    def finish(self, client, user: dict, save: bool, creds: tuple | None = None) -> None:
        log.info("Login successful (save session: %s)", save)
        if creds is not None:  # Login mit Passwort: "Passwort merken" übernehmen oder Gemerktes löschen
            u, p, remember = creds
            if remember:
                self.ctx.sessions.save_password(user.get("id", ""), u, p)
            else:
                self.ctx.sessions.forget_password(user.get("id", ""))
        saved = self.ctx.start_session(client, user, save)
        if save and not saved:
            self.ctx.toast(tr("login.save_failed"), "warning")

    def login_saved(self, acc: dict) -> None:
        cookies = self.ctx.sessions.load(acc["user_id"])
        if not cookies and self.ctx.sessions.password(acc["user_id"]):
            self.set_busy(True, tr("login.busy_saved", name=acc.get("display_name", "")))
            self.ctx.relogin(acc["user_id"], lambda client, user: self.finish(client, user, True), self.fail)
            return
        if not cookies:
            self.user.setText(acc.get("username") or "")
            self.fail(tr("login.need_password", name=acc.get("display_name", "")))
            self.pw.setFocus()
            return
        self.set_busy(True, tr("login.busy_saved", name=acc.get("display_name", "")))
        self.try_session(acc, cookies, on_fail=lambda m: self.fail(m))

    def try_session(self, acc: dict, cookies: dict, on_fail) -> None:
        client = self.ctx.make_client(cookies)
        api = VRChatApi(client)

        def done(user):
            self.finish(client, user, True)

        def failed(exc):
            if isinstance(exc, SessionExpired):
                self.ctx.sessions.discard(acc["user_id"])
                if self.ctx.sessions.password(acc["user_id"]):
                    self.ctx.relogin(acc["user_id"], lambda client, user: self.finish(client, user, True), on_fail)
                    return
                self.render_accounts()
                on_fail(tr("login.expired", name=acc.get("display_name", "")))
            else:
                on_fail(tr("login.check_failed", error=str(exc)))
            return True
        self.ctx.run(lambda: api.auth.current_user(notify_expired=False), done, failed, owner=self)
