"""Ban-Liste, Beitrittsanfragen und Einladungen."""
from __future__ import annotations

from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMenu

from ...api import ApiError
from ...core import fields as F
from ...core.actions import ACTIONS, API, LOCAL
from ...i18n import tr
from ..icons import icon
from ..tables import Col, RecordModel, Table
from ..widgets import (Button, ImageView, KindBadge, SearchField, ask_text, confirm, copy_text, gate, hbox,
                       label, vbox, Dialog)
from .base import Page, StateView


def pick_user(page, title: str, prompt: str, on_user: Callable[[dict], None], ok_text: str = "") -> None:
    """User per ID, Profil-Link oder Name auflösen und vor der Aktion zur Bestätigung anzeigen."""
    text = ask_text(page, title, prompt, tr("pick.placeholder"), required=True, multiline=False)
    if not text:
        return
    api = page.ctx.api

    def done(user: dict):
        d = Dialog(page, title)
        av = ImageView(56, placeholder=F.user_name(user))
        av.set_url(F.user_icon(user))
        d.body.addLayout(hbox(av, vbox(label(F.user_name(user), h2=True), label(F.user_id(user), muted=True,
                                                                               selectable=True)), "stretch"))
        d.add_button(tr("common.cancel"))
        d.add_button(ok_text or tr("common.continue"), "primary", "accept")
        if d.exec():
            on_user(user)

    def failed(exc):
        page.ctx.toast(tr("pick.not_found", text=text), "error")
        return isinstance(exc, ApiError)
    page.ctx.run(lambda: api.resolve_user(text), done, failed, owner=page)


class _ListPage(Page):
    interval_setting = "refresh_lists"
    perm_action = ""

    def __init__(self, ctx, title: str, subtitle: str, cols: list[Col], empty_icon: str):
        super().__init__(ctx, title, subtitle)
        self.badge_row = hbox(spacing=6)
        self.root.addLayout(self.badge_row)
        self.search = SearchField()
        self.search.textChanged.connect(lambda t: self.table.proxy.set_query(t))
        self.bar = hbox(self.search, "stretch")
        self.root.addLayout(self.bar)
        self.model = RecordModel(cols)
        self.table = Table(self.model, lambda m: f"{F.member_name(m)} {F.member_user_id(m)}", multi=True)
        self.table.selectionModel().selectionChanged.connect(self.update_buttons)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._menu)
        self.state = StateView(self.table, empty_icon=empty_icon)
        self.root.addWidget(self.state, 1)
        self.status = label("", muted=True)
        self.root.addWidget(self.status)
        self.add_refresh_button()

    def set_badges(self, *badges) -> None:
        for b in badges:
            self.badge_row.addWidget(b)
        self.badge_row.addStretch(1)

    def fetch(self, api, gid) -> list:
        raise NotImplementedError

    def on_group_changed(self) -> None:
        self.model.set_rows([])
        self.state.loading()
        self.update_buttons()

    def refresh(self, silent: bool = True) -> None:
        if not self.ctx.api or not self.ctx.group_id:
            return
        chk = self.ctx.check(self.perm_action)
        if not chk:
            self.mark_loaded()
            self.state.show_empty(tr("state.no_permission"), chk.reason)
            self.update_buttons()
            return
        self.loading = True
        if not self.model.rows:
            self.state.loading()
        api, gid = self.ctx.api, self.ctx.group_id

        def done(rows):
            self.mark_loaded()
            self.set_rows(rows)

        def failed(exc):
            self.mark_loaded()
            if not self.model.rows:
                self.state.show_error(str(exc))
            return silent
        self.ctx.run(lambda: self.fetch(api, gid), done, failed, owner=self, silent=silent)

    def set_rows(self, rows: list) -> None:
        self.model.set_rows(rows)
        self.status.setText(tr("list.count", n=len(rows)))
        if rows:
            self.state.show_content()
        else:
            self.state.show_empty(*self.empty_text())
        self.update_buttons()

    def empty_text(self) -> tuple[str, str]:
        return tr("list.empty"), ""

    def update_buttons(self) -> None:
        pass

    def selected(self) -> list[dict]:
        return self.table.selected_rows()

    def _menu(self, pos) -> None:
        m = self.table.row_at(pos)
        if not m:
            return
        uid, name = F.member_user_id(m), F.member_name(m)
        menu = QMenu(self)
        menu.addAction(icon("user"), tr("members.profile"), lambda: self.ctx.open_profile.emit(uid))
        menu.addAction(icon("gavel"), tr("members.moderate"), lambda: self.ctx.open_moderation.emit(uid, name))
        menu.addAction(icon("copy"), tr("common.copy_id"), lambda: copy_text(uid))
        menu.exec(self.table.viewport().mapToGlobal(pos))


# ============================================================================ Bans
class BansPage(_ListPage):
    key = "bans"
    perm_action = "bans_view"

    def __init__(self, ctx):
        cols = [
            Col(tr("col.name"), F.member_name, 240, avatar=F.member_icon, sort=lambda m: F.member_name(m).lower()),
            Col(tr("bans.col.banned_at"), lambda m: F.fmt_dt(m.get("bannedAt") or m.get("createdAt")), 140,
                sort=lambda m: m.get("bannedAt") or m.get("createdAt") or ""),
            Col(tr("bans.col.reason"), lambda m: (self.notes.get(F.member_user_id(m)) or {}).get("reason") or "–",
                stretch=True, color=lambda m: "text" if self.notes.get(F.member_user_id(m)) else "text_muted"),
            Col(tr("col.user_id"), F.member_user_id, 300),
        ]
        super().__init__(ctx, tr("nav.bans"), tr("bans.subtitle"), cols, "ban")
        self.notes: dict = {}
        self.set_badges(KindBadge(API, tr("bans.badge_api")), KindBadge(LOCAL, tr("bans.badge_local")))
        self.btn_unban = Button(ACTIONS["group_unban"].label, "user-check", "secondary")
        self.btn_reason = Button(tr("bans.edit_reason"), "pencil")
        self.btn_ban = Button(tr("bans.ban_user"), "ban", "danger")
        self.btn_unban.clicked.connect(self.unban)
        self.btn_reason.clicked.connect(self.edit_reason)
        self.btn_ban.clicked.connect(self.ban_user)
        for b in (self.btn_reason, self.btn_unban, self.btn_ban):
            self.bar.addWidget(b)
        self.table.doubleClicked.connect(lambda _: self.edit_reason())
        ctx.bans_changed.connect(lambda: self.refresh(silent=True))

    def fetch(self, api, gid):
        return api.groups.bans(gid)

    def set_rows(self, rows):
        self.notes = self.ctx.db.ban_notes(self.ctx.group_id)
        super().set_rows(rows)

    def empty_text(self):
        return tr("bans.empty"), ""

    def update_buttons(self) -> None:
        rows = self.selected()
        chk = self.ctx.check("group_unban")
        gate(self.btn_unban, chk)
        if chk and not rows:
            self.btn_unban.setEnabled(False)
        self.btn_reason.setEnabled(len(rows) == 1)
        gate(self.btn_ban, self.ctx.check("group_ban"))

    def unban(self) -> None:
        rows = self.selected()
        if not rows:
            return
        a = ACTIONS["group_unban"]
        names = ", ".join(F.member_name(m) for m in rows[:5]) + (" …" if len(rows) > 5 else "")
        if not confirm(self, a.label, tr("bans.unban_confirm", n=len(rows), names=names) + "\n\n" + a.description,
                       a.label, danger=False, kind=API):
            return
        from .members import run_sequence
        run_sequence(self.ctx, "group_unban", [(F.member_user_id(m), F.member_name(m)) for m in rows],
                     tr("source.bans"), delay_ms=int(float(self.ctx.settings.get("mass_ban_delay")) * 1000),
                     on_finish=lambda _: self.refresh(silent=True), owner=self)

    def edit_reason(self) -> None:
        m = self.table.current_row()
        if not m:
            return
        uid, name = F.member_user_id(m), F.member_name(m)
        current = (self.notes.get(uid) or {}).get("reason", "")
        text = ask_text(self, tr("bans.edit_reason"), tr("bans.reason_hint", name=name), tr("bans.reason_ph"),
                        initial=current, kind=LOCAL)
        if text is None:
            return
        self.ctx.db.set_ban_note(self.ctx.group_id, uid, name, text)
        self.ctx.record("ban_reason", uid, name, text, tr("source.bans"))
        self.notes = self.ctx.db.ban_notes(self.ctx.group_id)
        self.model.refresh()

    def ban_user(self) -> None:
        def go(user):
            uid, name = F.user_id(user), F.user_name(user)
            reason = ask_text(self, ACTIONS["group_ban"].label, tr("bans.ban_reason", name=name),
                              tr("bans.reason_ph"), kind=LOCAL)
            if reason is None:
                return
            if reason:
                self.ctx.db.set_ban_note(self.ctx.group_id, uid, name, reason)
            self.ctx.perform("group_ban", uid, name, reason=reason, source=tr("source.bans"), owner=self)
        pick_user(self, tr("bans.ban_user"), tr("pick.prompt"), go, ACTIONS["group_ban"].label)


# ============================================================================ Beitrittsanfragen
class RequestsPage(_ListPage):
    key = "requests"
    perm_action = "request_respond"

    def __init__(self, ctx):
        cols = [
            Col(tr("col.name"), F.member_name, 260, avatar=F.member_icon, sort=lambda m: F.member_name(m).lower()),
            Col(tr("requests.col.date"), lambda m: F.fmt_dt(m.get("createdAt") or m.get("joinedAt")), 160,
                sort=lambda m: m.get("createdAt") or ""),
            Col(tr("col.user_id"), F.member_user_id, stretch=True),
        ]
        super().__init__(ctx, tr("nav.requests"), tr("requests.subtitle"), cols, "inbox")
        self.set_badges(KindBadge(API, "PUT /groups/{id}/requests/{userId}"))
        self.btn_accept = Button(tr("requests.accept"), "check", "primary")
        self.btn_reject = Button(tr("requests.reject"), "x", "secondary")
        self.btn_block = Button(tr("requests.reject_block"), "ban", "subtle-danger")
        self.btn_accept.clicked.connect(lambda: self.respond(True))
        self.btn_reject.clicked.connect(lambda: self.respond(False))
        self.btn_block.clicked.connect(lambda: self.respond(False, True))
        for b in (self.btn_reject, self.btn_block, self.btn_accept):
            self.bar.addWidget(b)
        self.table.doubleClicked.connect(lambda _: self.table.current_row() and self.ctx.open_profile.emit(
            F.member_user_id(self.table.current_row())))

    def fetch(self, api, gid):
        return api.groups.requests(gid)

    def empty_text(self):
        return tr("requests.empty"), ""

    def update_buttons(self) -> None:
        rows = self.selected()
        chk = self.ctx.check("request_respond")
        for b in (self.btn_accept, self.btn_reject, self.btn_block):
            gate(b, chk)
            if chk and not rows:
                b.setEnabled(False)

    def respond(self, accept: bool, block: bool = False) -> None:
        rows = self.selected()
        if not rows:
            return
        label_key = "requests.accept" if accept else "requests.reject_block" if block else "requests.reject"
        if not accept and not confirm(self, tr(label_key), tr("requests.confirm", n=len(rows), action=tr(label_key)),
                                      tr(label_key), kind=API):
            return
        api, gid = self.ctx.api, self.ctx.group_id
        users = [(F.member_user_id(m), F.member_name(m)) for m in rows]

        def work():
            results = []
            for uid, name in users:
                try:
                    api.groups.respond_request(gid, uid, accept, block)
                    results.append((uid, name, None))
                except ApiError as exc:
                    results.append((uid, name, exc))
            return results

        def done(results):
            ok = 0
            for uid, name, exc in results:
                act = "REQUEST_ACCEPT" if accept else "REQUEST_REJECT_BLOCK" if block else "REQUEST_REJECT"
                self.ctx.record(act.lower(), uid, name, source=tr("source.requests"),
                                result="ok" if exc is None else "fehler", details=str(exc or ""), kind=API)
                ok += exc is None
            self.ctx.toast(tr("bulk.done", ok=ok, total=len(results)), "success" if ok == len(results) else "warning")
            if accept:
                self.ctx.members_complete = False
            self.refresh(silent=True)
        self.ctx.run(work, done, owner=self)


# ============================================================================ Einladungen
class InvitesPage(_ListPage):
    key = "invites"
    perm_action = "invite_manage"

    def __init__(self, ctx):
        cols = [
            Col(tr("col.name"), F.member_name, 260, avatar=F.member_icon, sort=lambda m: F.member_name(m).lower()),
            Col(tr("invites.col.date"), lambda m: F.fmt_dt(m.get("createdAt")), 160, sort=lambda m: m.get("createdAt") or ""),
            Col(tr("col.user_id"), F.member_user_id, stretch=True),
        ]
        super().__init__(ctx, tr("nav.invites"), tr("invites.subtitle"), cols, "mail")
        self.set_badges(KindBadge(API, "/groups/{id}/invites"))
        self.btn_delete = Button(tr("invites.delete"), "trash-2", "subtle-danger")
        self.btn_invite = Button(tr("invites.invite"), "user-plus", "primary")
        self.btn_delete.clicked.connect(self.delete)
        self.btn_invite.clicked.connect(self.invite)
        self.bar.addWidget(self.btn_delete)
        self.bar.addWidget(self.btn_invite)

    def fetch(self, api, gid):
        return api.groups.invites(gid)

    def empty_text(self):
        return tr("invites.empty"), ""

    def update_buttons(self) -> None:
        chk = self.ctx.check("invite_manage")
        gate(self.btn_invite, chk)
        gate(self.btn_delete, chk)
        if chk and not self.selected():
            self.btn_delete.setEnabled(False)

    def invite(self) -> None:
        api, gid = self.ctx.api, self.ctx.group_id

        def go(user):
            uid, name = F.user_id(user), F.user_name(user)

            def done(_):
                self.ctx.record("invite_send", uid, name, source=tr("source.invites"), kind=API)
                self.ctx.toast(tr("invites.sent", name=name), "success")
                self.refresh(silent=True)
            self.ctx.run(lambda: api.groups.invite(gid, uid), done, owner=self)
        pick_user(self, tr("invites.invite"), tr("pick.prompt"), go, tr("invites.invite"))

    def delete(self) -> None:
        rows = self.selected()
        if not rows or not confirm(self, tr("invites.delete"), tr("invites.delete_confirm", n=len(rows)), kind=API):
            return
        api, gid = self.ctx.api, self.ctx.group_id
        users = [(F.member_user_id(m), F.member_name(m)) for m in rows]

        def work():
            for uid, _ in users:
                api.groups.delete_invite(gid, uid)

        def done(_):
            for uid, name in users:
                self.ctx.record("invite_delete", uid, name, source=tr("source.invites"), kind=API)
            self.ctx.toast(tr("invites.deleted", n=len(users)), "success")
            self.refresh(silent=True)
        self.ctx.run(work, done, owner=self)
