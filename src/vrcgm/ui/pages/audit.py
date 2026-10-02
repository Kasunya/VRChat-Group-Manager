"""Audit-Log mit Typen (/auditLogTypes), Pagination, Filtern und lesbarer Darstellung."""
from __future__ import annotations

from PySide6.QtCore import QDate
from PySide6.QtWidgets import QCheckBox, QComboBox, QDateEdit, QLineEdit

from ...api import ApiError
from ...core import fields as F
from ...core.actions import API
from ...i18n import tr
from ..tables import Col, RecordModel, Table
from ..widgets import Button, Dialog, KindBadge, KVGrid, SearchField, copy_text, hbox, json_pretty, label
from .base import Page, StateView

EVENT_LABELS = {
    "group.update": "GRUPPE BEARBEITET",
    "group.member.join": "BEIGETRETEN",
    "group.member.leave": "VERLASSEN",
    "group.member.remove": "AUS GRUPPE ENTFERNT",
    "group.member.role.assign": "ROLLE ZUGEWIESEN",
    "group.member.role.unassign": "ROLLE ENTZOGEN",
    "group.member.user.update": "MITGLIED BEARBEITET",
    "group.user.ban": "GEBANNT",
    "group.user.unban": "ENTBANNT",
    "group.role.create": "ROLLE ERSTELLT",
    "group.role.update": "ROLLE BEARBEITET",
    "group.role.delete": "ROLLE GELÖSCHT",
    "group.invite.create": "EINGELADEN",
    "group.invite.cancel": "EINLADUNG ZURÜCKGEZOGEN",
    "group.request.create": "BEITRITTSANFRAGE",
    "group.request.reject": "ANFRAGE ABGELEHNT",
    "group.request.block": "ANFRAGE BLOCKIERT",
    "group.instance.create": "INSTANZ ERSTELLT",
    "group.instance.close": "INSTANZ GESCHLOSSEN",
    "group.instance.kick": "AUS INSTANZ GEKICKT",
    "group.instance.warn": "IN INSTANZ GEWARNT",
    "group.post.create": "POST ERSTELLT",
    "group.post.delete": "POST GELÖSCHT",
    "group.announcement.create": "ANKÜNDIGUNG ERSTELLT",
    "group.announcement.delete": "ANKÜNDIGUNG GELÖSCHT",
}
EVENT_COLORS = {"ban": "danger", "remove": "danger", "kick": "danger", "unban": "success", "join": "success",
                "assign": "accent", "unassign": "warning", "leave": "text_muted", "warn": "warning"}


def event_label(t: str) -> str:
    return EVENT_LABELS.get(t, t.replace("group.", "").replace(".", " ").upper())


def event_color(t: str) -> str:
    last = t.rsplit(".", 1)[-1]
    return EVENT_COLORS.get(last, "text")


class AuditPage(Page):
    key = "audit"
    PAGE = 100

    def __init__(self, ctx):
        super().__init__(ctx, tr("nav.audit"), tr("audit.subtitle"))
        self.offset = 0
        self.has_next = False
        self.total = None
        self.add_refresh_button()
        self.type_combo = QComboBox()
        self.type_combo.setMinimumWidth(240)
        self.type_combo.addItem(tr("audit.all_types"), "")
        self.use_dates = QCheckBox(tr("audit.period"))
        self.date_from = QDateEdit(QDate.currentDate().addDays(-30))
        self.date_to = QDateEdit(QDate.currentDate())
        for d in (self.date_from, self.date_to):
            d.setCalendarPopup(True)
            d.setDisplayFormat("dd.MM.yyyy")
            d.setEnabled(False)
        self.use_dates.toggled.connect(lambda on: (self.date_from.setEnabled(on), self.date_to.setEnabled(on)))
        self.ids = QLineEdit()
        self.ids.setPlaceholderText(tr("audit.ids_placeholder"))
        self.ids.setMinimumWidth(220)
        apply = Button(tr("audit.apply"), "filter", "primary")
        apply.clicked.connect(lambda: self.load(0))
        self.ids.returnPressed.connect(apply.click)
        self.root.addLayout(hbox(KindBadge(API, "/groups/{id}/auditLogs"), self.type_combo, self.use_dates,
                                 self.date_from, self.date_to, self.ids, apply, "stretch"))
        self.search = SearchField(tr("audit.search"))
        self.search.textChanged.connect(lambda t: self.table.proxy.set_query(t))
        self.prev = Button("", "chevron-left", tooltip=tr("audit.newer"))
        self.next = Button("", "chevron-right", tooltip=tr("audit.older"))
        self.page_label = label("", muted=True)
        self.prev.clicked.connect(lambda: self.load(max(0, self.offset - self.PAGE)))
        self.next.clicked.connect(lambda: self.load(self.offset + self.PAGE))
        self.root.addLayout(hbox(self.search, "stretch", self.page_label, self.prev, self.next))

        self.model = RecordModel([
            Col(tr("col.time"), lambda e: F.fmt_dt(e.get("created_at") or e.get("createdAt")), 130,
                sort=lambda e: e.get("created_at") or e.get("createdAt") or ""),
            Col(tr("col.event"), lambda e: event_label(e.get("eventType", "")), 200,
                color=lambda e: event_color(e.get("eventType", ""))),
            Col(tr("audit.col.readable"), self.readable, 340),
            Col(tr("audit.col.description"), lambda e: e.get("description", ""), stretch=True,
                tooltip=lambda e: e.get("description", "")),
        ])
        self.table = Table(self.model, lambda e: f"{e.get('eventType')} {self.readable(e)} {e.get('description')}")
        self.table.doubleClicked.connect(lambda _: self.details())
        self.state = StateView(self.table, empty_icon="scroll-text")
        self.root.addWidget(self.state, 1)

    def target_name(self, tid: str) -> str:
        if not tid:
            return ""
        if tid.startswith("usr_"):
            return self.ctx.name_of(tid)
        if tid.startswith("grol_"):
            return (self.ctx.roles.get(tid) or {}).get("name", tid)
        if tid.startswith("grp_"):
            return F.group_name(self.ctx.group) if tid == self.ctx.group_id else tid
        return tid

    def readable(self, e: dict) -> str:
        actor = e.get("actorDisplayName") or self.target_name(e.get("actorId", "")) or "?"
        target = self.target_name(e.get("targetId", ""))
        data = e.get("data") if isinstance(e.get("data"), dict) else {}
        role = data.get("roleName") or (self.ctx.roles.get(data.get("roleId", "")) or {}).get("name")
        parts = [actor]
        if target and target != actor:
            parts.append("→ " + target)
        if role:
            parts.append("· " + role)
        return " ".join(parts)

    def on_group_changed(self) -> None:
        self.model.set_rows([])
        self.state.loading()
        self.type_combo.clear()
        self.type_combo.addItem(tr("audit.all_types"), "")

    def refresh(self, silent: bool = True) -> None:
        chk = self.ctx.check("audit_view")
        if not chk:
            self.mark_loaded()
            self.state.show_empty(tr("state.no_permission"), chk.reason)
            return
        if self.type_combo.count() <= 1 and self.ctx.api:
            api, gid = self.ctx.api, self.ctx.group_id

            def types_done(types):
                for t in sorted(set(types or [])):
                    self.type_combo.addItem(f"{event_label(t)}  ({t})", t)
            self.ctx.run(lambda: api.groups.audit_types(gid), types_done, owner=self, silent=True)
        self.load(self.offset if silent else 0, silent)

    def load(self, offset: int, silent: bool = False) -> None:
        if not self.ctx.api or not self.ctx.group_id:
            return
        self.loading = True
        if not self.model.rows:
            self.state.loading()
        api, gid = self.ctx.api, self.ctx.group_id
        etype = self.type_combo.currentData()
        ids = [x.strip() for x in self.ids.text().replace(";", ",").split(",") if x.strip()]
        actor_ids = [i for i in ids if i.startswith("usr_")]
        start = end = None
        if self.use_dates.isChecked():
            start = self.date_from.date().toString("yyyy-MM-dd") + "T00:00:00Z"
            end = self.date_to.date().toString("yyyy-MM-dd") + "T23:59:59Z"

        def work():
            res = api.groups.audit_logs(gid, n=self.PAGE, offset=offset, event_types=[etype] if etype else None,
                                        actor_ids=actor_ids or None, start_date=start, end_date=end)
            if ids and not res.get("results"):
                res = api.groups.audit_logs(gid, n=self.PAGE, offset=offset,
                                            event_types=[etype] if etype else None, target_ids=ids,
                                            start_date=start, end_date=end)
            return res

        def done(res):
            self.mark_loaded()
            self.offset = offset
            rows = F.as_list(res.get("results"))
            self.has_next = bool(res.get("hasNext"))
            self.total = res.get("totalCount")
            self.model.set_rows(rows)
            if rows:
                self.state.show_content()
            else:
                self.state.show_empty(tr("audit.empty"))
            page = offset // self.PAGE + 1
            total = f" · {tr('audit.total', n=self.total)}" if self.total is not None else ""
            self.page_label.setText(tr("audit.page", n=page) + total)
            self.prev.setEnabled(offset > 0)
            self.next.setEnabled(self.has_next)

        def failed(exc):
            self.mark_loaded()
            if not self.model.rows:
                self.state.show_error(str(exc))
            return silent and isinstance(exc, ApiError)
        self.ctx.run(work, done, failed, owner=self, silent=silent)

    def details(self) -> None:
        e = self.table.current_row()
        if not e:
            return
        d = Dialog(self, event_label(e.get("eventType", "")), 620)
        d.body.addWidget(KVGrid([(tr("col.time"), F.fmt_dt(e.get("created_at"))),
                                 (tr("audit.actor"), f"{e.get('actorDisplayName', '')} ({e.get('actorId', '')})"),
                                 (tr("audit.target"), f"{self.target_name(e.get('targetId', ''))} ({e.get('targetId', '')})"),
                                 (tr("col.event"), e.get("eventType", "")),
                                 (tr("audit.col.description"), e.get("description", ""))]))
        raw = label(json_pretty(e.get("data") or {}), mono=True, selectable=True, wrap=True)
        d.body.addWidget(raw)
        cp = Button(tr("common.copy"), "copy")
        cp.clicked.connect(lambda: copy_text(json_pretty(e)))
        d.buttons.insertWidget(0, cp)
        d.add_button(tr("common.close"), "primary", "accept")
        d.exec()
