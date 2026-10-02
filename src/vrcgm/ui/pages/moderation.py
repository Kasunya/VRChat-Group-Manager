"""Moderationsübersicht (LOCAL): Historie durchsuchen/filtern, Case-IDs, Export als CSV/JSON."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QDate
from PySide6.QtWidgets import QCheckBox, QComboBox, QDateEdit, QFileDialog

from ...core import fields as F
from ...core.actions import API, LOCAL
from ...i18n import tr
from ...storage.modstore import ModStore
from ..tables import Col, RecordModel, Table
from ..widgets import Button, Dialog, KindBadge, KVGrid, SearchField, hbox, kind_label, label
from .base import Page, StateView


class ModerationPage(Page):
    key = "moderation"
    needs_group = False

    def __init__(self, ctx):
        super().__init__(ctx, tr("nav.moderation"), tr("modpage.subtitle"))
        self.search = SearchField(tr("modpage.search"))
        self.search.textChanged.connect(self.reload)
        self.kind = QComboBox()
        self.kind.addItem(tr("modpage.all_kinds"), "")
        self.kind.addItem(kind_label(LOCAL), LOCAL)
        self.kind.addItem(kind_label(API), API)
        self.kind.currentIndexChanged.connect(self.reload)
        self.action = QComboBox()
        self.action.setMinimumWidth(170)
        self.action.currentIndexChanged.connect(self.reload)
        self.only_group = QCheckBox(tr("modpage.only_group"))
        self.only_group.setChecked(True)
        self.only_group.toggled.connect(self.reload)
        self.use_dates = QCheckBox(tr("audit.period"))
        self.date_from = QDateEdit(QDate.currentDate().addMonths(-1))
        self.date_to = QDateEdit(QDate.currentDate())
        for d in (self.date_from, self.date_to):
            d.setCalendarPopup(True)
            d.setDisplayFormat("dd.MM.yyyy")
            d.setEnabled(False)
            d.dateChanged.connect(self.reload)
        self.use_dates.toggled.connect(lambda on: (self.date_from.setEnabled(on), self.date_to.setEnabled(on),
                                                   self.reload()))
        csv_btn = Button(tr("modpage.export_csv"), "download")
        json_btn = Button(tr("modpage.export_json"), "file-json")
        csv_btn.clicked.connect(lambda: self.export("csv"))
        json_btn.clicked.connect(lambda: self.export("json"))
        self.actions.addWidget(KindBadge(LOCAL, tr("modpage.badge")))
        self.actions.addWidget(csv_btn)
        self.actions.addWidget(json_btn)
        self.root.addLayout(hbox(self.search, self.kind, self.action, self.only_group, self.use_dates,
                                 self.date_from, self.date_to, "stretch"))
        self.model = RecordModel([
            Col(tr("col.case"), lambda r: r["case_id"], 90),
            Col(tr("col.date"), lambda r: F.fmt_dt(r["created_at"]), 130, sort=lambda r: r["created_at"]),
            Col(tr("col.action"), lambda r: r["action"], 150),
            Col(tr("col.kind"), lambda r: kind_label(r["kind"]), 110, color=lambda r: "success" if r["kind"] == LOCAL else "info"),
            Col(tr("col.user"), lambda r: r.get("user_name") or r.get("user_id") or "–", 180),
            Col(tr("col.reason"), lambda r: r.get("reason") or r.get("details") or "–", stretch=True,
                tooltip=lambda r: (r.get("reason") or "") + ("\n" + r["details"] if r.get("details") else "")),
            Col(tr("col.moderator"), lambda r: r.get("moderator_name") or "–", 140),
            Col(tr("modpage.col.result"), lambda r: r.get("result") or "ok", 80,
                color=lambda r: "danger" if r.get("result") not in ("ok", "", None) else "success"),
        ])
        self.table = Table(self.model)
        self.table.doubleClicked.connect(lambda _: self.details())
        self.state = StateView(self.table, empty_icon="history")
        self.root.addWidget(self.state, 1)
        self.status = label("", muted=True)
        self.root.addWidget(self.status)
        ctx.case_added.connect(lambda _: self.isVisible() and self.reload())

    def on_show(self, arg=None) -> None:
        self._fill_actions()
        self.reload()

    def refresh(self, silent: bool = True) -> None:
        self.reload()

    def _fill_actions(self) -> None:
        cur = self.action.currentData()
        self.action.blockSignals(True)
        self.action.clear()
        self.action.addItem(tr("modpage.all_actions"), "")
        for a in self.ctx.modstore.actions():
            self.action.addItem(a, a)
        self.action.setCurrentIndex(max(0, self.action.findData(cur)))
        self.action.blockSignals(False)

    def current_rows(self) -> list[dict]:
        kind, action = self.kind.currentData(), self.action.currentData()
        df = dt = ""
        if self.use_dates.isChecked():
            df = self.date_from.date().toString("yyyy-MM-dd")
            dt = self.date_to.date().toString("yyyy-MM-dd")
        return self.ctx.modstore.search(text=self.search.text().strip(),
                                        group_id=self.ctx.group_id if self.only_group.isChecked() else "",
                                        kinds=[kind] if kind else [], actions=[action] if action else [],
                                        date_from=df, date_to=dt)

    def reload(self, *_) -> None:
        rows = self.current_rows()
        self.model.set_rows(rows)
        self.mark_loaded()
        if rows:
            self.state.show_content()
        else:
            self.state.show_empty(tr("modpage.empty"), tr("modpage.empty_hint"))
        self.status.setText(tr("list.count", n=len(rows)))

    def export(self, fmt: str) -> None:
        rows = self.current_rows()
        name = f"moderation.{fmt}"
        path, _ = QFileDialog.getSaveFileName(self, tr("modpage.export"), name,
                                              "CSV (*.csv)" if fmt == "csv" else "JSON (*.json)")
        if not path:
            return
        text = ModStore.to_csv(rows) if fmt == "csv" else ModStore.to_json(rows)
        Path(path).write_text(text, encoding="utf-8")
        self.ctx.toast(tr("modpage.exported", n=len(rows), path=path), "success")

    def details(self) -> None:
        r = self.table.current_row()
        if not r:
            return
        d = Dialog(self, f"{r['case_id']} · {r['action']}", 560)
        d.body.addWidget(KindBadge(r["kind"]))
        d.body.addWidget(KVGrid([(tr("col.date"), F.fmt_dt(r["created_at"])),
                                 (tr("col.user"), f"{r.get('user_name') or ''} ({r.get('user_id') or '–'})"),
                                 (tr("col.reason"), r.get("reason") or "–"),
                                 (tr("col.moderator"), r.get("moderator_name") or "–"),
                                 (tr("modpage.source"), r.get("source") or "–"),
                                 (tr("modpage.col.result"), r.get("result") or "ok"),
                                 (tr("modpage.details"), r.get("details") or "–"),
                                 (tr("modpage.group"), r.get("group_id") or "–")]))
        if r.get("user_id") and self.ctx.logged_in:
            b = Button(tr("members.moderate"), "gavel")
            b.clicked.connect(lambda: (d.accept(), self.ctx.open_moderation.emit(r["user_id"], r.get("user_name", ""))))
            d.buttons.insertWidget(0, b)
        d.add_button(tr("common.close"), "primary", "accept")
        d.exec()
