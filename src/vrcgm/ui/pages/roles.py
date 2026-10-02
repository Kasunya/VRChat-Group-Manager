"""Rollen: erstellen, bearbeiten, löschen, Rechte bearbeiten, Reihenfolge ändern, Mitgliedern zuweisen."""
from __future__ import annotations

from PySide6.QtWidgets import QCheckBox, QGridLayout, QLineEdit, QPlainTextEdit, QWidget

from ...api import ApiError
from ...core import fields as F
from ...core.actions import ACTIONS, API
from ...core.permissions import KNOWN_PERMISSIONS, permission_label
from ...i18n import tr
from ..tables import Col, RecordModel, Table
from ..widgets import Button, Dialog, KindBadge, confirm, gate, hbox, label, scroll_wrap
from .base import Page, StateView
from .lists import pick_user


class RoleDialog(Dialog):
    def __init__(self, parent, ctx, role: dict | None, catalog: list[dict]):
        super().__init__(parent, tr("roles.edit") if role else tr("roles.new"), 620)
        self.role = role or {}
        self.name = QLineEdit(self.role.get("name", ""))
        self.name.setPlaceholderText(tr("roles.name"))
        self.desc = QPlainTextEdit(self.role.get("description", ""))
        self.desc.setFixedHeight(70)
        self.desc.setPlaceholderText(tr("roles.description"))
        self.self_assign = QCheckBox(tr("roles.self_assignable"))
        self.self_assign.setChecked(bool(self.role.get("isSelfAssignable")))
        self.body.addWidget(KindBadge(API), 0)
        self.body.addWidget(label(tr("roles.name"), muted=True))
        self.body.addWidget(self.name)
        self.body.addWidget(label(tr("roles.description"), muted=True))
        self.body.addWidget(self.desc)
        self.body.addWidget(self.self_assign)
        self.body.addWidget(label(tr("roles.permissions"), section=True))
        host = QWidget()
        grid = QGridLayout(host)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(16)
        current = set(self.role.get("permissions") or [])
        self.checks: dict[str, QCheckBox] = {}
        perms = catalog or [{"name": k, "allowedToAdd": True} for k in KNOWN_PERMISSIONS]
        cat = {p.get("name"): p.get("displayName") for p in perms}
        perms = sorted(perms, key=lambda p: permission_label(p.get("name") or "", cat).lower())
        for i, p in enumerate(perms):
            name = p.get("name")
            if not name or name == "*":
                continue
            cb = QCheckBox(permission_label(name, cat))
            cb.setChecked(name in current)
            tip = p.get("help") or name
            if p.get("allowedToAdd") is False:
                cb.setEnabled(False)
                tip += "\n" + tr("roles.not_allowed")
            cb.setToolTip(tip)
            self.checks[name] = cb
            grid.addWidget(cb, i // 2, i % 2)
        sa = scroll_wrap(host)
        sa.setMinimumHeight(260)
        self.body.addWidget(sa)
        if "*" in current:
            self.body.addWidget(label(tr("roles.has_all"), muted=True, wrap=True))
        self.add_button(tr("common.cancel"))
        self.ok = self.add_button(tr("common.save"), "primary", "accept")
        self.ok.setEnabled(bool(self.name.text().strip()))
        self.name.textChanged.connect(lambda t: self.ok.setEnabled(bool(t.strip())))

    def values(self) -> dict:
        perms = [k for k, cb in self.checks.items() if cb.isChecked()]
        if "*" in (self.role.get("permissions") or []):
            perms = ["*"] + perms
        return {"name": self.name.text().strip(), "description": self.desc.toPlainText().strip(),
                "isSelfAssignable": self.self_assign.isChecked(), "permissions": perms}


class RolesPage(Page):
    key = "roles"

    def __init__(self, ctx):
        super().__init__(ctx, tr("nav.roles"), tr("roles.subtitle"))
        self.catalog: list[dict] = []
        self.add_refresh_button()
        self.btn_new = Button(tr("roles.new"), "plus", "primary")
        self.btn_edit = Button(tr("roles.edit"), "pencil")
        self.btn_delete = Button(tr("roles.delete"), "trash-2", "subtle-danger")
        self.btn_up = Button("", "arrow-up", tooltip=tr("roles.up"))
        self.btn_down = Button("", "arrow-down", tooltip=tr("roles.down"))
        self.btn_assign = Button(tr("roles.assign"), "user-plus")
        self.btn_unassign = Button(tr("roles.unassign"), "user-x")
        self.btn_new.clicked.connect(lambda: self.edit(None))
        self.btn_edit.clicked.connect(lambda: self.edit(self.table.current_row()))
        self.btn_delete.clicked.connect(self.delete)
        self.btn_up.clicked.connect(lambda: self.move(-1))
        self.btn_down.clicked.connect(lambda: self.move(1))
        self.btn_assign.clicked.connect(lambda: self.assign(True))
        self.btn_unassign.clicked.connect(lambda: self.assign(False))
        self.root.addLayout(hbox(KindBadge(API, "/groups/{id}/roles"), "stretch", self.btn_assign, self.btn_unassign,
                                 self.btn_up, self.btn_down, self.btn_edit, self.btn_delete, self.btn_new))
        self.model = RecordModel([
            Col(tr("roles.col.order"), lambda r: r.get("order", ""), 70, sort=lambda r: r.get("order") or 0),
            Col(tr("col.name"), lambda r: r.get("name", ""), 220),
            Col(tr("roles.col.flags"), self._flags, 260, color=lambda r: "accent" if r.get("isManagementRole") else None),
            Col(tr("roles.col.perms"), self._perms, 300, tooltip=lambda r: "\n".join(
                self._perm_name(p) for p in r.get("permissions") or [])),
            Col(tr("roles.description"), lambda r: r.get("description") or "–", stretch=True),
        ])
        self.table = Table(self.model)
        self.table.setSortingEnabled(False)
        self.table.doubleClicked.connect(lambda _: self.edit(self.table.current_row()))
        self.table.selectionModel().selectionChanged.connect(self.update_buttons)
        self.state = StateView(self.table, empty_icon="shield")
        self.root.addWidget(self.state, 1)
        self.root.addWidget(label(tr("roles.hint"), muted=True, wrap=True))
        ctx.roles_changed.connect(self._render)

    def _perm_name(self, p: str) -> str:
        if p == "*":
            return tr("roles.all_perms")
        return permission_label(p, {c.get("name"): c.get("displayName") for c in self.catalog})

    def _perms(self, r: dict) -> str:
        perms = r.get("permissions") or []
        if "*" in perms:
            return tr("roles.all_perms")
        return tr("roles.perm_count", n=len(perms)) if perms else "–"

    def _flags(self, r: dict) -> str:
        flags = []
        if r.get("defaultRole"):
            flags.append(tr("roles.flag.default"))
        if r.get("isManagementRole"):
            flags.append(tr("roles.flag.management"))
        if r.get("isSelfAssignable"):
            flags.append(tr("roles.flag.self"))
        if r.get("requiresTwoFactor"):
            flags.append("2FA")
        if r.get("id") in self.ctx.gctx.my_role_ids:
            flags.append(tr("roles.flag.yours"))
        return " · ".join(flags) or "–"

    def on_group_changed(self) -> None:
        self.catalog = []
        self._render()

    def refresh(self, silent: bool = True) -> None:
        if not self.ctx.api or not self.ctx.group_id:
            return
        self.loading = True
        api, gid = self.ctx.api, self.ctx.group_id

        def work():
            try:
                cat = api.groups.permissions_catalog(gid)
            except ApiError:
                cat = []
            return cat

        def done(cat):
            self.catalog = [c for c in cat if isinstance(c, dict)]
            self.mark_loaded()
            self.ctx.reload_roles(owner=self)
        self.ctx.run(work, done, owner=self, silent=silent)

    def _render(self) -> None:
        roles = self.ctx.sorted_roles()
        self.model.set_rows(roles)
        if roles:
            self.state.show_content()
        else:
            self.state.show_empty(tr("roles.empty"))
        self.update_buttons()

    def update_buttons(self) -> None:
        r = self.table.current_row()
        rid = (r or {}).get("id", "")
        gate(self.btn_new, self.ctx.check("role_manage"))
        for b in (self.btn_edit, self.btn_delete, self.btn_up, self.btn_down):
            chk = self.ctx.check("role_manage", role_id=rid) if r else self.ctx.check("role_manage")
            gate(b, chk)
            if chk and not r:
                b.setEnabled(False)
        if r and r.get("defaultRole"):
            for b in (self.btn_delete, self.btn_up, self.btn_down):
                b.setEnabled(False)
                b.setToolTip(tr("roles.default_fixed"))
        for b in (self.btn_assign, self.btn_unassign):
            chk = self.ctx.check("role_assign", None, rid) if r else self.ctx.check("role_assign")
            gate(b, chk)
            if chk and not r:
                b.setEnabled(False)

    # ---------------------------------------------------------------- Aktionen
    def edit(self, role: dict | None) -> None:
        if role is not None and not self.ctx.check("role_manage", role_id=role.get("id", "")):
            return
        dlg = RoleDialog(self, self.ctx, role, self.catalog)
        if not dlg.exec():
            return
        values = dlg.values()
        api, gid = self.ctx.api, self.ctx.group_id
        rid = (role or {}).get("id")

        def work():
            if rid:
                return api.groups.update_role(gid, rid, values)
            return api.groups.create_role(gid, values)

        def done(_):
            self.ctx.record("role_manage", "", values["name"], source=tr("source.roles"),
                            details=tr("details.role_edited" if rid else "details.role_created", name=values["name"]), kind=API)
            self.ctx.toast(tr("roles.saved", name=values["name"]), "success")
            self.ctx.reload_roles(owner=self)
        self.ctx.run(work, done, owner=self)

    def delete(self) -> None:
        r = self.table.current_row()
        if not r or not confirm(self, tr("roles.delete"), tr("roles.delete_confirm", name=r.get("name")), kind=API):
            return
        api, gid = self.ctx.api, self.ctx.group_id

        def done(_):
            self.ctx.record("role_manage", "", r.get("name", ""), source=tr("source.roles"),
                            details=tr("details.role_deleted", name=r.get("name", "")), kind=API)
            self.ctx.toast(tr("roles.deleted", name=r.get("name")), "success")
            self.ctx.reload_roles(owner=self)
        self.ctx.run(lambda: api.groups.delete_role(gid, r["id"]), done, owner=self)

    def move(self, direction: int) -> None:
        roles = [x for x in self.ctx.sorted_roles() if not x.get("defaultRole")]
        r = self.table.current_row()
        if not r or r not in roles:
            return
        i = roles.index(r)
        j = i + direction
        if not 0 <= j < len(roles):
            return
        other = roles[j]
        if not self.ctx.check("role_manage", role_id=other.get("id", "")):
            self.ctx.toast(self.ctx.check("role_manage", role_id=other.get("id", "")).reason, "warning")
            return
        a_order, b_order = r.get("order", i), other.get("order", j)
        if a_order == b_order:
            b_order = a_order + direction
        api, gid = self.ctx.api, self.ctx.group_id

        def work():
            api.groups.update_role(gid, r["id"], {"order": b_order})
            api.groups.update_role(gid, other["id"], {"order": a_order})

        def done(_):
            self.ctx.toast(tr("roles.moved"), "success")
            self.ctx.reload_roles(owner=self)
        self.ctx.run(work, done, owner=self)

    def assign(self, add: bool) -> None:
        r = self.table.current_row()
        if not r:
            return
        action = "role_assign" if add else "role_remove"

        def go(user):
            uid, name = F.user_id(user), F.user_name(user)
            self.ctx.perform(action, uid, name, role_id=r["id"], source=tr("source.roles"), owner=self)
        pick_user(self, ACTIONS[action].label + f" – {r.get('name')}", tr("pick.prompt"), go, ACTIONS[action].label)
