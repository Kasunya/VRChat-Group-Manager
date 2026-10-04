"""Mitglieder: Liste mit Avatar, Suche, Rollenfilter, Kick/Ban, Kontextmenü, Doppelklick → Profil."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QComboBox, QMenu, QStackedWidget

from ...core import fields as F
from ...core.actions import ACTIONS
from ...i18n import tr
from ..cardgrid import CardGrid
from ..icons import icon
from ..tables import Col, RecordModel, Table
from ..widgets import Button, IconButton, SearchField, confirm, copy_text, gate, hbox, label
from .base import Page, StateView


def run_sequence(ctx, action: str, rows: list[tuple[str, str]], source: str, reason: str = "",
                 delay_ms: int = 1500, on_finish=None, owner=None) -> None:
    """Führt eine Aktion nacheinander für mehrere User aus (mit Pause gegen Rate-Limits)."""
    results = {"ok": 0, "fail": 0}
    queue = list(rows)

    def step():
        if not queue:
            ctx.toast(tr("bulk.done", ok=results["ok"], total=len(rows)), "success" if not results["fail"] else "warning")
            if on_finish:
                on_finish(results)
            return
        uid, name = queue.pop(0)

        def done(ok):
            results["ok" if ok else "fail"] += 1
            QTimer.singleShot(delay_ms if queue else 0, step)
        ctx.perform(action, uid, name, reason=reason, source=source, on_done=done, owner=owner, quiet=True)
    step()


class MembersPage(Page):
    key = "members"
    interval_setting = "refresh_members"

    def __init__(self, ctx):
        super().__init__(ctx, tr("nav.members"))
        self.search = SearchField(tr("members.search"))
        self.search.textChanged.connect(self._filter)
        self.role_filter = QComboBox()
        self.role_filter.setMinimumWidth(180)
        self.role_filter.currentIndexChanged.connect(self._filter)
        self.btn_profile = Button(tr("members.profile"), "user")
        self.btn_mod = Button(tr("members.moderate"), "gavel")
        self.btn_kick = Button(tr("members.kick"), "user-x", "warning")
        self.btn_ban = Button(tr("members.ban"), "ban", "danger")
        self.btn_profile.clicked.connect(self.open_profile)
        self.btn_mod.clicked.connect(self.open_moderation)
        self.btn_kick.clicked.connect(lambda: self.bulk("group_kick"))
        self.btn_ban.clicked.connect(lambda: self.bulk("group_ban"))
        self.add_refresh_button()
        # Ansicht: Liste oder Karten (wie VRCX)
        self.btn_list = IconButton("list", tr("members.view_list"))
        self.btn_cards = IconButton("layout-grid", tr("members.view_cards"))
        self.btn_list.clicked.connect(lambda: self.set_view("list"))
        self.btn_cards.clicked.connect(lambda: self.set_view("cards"))
        self.root.addLayout(hbox(self.search, self.role_filter, self.btn_list, self.btn_cards, "stretch",
                                 self.btn_profile, self.btn_mod, self.btn_kick, self.btn_ban))

        self.model = RecordModel([
            Col(tr("col.name"), F.member_name, 260, avatar=F.member_icon, sort=lambda m: F.member_name(m).lower()),
            Col(tr("col.roles"), lambda m: ", ".join(self.ctx.role_names(F.member_role_ids(m))) or "–", 260),
            Col(tr("col.joined"), lambda m: F.fmt_dt(m.get("joinedAt"), False), 120,
                sort=lambda m: m.get("joinedAt") or ""),
            Col(tr("col.user_id"), F.member_user_id, stretch=True),
        ])
        self.table = Table(self.model, lambda m: f"{F.member_name(m)} {F.member_user_id(m)}", multi=True)
        self.table.doubleClicked.connect(lambda _: self.open_profile())
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(lambda pos: self.context_menu(pos, self.table))
        self.table.selectionModel().selectionChanged.connect(self.update_buttons)
        self.grid = CardGrid(self.table)
        self.grid.doubleClicked.connect(lambda _: self.open_profile())
        self.grid.setContextMenuPolicy(Qt.CustomContextMenu)
        self.grid.customContextMenuRequested.connect(lambda pos: self.context_menu(pos, self.grid))
        self.views = QStackedWidget()
        self.views.addWidget(self.table)
        self.views.addWidget(self.grid)
        self.state = StateView(self.views, empty_icon="users")
        self.root.addWidget(self.state, 1)
        self.status = label("", muted=True)
        self.root.addWidget(self.status)
        ctx.members_changed.connect(self._members_changed)
        ctx.roles_changed.connect(self._roles_changed)
        self.set_view(ctx.settings.get("members_view"), save=False)
        self.update_buttons()

    def set_view(self, mode: str, save: bool = True) -> None:
        cards = mode == "cards"
        self.views.setCurrentWidget(self.grid if cards else self.table)
        self.btn_cards.variant = "primary" if cards else "ghost"
        self.btn_list.variant = "ghost" if cards else "primary"
        self.btn_cards.update()
        self.btn_list.update()
        if save:
            self.ctx.settings.set("members_view", "cards" if cards else "list")

    def on_group_changed(self) -> None:
        self.model.set_rows([])
        self.state.loading()
        self._fill_roles()
        self.update_buttons()

    def _fill_roles(self) -> None:
        cur = self.role_filter.currentData()
        self.role_filter.blockSignals(True)
        self.role_filter.clear()
        self.role_filter.addItem(tr("members.all_roles"), "")
        for r in self.ctx.sorted_roles():
            self.role_filter.addItem(r.get("name", r.get("id")), r.get("id"))
        idx = self.role_filter.findData(cur)
        self.role_filter.setCurrentIndex(max(0, idx))
        self.role_filter.blockSignals(False)

    def _roles_changed(self) -> None:
        self._fill_roles()
        self.model.layoutChanged.emit()

    def refresh(self, silent: bool = True) -> None:
        if self.loading:
            return
        self.loading = True
        first = not self.model.rows
        if first:
            self.state.loading()
        total = self.ctx.group.get("memberCount")
        loaded = []

        def page(items):
            loaded.extend(items)
            if first:
                self.model.append_rows(items)
                self.state.show_content()
            self.status.setText(tr("members.loading", n=len(loaded), total=total or "?"))

        def done():
            self.mark_loaded()
            self._members_changed()
        self.ctx.load_members(page, done, owner=self, silent=silent)

    def _members_changed(self) -> None:
        rows = sorted(self.ctx.members.values(), key=lambda m: F.member_name(m).lower())
        self.model.set_rows(rows)
        if rows:
            self.state.show_content()
        elif self.ctx.members_complete:
            self.state.show_empty(tr("members.empty"), tr("members.empty_hint"))
        self.status.setText(tr("members.count", n=len(rows)) + "  ·  " + tr("members.hint"))
        self._filter()

    def _filter(self) -> None:
        self.table.proxy.set_query(self.search.text())
        role = self.role_filter.currentData()
        self.table.proxy.set_predicate((lambda m: role in F.member_role_ids(m)) if role else None)

    def update_buttons(self) -> None:
        rows = self.table.selected_rows()
        self.btn_profile.setEnabled(len(rows) == 1)
        self.btn_mod.setEnabled(len(rows) == 1)
        for btn, action in ((self.btn_kick, "group_kick"), (self.btn_ban, "group_ban")):
            chk = self.ctx.check(action, rows[0] if len(rows) == 1 else None)
            gate(btn, chk)
            if chk and not rows:
                btn.setEnabled(False)
                btn.setToolTip(tr("members.select_first"))
            elif chk:
                btn.setToolTip(ACTIONS[action].description)

    # ---------------------------------------------------------------- Aktionen
    def open_profile(self) -> None:
        m = self.table.current_row()
        if m:
            self.ctx.open_profile.emit(F.member_user_id(m))

    def open_moderation(self) -> None:
        m = self.table.current_row()
        if m:
            self.ctx.open_moderation.emit(F.member_user_id(m), F.member_name(m))

    def bulk(self, action: str) -> None:
        rows = self.table.selected_rows()
        if not rows:
            return
        allowed = [(F.member_user_id(m), F.member_name(m)) for m in rows if self.ctx.check(action, m)]
        skipped = len(rows) - len(allowed)
        a = ACTIONS[action]
        text = tr("members.bulk_confirm", label=a.label, n=len(allowed)) + "\n\n" + a.description
        if skipped:
            text += "\n\n" + tr("members.bulk_skipped", n=skipped)
        if not allowed or not confirm(self, a.label, text, a.label, kind=a.kind):
            return
        run_sequence(self.ctx, action, allowed, tr("source.members"),
                     delay_ms=int(float(self.ctx.settings.get("mass_ban_delay")) * 1000), owner=self)

    def context_menu(self, pos, view=None) -> None:
        view = view or self.table
        m = view.row_at(pos)
        if not m:
            return
        uid, name = F.member_user_id(m), F.member_name(m)
        menu = QMenu(self)
        menu.addAction(icon("user"), tr("members.profile"), lambda: self.ctx.open_profile.emit(uid))
        menu.addAction(icon("gavel"), tr("members.moderate"), lambda: self.ctx.open_moderation.emit(uid, name))
        roles_menu = menu.addMenu(icon("shield"), tr("members.roles_menu"))
        current = set(F.member_role_ids(m))
        for r in self.ctx.sorted_roles():
            rid = r.get("id")
            has = rid in current
            act_key = "role_remove" if has else "role_assign"
            act = roles_menu.addAction(("✓  " if has else "     ") + r.get("name", rid))
            chk = self.ctx.check(act_key, m, rid)
            act.setEnabled(bool(chk))
            act.setToolTip(chk.reason if not chk else "")
            act.triggered.connect(lambda _=False, k=act_key, role=rid: self.ctx.perform(
                k, uid, name, role_id=role, source=tr("source.members"), owner=self))
        roles_menu.setToolTipsVisible(True)
        menu.addSeparator()
        for action in ("group_kick", "group_ban"):
            a = ACTIONS[action]
            act = menu.addAction(icon("user-x" if action == "group_kick" else "ban"), a.label)
            chk = self.ctx.check(action, m)
            act.setEnabled(bool(chk))
            act.setToolTip(chk.reason if not chk else a.description)
            act.triggered.connect(lambda _=False, ac=action: self._single(ac, uid, name))
        menu.setToolTipsVisible(True)
        menu.addSeparator()
        menu.addAction(icon("copy"), tr("common.copy_id"), lambda: copy_text(uid))
        menu.exec(view.viewport().mapToGlobal(pos))

    def _single(self, action: str, uid: str, name: str) -> None:
        a = ACTIONS[action]
        if confirm(self, a.label, tr("mod.confirm", label=a.label, name=name) + "\n\n" + a.description, a.label,
                   kind=a.kind):
            self.ctx.perform(action, uid, name, source=tr("source.members"), owner=self)
