"""Massen-Ban: User-IDs, Profil-Links oder Usernamen zeilenweise → auflösen → Vorschau bestätigen → bannen
(mit Pause zwischen Requests und Protokoll)."""
from __future__ import annotations

import re

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QCheckBox, QLineEdit, QPlainTextEdit, QProgressBar, QSplitter, QWidget

from ...api import ApiError, NotFound
from ...core import fields as F
from ...core.actions import API, LOCAL
from ...i18n import tr
from ..tables import Col, RecordModel, Table
from ..widgets import Button, KindBadge, SectionCard, confirm, gate, hbox, label, vbox
from .base import Page

READY = ("ready", "member", "dry_ok")  # nach einem Testlauf bleiben die Einträge bereit
STATUS_TOKEN = {"dry_ok": "info", "ready": "success", "member": "accent", "banned": "text_muted", "notfound": "danger",
                "self": "warning", "denied": "warning", "done": "success", "error": "danger"}


class MassBanPage(Page):
    key = "massban"

    def __init__(self, ctx):
        super().__init__(ctx, tr("nav.massban"), tr("massban.subtitle"))
        self.running = False
        self.cancel = False
        self.kind_row(KindBadge(API, "POST /groups/{id}/bans"), KindBadge(LOCAL, tr("massban.badge_local")))
        split = QSplitter(Qt.Horizontal)
        self.root.addWidget(split, 1)

        left = QWidget()
        ll = vbox(spacing=8)
        left.setLayout(ll)
        inp = SectionCard(tr("massban.input"))
        inp.body.addWidget(label(tr("massban.input_hint"), muted=True, wrap=True))
        self.input = QPlainTextEdit()
        self.input.setPlaceholderText("usr_xxxxxxxx-xxxx-…\nhttps://vrchat.com/home/user/usr_…\nNutzer1, Nutzer2, Nutzer3")
        inp.body.addWidget(self.input, 1)
        self.btn_resolve = Button(tr("massban.resolve"), "search", "primary")
        self.btn_resolve.clicked.connect(self.resolve)
        inp.body.addLayout(hbox("stretch", self.btn_resolve))
        ll.addWidget(inp, 1)
        split.addWidget(left)

        right = QWidget()
        rl = vbox(spacing=8)
        right.setLayout(rl)
        prev = SectionCard(tr("massban.preview"))
        self.model = RecordModel([
            Col(tr("massban.col.input"), lambda r: r["input"], 160),
            Col(tr("col.name"), lambda r: r.get("name") or "–", 180, avatar=lambda r: r.get("icon", "")),
            Col(tr("col.user_id"), lambda r: r.get("uid") or "–", 290),
            Col(tr("massban.col.status"), lambda r: tr("massban.st." + r["status"]) + (f": {r['msg']}" if r.get("msg") else ""),
                stretch=True, color=lambda r: STATUS_TOKEN.get(r["status"], "text")),
        ])
        self.table = Table(self.model, multi=True)
        prev.body.addWidget(self.table, 1)
        self.reason = QLineEdit()
        self.reason.setPlaceholderText(tr("massban.reason"))
        prev.body.addWidget(self.reason)
        self.progress = QProgressBar()
        self.progress.setVisible(False)
        prev.body.addWidget(self.progress)
        self.summary = label("", muted=True)
        self.btn_remove = Button(tr("massban.remove"), "x")
        self.btn_remove.clicked.connect(self.remove_selected)
        self.btn_cancel = Button(tr("common.cancel"), "circle-x")
        self.btn_cancel.clicked.connect(self._cancel)
        self.btn_cancel.setVisible(False)
        self.dry_run = QCheckBox(tr("massban.dry_run"))
        self.dry_run.setToolTip(tr("massban.dry_run_tip"))
        self.dry_run.setChecked(True)  # sicherer Standard: erst prüfen, dann bannen
        self.dry_run.toggled.connect(self.update_buttons)
        self.btn_ban = Button(tr("massban.ban"), "ban", "danger")
        self.btn_ban.clicked.connect(self.ban)
        prev.body.addLayout(hbox(self.summary, "stretch", self.dry_run, self.btn_remove, self.btn_cancel,
                                 self.btn_ban))
        rl.addWidget(prev, 1)
        split.addWidget(right)
        split.setSizes([360, 760])
        self.update_buttons()

    def on_group_changed(self) -> None:
        self.model.set_rows([])
        self.update_buttons()

    def update_buttons(self) -> None:
        chk = self.ctx.check("group_ban")
        gate(self.btn_ban, chk)
        ready = [r for r in self.model.rows if r["status"] in READY]
        if chk:
            self.btn_ban.setEnabled(bool(ready) and not self.running)
            dry = self.dry_run.isChecked()
            self.btn_ban.setText(tr("massban.dry_run_n" if dry else "massban.ban_n", n=len(ready)))
            self.btn_ban.variant = "primary" if dry else "danger"
            self.btn_ban.icon_name = "search" if dry else "ban"
            self.btn_ban.update()
        self.btn_resolve.setEnabled(not self.running)
        self.summary.setText(tr("massban.summary", ready=len(ready), total=len(self.model.rows)))

    @staticmethod
    def parse_lines(text: str) -> list[str]:
        """Einträge zeilenweise und/oder durch Komma bzw. Semikolon getrennt ("Nutzer1, Nutzer2, Nutzer3")."""
        out, seen = [], set()
        for raw in text.splitlines():
            if raw.strip().startswith("#"):
                continue
            for line in re.split(r"[,;]", raw):
                line = line.strip()
                if not line:
                    continue
                m = re.search(r"usr_[0-9A-Za-z-]{8,40}", line)
                key = m.group(0) if m else line
                if key.lower() not in seen:
                    seen.add(key.lower())
                    out.append(line)
        return out

    def resolve(self) -> None:
        lines = self.parse_lines(self.input.toPlainText())
        if not lines:
            self.ctx.toast(tr("massban.no_input"), "warning")
            return
        rows = [{"input": l, "status": "pending", "uid": "", "name": ""} for l in lines]
        self.model.set_rows(rows)
        self.running = True
        self.update_buttons()
        self.progress.setVisible(True)
        self.progress.setMaximum(len(rows))
        self.progress.setValue(0)
        api, gid, me = self.ctx.api, self.ctx.group_id, self.ctx.me.get("id")
        members = self.ctx.members

        def work(progress):
            try:
                banned = {F.member_user_id(b) for b in api.groups.bans(gid)}
            except ApiError:
                banned = set()
            for i, row in enumerate(rows):
                try:
                    u = api.resolve_user(row["input"])
                    row.update(uid=F.user_id(u), name=F.user_name(u), icon=F.user_icon(u))
                    if row["uid"] == me:
                        row["status"] = "self"
                    elif row["uid"] in banned:
                        row["status"] = "banned"
                    else:
                        row["status"] = "member" if row["uid"] in members else "ready"
                except NotFound:
                    row["status"] = "notfound"
                except ApiError as exc:
                    row.update(status="error", msg=str(exc))
                progress(i + 1)
            return rows

        def done(rows):
            self.running = False
            self.progress.setVisible(False)
            for r in rows:
                if r["status"] in READY:
                    chk = self.ctx.check("group_ban", self.ctx.member_or_stub(r["uid"]))
                    if not chk:
                        r.update(status="denied", msg=chk.reason)
            self.model.set_rows(rows)
            self.update_buttons()

        def failed(exc):
            self.running = False
            self.progress.setVisible(False)
            self.update_buttons()
        self.ctx.run(work, done, failed, owner=self, progress=lambda v: (self.progress.setValue(v),
                                                                          self.model.refresh()))

    def remove_selected(self) -> None:
        sel = self.table.selected_rows()
        if sel:
            ids = {id(r) for r in sel}
            self.model.remove_where(lambda r: id(r) in ids)
            self.update_buttons()

    def _cancel(self) -> None:
        self.cancel = True

    def run_dry(self, ready: list[dict]) -> None:
        """Testlauf: prüft jeden User wie beim echten Ban, sendet aber nichts an VRChat und speichert nichts."""
        ok = 0
        for r in ready:
            chk = self.ctx.check("group_ban", self.ctx.member_or_stub(r["uid"]))
            if chk:
                r.update(status="dry_ok", msg="")
                ok += 1
            else:
                r.update(status="denied", msg=chk.reason)
        self.model.refresh()
        self.update_buttons()
        self.ctx.toast(tr("massban.dry_done", ok=ok, total=len(ready)), "info")

    def ban(self) -> None:
        ready = [r for r in self.model.rows if r["status"] in READY]
        if not ready:
            return
        if self.dry_run.isChecked():
            self.run_dry(ready)
            return
        names = "\n".join(f"• {r['name']} ({r['uid']})" for r in ready[:15])
        if len(ready) > 15:
            names += "\n" + tr("massban.and_more", n=len(ready) - 15)
        if not confirm(self, tr("massban.ban"), tr("massban.confirm", n=len(ready), group=F.group_name(self.ctx.group))
                       + "\n\n" + names, tr("massban.ban_n", n=len(ready)), kind=API):
            return
        self.running = True
        self.cancel = False
        self.btn_cancel.setVisible(True)
        self.progress.setVisible(True)
        self.progress.setMaximum(len(ready))
        self.progress.setValue(0)
        self.update_buttons()
        reason = self.reason.text().strip()
        delay = int(float(self.ctx.settings.get("mass_ban_delay")) * 1000)
        queue = list(ready)

        def step():
            if not queue or self.cancel:
                self.running = False
                self.btn_cancel.setVisible(False)
                self.progress.setVisible(False)
                ok = sum(1 for r in ready if r["status"] == "done")
                self.ctx.toast(tr("bulk.done", ok=ok, total=len(ready)), "success" if ok == len(ready) else "warning")
                self.update_buttons()
                return
            row = queue.pop(0)

            def done(ok):
                row["status"] = "done" if ok else "error"
                if ok and reason:
                    self.ctx.db.set_ban_note(self.ctx.group_id, row["uid"], row["name"], reason)
                self.progress.setValue(self.progress.value() + 1)
                self.model.refresh()
                QTimer.singleShot(delay if queue else 0, step)
            self.ctx.perform("group_ban", row["uid"], row["name"], reason=reason, source=tr("source.massban"),
                             on_done=done, owner=self, quiet=True)
        step()
