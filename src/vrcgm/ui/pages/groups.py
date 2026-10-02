"""Gruppenauswahl: Gruppen des Accounts werden automatisch geladen (inkl. Rechte). Manuelle ID nur als Fallback."""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QGridLayout, QLineEdit, QWidget

from ...api import ApiError
from ...core import fields as F
from ...core.permissions import has_management
from ...i18n import tr
from ..widgets import (Button, Card, Chip, ImageView, SearchField, Skeleton, clear_layout, hbox, label,
                       scroll_wrap, vbox)


class GroupCard(Card):
    def __init__(self, g: dict, managed: bool, recent: bool):
        super().__init__(hoverable=True, padding=14)
        self.g = g
        ic = ImageView(48, circle=False, radius=10, placeholder=F.group_name(g))
        ic.set_url(g.get("iconUrl", ""))
        name = label(F.group_name(g))
        name.setStyleSheet("font-weight: 600;")
        name.setWordWrap(True)
        sub = label(f"{F.group_code(g)}  ·  {tr('groups.members', n=g.get('memberCount', '?'))}", muted=True)
        chips = hbox(spacing=6)
        chips.addWidget(Chip(tr("groups.managed"), "success") if managed else Chip(tr("groups.member"), "text_muted"))
        if recent:
            chips.addWidget(Chip(tr("groups.recent"), "accent"))
        chips.addStretch(1)
        self.lay.addLayout(hbox(ic, vbox(name, sub, chips, spacing=4), spacing=12))
        self.setMinimumWidth(300)


class GroupSelectPage(QWidget):
    opened = Signal()

    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.setObjectName("Page")
        self.groups: list[dict] = []
        self.perms: dict = {}
        root = vbox(spacing=16, margins=(32, 28, 32, 28))
        self.setLayout(root)
        head = hbox(spacing=12)
        head.addLayout(vbox(label(tr("groups.title"), h1=True), label(tr("groups.subtitle"), muted=True), spacing=2))
        head.addStretch(1)
        self.search = SearchField(tr("groups.search"))
        self.search.textChanged.connect(self.render)
        head.addWidget(self.search)
        self.refresh_btn = Button(tr("common.refresh"), "refresh-cw")
        self.refresh_btn.clicked.connect(lambda: self.load(auto_open=False))
        head.addWidget(self.refresh_btn)
        self.logout_btn = Button(tr("nav.switch_account"), "arrow-left-right")
        self.logout_btn.clicked.connect(lambda: self.ctx.logout(forget=False))
        head.addWidget(self.logout_btn)
        root.addLayout(head)

        self.status = label("", muted=True)
        root.addWidget(self.status)
        self.grid_host = QWidget()
        self.grid = QGridLayout(self.grid_host)
        self.grid.setSpacing(12)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.skeleton = Skeleton(lines=2, avatar=True, rows=4)
        root.addWidget(self.skeleton)
        root.addWidget(scroll_wrap(self.grid_host), 1)

        manual = Card(padding=14)
        self.manual_id = QLineEdit()
        self.manual_id.setPlaceholderText(tr("groups.manual_placeholder"))
        self.manual_btn = Button(tr("groups.open"), "", "primary")
        self.manual_btn.clicked.connect(lambda: self.open_group(self.manual_id.text().strip()))
        self.manual_id.returnPressed.connect(self.manual_btn.click)
        manual.lay.addWidget(label(tr("groups.manual"), section=True))
        manual.lay.addLayout(hbox(self.manual_id, self.manual_btn))
        root.addWidget(manual)
        self.busy = False

    def load(self, auto_open: bool = True) -> None:
        api, me = self.ctx.api, self.ctx.me
        if not api:
            return
        self.skeleton.show()
        self.grid_host.hide()
        self.status.setText("")
        uid = me.get("id", "")

        def work():
            groups = api.users.groups(uid)
            try:
                perms = api.users.group_permissions(uid)
            except ApiError:
                perms = {}
            return groups, perms

        def done(res):
            self.groups, self.perms = res
            self.skeleton.hide()
            self.grid_host.show()
            self.render()
            last = (self.ctx.settings.get("last_group") or {}).get(uid)
            if auto_open and last and any(F.group_id(g) == last for g in self.groups):
                self.open_group(last)

        def failed(exc):
            self.skeleton.hide()
            self.grid_host.show()
            self.status.setText(tr("groups.load_failed", error=str(exc)))
            return isinstance(exc, ApiError)
        self.ctx.run(work, done, failed, owner=self)

    def render(self) -> None:
        clear_layout(self.grid)
        q = self.search.text().lower().strip()
        recent = {r["group_id"] for r in self.ctx.db.recent_groups(self.ctx.me.get("id", ""))}
        items = []
        for g in self.groups:
            gid = F.group_id(g)
            if not gid or (q and q not in F.group_name(g).lower() and q not in F.group_code(g).lower()):
                continue
            managed = has_management(self.perms.get(gid) or [])
            items.append((not managed, gid not in recent, F.group_name(g).lower(), g, managed, gid in recent))
        items.sort(key=lambda x: x[:3])
        cols = 3 if self.width() > 1100 else 2
        for i, (_, _, _, g, managed, rec) in enumerate(items):
            card = GroupCard(g, managed, rec)
            card.clicked.connect(lambda gid=F.group_id(g): self.open_group(gid))
            self.grid.addWidget(card, i // cols, i % cols)
        self.grid.setRowStretch(len(items) // cols + 1, 1)
        n_managed = sum(1 for it in items if it[4])
        self.status.setText(tr("groups.summary", n=len(items), m=n_managed) if self.groups else tr("groups.none"))

    def open_group(self, gid: str) -> None:
        if self.busy:
            return
        if not gid.startswith("grp_"):
            self.status.setText(tr("groups.invalid_id"))
            return
        self.busy = True
        self.status.setText(tr("groups.opening"))

        def ok():
            self.busy = False
            self.status.setText("")
            self.opened.emit()

        def failed(exc):
            self.busy = False
            self.status.setText(tr("groups.open_failed", error=str(exc)))
            return isinstance(exc, ApiError)
        self.ctx.open_group(gid, ok, failed, owner=self)

    def resizeEvent(self, e):  # noqa: N802
        super().resizeEvent(e)
        if self.groups and self.grid_host.isVisible():
            cols_now = 3 if self.width() > 1100 else 2
            if getattr(self, "_cols", None) != cols_now:
                self._cols = cols_now
                self.render()
