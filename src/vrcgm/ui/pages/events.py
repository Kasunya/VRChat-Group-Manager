"""Events (Gruppenkalender): anstehende/vergangene Events, erstellen, bearbeiten, löschen.
Endpunkte laut Spezifikation (calendar.yaml): GET /calendar/{groupId}, POST /calendar/{groupId}/event,
PUT /calendar/{groupId}/{calendarId}/event, DELETE /calendar/{groupId}/{calendarId}."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from PySide6.QtCore import QDateTime, Qt
from PySide6.QtWidgets import QCheckBox, QComboBox, QDateTimeEdit, QFormLayout, QLineEdit, QMenu, QPlainTextEdit

from ...core import fields as F
from ...core.actions import API
from ...core.languages import language_name
from ...i18n import tr
from ..icons import icon
from ..tables import Col, RecordModel, Table
from ..widgets import Button, Dialog, KindBadge, confirm, gate, hbox, label
from .base import Page, StateView
from .groupsettings import GroupSettingsPage

CATEGORIES = ("hangout", "gaming", "music", "dance", "performance", "arts", "avatars", "education", "exploration",
              "film_media", "roleplaying", "wellness", "other")
ACCESS = ("group", "public")
PLATFORMS = (("standalonewindows", "PC"), ("android", "Android / Quest"), ("ios", "iOS"))


def iso_utc(dt: QDateTime) -> str:
    return dt.toUTC().toString("yyyy-MM-ddTHH:mm:ss.zzzZ")


def to_qdt(value) -> QDateTime:
    dt = F.parse_dt(value)
    if not dt:
        return QDateTime.currentDateTime()
    return QDateTime.fromSecsSinceEpoch(int(dt.timestamp()))


class EventDialog(Dialog):
    def __init__(self, parent, ev: dict | None = None):
        ev = ev or {}
        super().__init__(parent, tr("events.edit") if ev else tr("events.new"), 600)
        self.ev = ev
        self.body.addWidget(KindBadge(API), 0, Qt.AlignLeft)
        form = QFormLayout()
        form.setSpacing(10)
        self.title_edit = QLineEdit(ev.get("title", ""))
        self.title_edit.setMaxLength(64)
        self.desc = QPlainTextEdit(ev.get("description", ""))
        self.desc.setFixedHeight(110)
        start = to_qdt(ev.get("startsAt")) if ev else QDateTime.currentDateTime().addSecs(3600)
        end = to_qdt(ev.get("endsAt")) if ev else start.addSecs(2 * 3600)
        self.start, self.end = QDateTimeEdit(start), QDateTimeEdit(end)
        for w in (self.start, self.end):
            w.setCalendarPopup(True)
            w.setDisplayFormat("dd.MM.yyyy HH:mm")
        self.category = QComboBox()
        for c in CATEGORIES:
            self.category.addItem(tr("events.cat." + c), c)
        self.category.setCurrentIndex(max(0, self.category.findData(ev.get("category", "hangout"))))
        self.access = QComboBox()
        for a in ACCESS:
            self.access.addItem(tr("events.access." + a), a)
        self.access.setCurrentIndex(max(0, self.access.findData(ev.get("accessType", "group"))))
        self.langs = [GroupSettingsPage._lang_box() for _ in range(3)]
        for box, code in zip(self.langs, F.as_list(ev.get("languages"))):
            box.setCurrentIndex(max(0, box.findData(str(code).lower())))
        current = set(F.as_list(ev.get("platforms"))) or {"standalonewindows", "android"}
        self.platforms = {key: QCheckBox(name) for key, name in PLATFORMS}
        for key, cb in self.platforms.items():
            cb.setChecked(key in current)
        self.notify = QCheckBox(tr("events.notify"))
        form.addRow(tr("events.title"), self.title_edit)
        form.addRow(tr("events.description"), self.desc)
        form.addRow(tr("events.start"), self.start)
        form.addRow(tr("events.end"), self.end)
        form.addRow(tr("events.category"), self.category)
        form.addRow(tr("events.access"), self.access)
        form.addRow(tr("events.languages"), hbox(*self.langs, spacing=6))
        form.addRow(tr("events.platforms"), hbox(*self.platforms.values(), "stretch"))
        self.body.addLayout(form)
        if not ev:
            self.body.addWidget(self.notify)
        self.msg = label("", error=True, wrap=True)
        self.body.addWidget(self.msg)
        self.add_button(tr("common.cancel"))
        self.ok = Button(tr("common.save"), "save", "primary")
        self.ok.clicked.connect(self._accept)
        self.buttons.addWidget(self.ok)

    def _accept(self) -> None:
        if not self.title_edit.text().strip() or not self.desc.toPlainText().strip():
            self.msg.setText(tr("events.err_required"))
            return
        if self.end.dateTime() <= self.start.dateTime():
            self.msg.setText(tr("events.err_time"))
            return
        self.accept()

    def values(self) -> dict:
        langs = []
        for box in self.langs:
            if box.currentData() and box.currentData() not in langs:
                langs.append(box.currentData())
        v = {"title": self.title_edit.text().strip(), "description": self.desc.toPlainText().strip(),
             "startsAt": iso_utc(self.start.dateTime()), "endsAt": iso_utc(self.end.dateTime()),
             "category": self.category.currentData(), "accessType": self.access.currentData(),
             "languages": langs, "platforms": [k for k, cb in self.platforms.items() if cb.isChecked()]}
        if not self.ev:
            v["sendCreationNotification"] = self.notify.isChecked()
        return v


class EventsPage(Page):
    key = "events"
    interval_setting = "refresh_lists"

    def __init__(self, ctx):
        super().__init__(ctx, tr("nav.events"), tr("events.subtitle"))
        self.mode = QComboBox()
        self.mode.addItem(tr("events.upcoming"), "upcoming")
        self.mode.addItem(tr("events.past"), "past")
        self.mode.currentIndexChanged.connect(lambda: self.refresh(silent=False))
        self.btn_new = Button(tr("events.new"), "plus", "primary")
        self.btn_new.clicked.connect(lambda: self.edit(None))
        self.btn_edit = Button(tr("events.edit"), "pencil")
        self.btn_edit.clicked.connect(lambda: self.edit(self.table.current_row()))
        self.btn_del = Button(tr("events.delete"), "trash-2", "danger")
        self.btn_del.clicked.connect(self.delete)
        self.actions.addWidget(KindBadge(API, "/calendar/{groupId}"))
        self.add_refresh_button()
        self.root.addLayout(hbox(label(tr("events.show"), muted=True), self.mode, "stretch", self.btn_edit,
                                 self.btn_del, self.btn_new))
        self.model = RecordModel([
            Col(tr("events.title"), lambda e: e.get("title", ""), 240, avatar=lambda e: e.get("imageUrl") or ""),
            Col(tr("events.start"), lambda e: F.fmt_dt(e.get("startsAt")), 140, sort=lambda e: e.get("startsAt") or ""),
            Col(tr("events.end"), lambda e: F.fmt_dt(e.get("endsAt")), 140, sort=lambda e: e.get("endsAt") or ""),
            Col(tr("events.category"), lambda e: tr("events.cat." + e["category"]) if e.get("category") in CATEGORIES
                else e.get("category", "–"), 120),
            Col(tr("events.access"), lambda e: tr("events.access." + e["accessType"]) if e.get("accessType") in ACCESS
                else e.get("accessType", "–"), 110),
            Col(tr("events.interested"), lambda e: e.get("interestedUserCount", 0), 90,
                sort=lambda e: e.get("interestedUserCount", 0)),
            Col(tr("events.languages"), lambda e: ", ".join(language_name(x) for x in F.as_list(e.get("languages")))
                or "–", stretch=True),
        ])
        self.table = Table(self.model, lambda e: f"{e.get('title', '')} {e.get('description', '')}")
        self.table.doubleClicked.connect(lambda _: self.edit(self.table.current_row()))
        self.table.selectionModel().selectionChanged.connect(self.update_buttons)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self.menu)
        self.state = StateView(self.table, empty_icon="calendar")
        self.root.addWidget(self.state, 1)
        self.update_buttons()

    def on_group_changed(self) -> None:
        self.model.set_rows([])
        self.update_buttons()

    def on_show(self, arg=None) -> None:
        super().on_show(arg)
        if arg == "create":
            self.edit(None)

    def update_buttons(self) -> None:
        chk = self.ctx.check("event_manage")
        for b in (self.btn_new, self.btn_edit, self.btn_del):
            gate(b, chk)
        if chk:
            has = self.table.current_row() is not None
            self.btn_edit.setEnabled(has)
            self.btn_del.setEnabled(has)

    def refresh(self, silent: bool = True) -> None:
        if not self.ctx.group_id or not self.ctx.api:
            return
        self.loading = True
        if not self.model.rows:
            self.state.loading()
        api, gid, mode = self.ctx.api, self.ctx.group_id, self.mode.currentData()
        now = datetime.now(timezone.utc)

        def work():
            if mode == "upcoming":
                rows = api.calendar.events(gid, after=now.strftime("%Y-%m-%dT%H:%M:%S.000Z"))
                return sorted(rows, key=lambda e: e.get("startsAt") or "")
            seen, rows = set(), []
            for month in (now, now.replace(day=1) - timedelta(days=1)):  # dieser und letzter Monat
                for e in api.calendar.events(gid, date=month.strftime("%Y-%m-%dT00:00:00.000Z")):
                    end = F.parse_dt(e.get("endsAt"))
                    if end and not end.tzinfo:
                        end = end.replace(tzinfo=timezone.utc)
                    if e.get("id") not in seen and end and end < now:
                        seen.add(e.get("id"))
                        rows.append(e)
            return sorted(rows, key=lambda e: e.get("startsAt") or "", reverse=True)

        def done(rows):
            self.mark_loaded()
            self.model.set_rows(rows or [])
            if rows:
                self.state.show_content()
            else:
                self.state.show_empty(tr("events.none"), tr("events.none_hint"))
            self.update_buttons()

        def failed(exc):
            self.mark_loaded()
            self.state.show_error(str(exc))
            return silent
        self.ctx.run(work, done, failed, owner=self, silent=silent)

    def edit(self, ev: dict | None) -> None:
        if not self.ctx.check("event_manage"):
            return
        dlg = EventDialog(self, ev)
        if not dlg.exec():
            return
        values = dlg.values()
        api, gid = self.ctx.api, self.ctx.group_id

        def done(_res):
            self.ctx.record("event_manage", "", values["title"], source=tr("nav.events"),
                            details=tr("events.log_saved", title=values["title"]))
            self.ctx.toast(tr("events.saved"), "success")
            self.refresh(silent=True)
        if ev:
            self.ctx.run(lambda: api.calendar.update(gid, ev["id"], values), done, owner=self)
        else:
            self.ctx.run(lambda: api.calendar.create(gid, values), done, owner=self)

    def delete(self) -> None:
        ev = self.table.current_row()
        if not ev or not confirm(self, tr("events.delete"), tr("events.delete_confirm", title=ev.get("title", "")),
                                 tr("events.delete"), kind=API):
            return
        api, gid = self.ctx.api, self.ctx.group_id

        def done(_res):
            self.ctx.record("event_manage", "", ev.get("title", ""), source=tr("nav.events"),
                            details=tr("events.log_deleted", title=ev.get("title", "")))
            self.model.remove_where(lambda e: e.get("id") == ev.get("id"))
            self.ctx.toast(tr("events.deleted"), "success")
            self.update_buttons()
        self.ctx.run(lambda: api.calendar.delete(gid, ev["id"]), done, owner=self)

    def menu(self, pos) -> None:
        ev = self.table.row_at(pos)
        if not ev:
            return
        chk = self.ctx.check("event_manage")
        m = QMenu(self)
        a = m.addAction(icon("pencil"), tr("events.edit"), lambda: self.edit(ev))
        a.setEnabled(bool(chk))
        a = m.addAction(icon("trash-2"), tr("events.delete"), self.delete)
        a.setEnabled(bool(chk))
        m.exec(self.table.viewport().mapToGlobal(pos))
