"""Moderationspanel – aus jeder Ansicht erreichbar (Mitglieder, Profil, Instanz, Bans …).

Bereiche strikt getrennt:
  LOKAL       Warnen, Notiz                         (nur in diesem Tool)
  GRUPPE      Kick, Ban, Unban, Profil/Rollen        (VRChat API, Gruppenrechte)
  PERSÖNLICH  Block/Unblock/Mute/Unmute              (VRChat API, NUR eigener Account)
  INSTANZ     Kick                                   (⚠ NICHT VERFÜGBAR)
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QPlainTextEdit, QWidget

from ..api import ApiError, NotFound
from ..core import fields as F
from ..core.actions import ACTIONS, API, LOCAL, NA
from ..core.location import parse_location
from ..i18n import tr
from .tables import Col, RecordModel, Table
from .widgets import (Button, Chip, FlowLayout, ImageView, KVGrid, SectionCard, confirm, copy_text, gate, hbox,
                      embed, kind_label, label, paint_embedded, scroll_wrap, vbox)

VARIANT = {"group_ban": "danger", "group_kick": "warning", "block": "subtle-danger"}


class ModerationPanel(QDialog):
    def __init__(self, ctx, user_id: str, name: str, source: str, parent=None):
        super().__init__(parent)
        embed(self, parent, side=True)  # Seitenleiste im Hauptfenster statt eigenem Fenster
        self.ctx, self.uid, self.name, self.source = ctx, user_id, name or user_id, source
        self.setWindowTitle(tr("mod.title", name=self.name))
        self.setMinimumWidth(640)
        self.resize(640, 820)
        self.buttons: dict[str, Button] = {}
        outer = vbox(margins=(0, 0, 0, 0))
        self.setLayout(outer)
        content = QWidget()
        self.lay = vbox(spacing=12, margins=(20, 20, 20, 20))
        content.setLayout(self.lay)
        outer.addWidget(scroll_wrap(content))

        # ---- Kopf
        self.avatar = ImageView(64, placeholder=self.name)
        title = label(self.name, h1=True)
        title.setTextInteractionFlags(Qt.TextSelectableByMouse)
        uid_row = hbox(label(user_id, muted=True, mono=True, selectable=True), spacing=6)
        cp = Button(tr("common.copy_id"), "copy", small=True)
        cp.clicked.connect(lambda: (copy_text(user_id), self.ctx.toast(tr("common.copied"), "success")))
        uid_row.addWidget(cp)
        uid_row.addStretch(1)
        self.chips = FlowLayout()
        chip_host = QWidget()
        chip_host.setLayout(self.chips)
        self.lay.addLayout(hbox(self.avatar, vbox(title, uid_row, chip_host, spacing=4), spacing=16))
        self.info = KVGrid([(tr("mod.info.status"), tr("common.loading"))])
        info_card = SectionCard(tr("mod.info"))
        info_card.body.addWidget(self.info)
        self.lay.addWidget(info_card)

        # ---- Grund (gemeinsam)
        self.reason = QPlainTextEdit()
        self.reason.setPlaceholderText(tr("mod.reason_placeholder"))
        self.reason.setFixedHeight(64)
        rc = SectionCard(tr("mod.reason"), LOCAL)
        rc.body.addWidget(label(tr("mod.reason_hint"), muted=True, wrap=True))
        rc.body.addWidget(self.reason)
        self.lay.addWidget(rc)

        # ---- Bereiche
        self.lay.addWidget(self.section(tr("mod.sec.local"), LOCAL, ["warn", "note"]))
        g = self.section(tr("mod.sec.group", group=F.group_name(ctx.group) if ctx.group else "–"), API,
                         ["group_kick", "group_ban", "group_unban"])
        prof = Button(tr("mod.open_profile"), "user")
        prof.clicked.connect(self.open_profile)
        web = Button(tr("mod.open_website"), "globe")
        web.setToolTip(f"https://vrchat.com/home/user/{user_id}")
        web.clicked.connect(self.open_website)
        g.body.addLayout(hbox(prof, web, "stretch"))
        self.lay.addWidget(g)
        self.lay.addWidget(self.section(tr("mod.sec.personal"), API, ["block", "unblock", "mute", "unmute"],
                                        hint=tr("mod.personal_hint")))
        na = SectionCard(tr("mod.sec.instance"), NA)
        btn = Button(ACTIONS["instance_kick"].label, "user-x")
        gate(btn, ctx.check("instance_kick"))
        na.body.addLayout(hbox(btn, "stretch"))
        na.body.addWidget(label(ACTIONS["instance_kick"].description, muted=True, wrap=True))
        self.lay.addWidget(na)

        # ---- Historie
        hist = SectionCard(tr("mod.history"), LOCAL)
        self.hist_model = RecordModel([
            Col(tr("col.case"), lambda r: r["case_id"], 80),
            Col(tr("col.date"), lambda r: F.fmt_dt(r["created_at"]), 130, sort=lambda r: r["created_at"]),
            Col(tr("col.action"), lambda r: r["action"], 120),
            Col(tr("col.kind"), lambda r: kind_label(r["kind"]), 100,
                color=lambda r: "success" if r["kind"] == LOCAL else "info"),
            Col(tr("col.reason"), lambda r: r.get("reason") or "–", stretch=True,
                tooltip=lambda r: f"{r.get('reason') or ''}\n{tr('col.moderator')}: {r.get('moderator_name')}"),
        ])
        self.hist = Table(self.hist_model)
        self.hist.setMinimumHeight(220)
        hist.body.addWidget(self.hist)
        self.lay.addWidget(hist)
        close = Button(tr("common.close"), "", "secondary")
        close.clicked.connect(self.accept)
        self.lay.addLayout(hbox("stretch", close))

        # Breite der Seitenleiste nach dem Inhalt (Buttonreihen umbrechen nicht)
        self.setMinimumWidth(max(640, content.minimumSizeHint().width() + 16))
        self.refresh_history()
        self.update_gates()
        ctx.case_added.connect(self._case_added)
        ctx.members_changed.connect(self.update_gates)
        self.load_info()

    def paintEvent(self, e):  # noqa: N802
        if self.isWindow():
            super().paintEvent(e)
        else:
            paint_embedded(self, side=True)

    # ---------------------------------------------------------------- Aufbau
    def section(self, title: str, kind: str, keys: list[str], hint: str = "") -> SectionCard:
        card = SectionCard(title, kind)
        if hint:
            card.body.addWidget(label(hint, muted=True, wrap=True))
        row = hbox(spacing=8)
        for k in keys:
            a = ACTIONS[k]
            b = Button(a.label, "", VARIANT.get(k, "secondary"))
            b.setToolTip(a.description)
            b.clicked.connect(lambda _=False, key=k: self.do(key))
            self.buttons[k] = b
            row.addWidget(b)
        row.addStretch(1)
        card.body.addLayout(row)
        return card

    def update_gates(self) -> None:
        target = self.ctx.member_or_stub(self.uid)
        for k, b in self.buttons.items():
            chk = self.ctx.check(k, target if ACTIONS[k].targets_member else None)
            gate(b, chk)
            if chk:
                b.setToolTip(ACTIONS[k].description)

    def _case_added(self, entry: dict) -> None:
        if entry.get("user_id") == self.uid:
            self.refresh_history()

    def refresh_history(self) -> None:
        self.hist_model.set_rows(self.ctx.modstore.history(self.uid))

    # ---------------------------------------------------------------- Aktionen
    def do(self, key: str) -> None:
        a = ACTIONS[key]
        reason = self.reason.toPlainText().strip()
        if a.needs_reason and a.kind == LOCAL and not reason:
            self.ctx.toast(tr("mod.need_text"), "warning")
            self.reason.setFocus()
            return
        if a.destructive and not confirm(self, a.label, tr("mod.confirm", label=a.label, name=self.name) +
                                         "\n\n" + a.description, a.label, kind=a.kind):
            return
        btn = self.buttons[key]
        btn.setEnabled(False)

        def done(ok: bool):
            self.update_gates()
            if ok and a.kind == LOCAL:
                self.reason.clear()
            if ok:
                self.load_info()
        self.ctx.perform(key, self.uid, self.name, reason=reason, source=self.source, on_done=done, owner=self)

    def open_website(self) -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        QDesktopServices.openUrl(QUrl(f"https://vrchat.com/home/user/{self.uid}"))

    def open_profile(self) -> None:
        self.accept()
        self.ctx.open_profile.emit(self.uid)

    # ---------------------------------------------------------------- Infos (async)
    def load_info(self) -> None:
        api, gid, uid = self.ctx.api, self.ctx.group_id, self.uid
        snap = self.ctx.watcher.snapshot()

        def work():
            out = {"user": None, "member": None, "member_err": "", "mods": set(), "user_err": ""}
            try:
                out["user"] = api.users.get(uid)
                self.ctx.db.cache_user(out["user"])
            except ApiError as exc:
                out["user_err"] = str(exc)
            if gid:
                try:
                    out["member"] = api.groups.member(gid, uid, cache_ttl=0)
                except NotFound:
                    out["member_err"] = tr("mod.info.no_member")
                except ApiError as exc:
                    out["member_err"] = str(exc)
            try:
                out["mods"] = {m.get("type") for m in api.playermod.list() if m.get("targetUserId") == uid}
            except ApiError:
                pass
            return out

        def done(res):
            u = res["user"] or {}
            if u:
                self.avatar.set_url(F.user_icon(u))
            rank, _ = F.trust_rank(u)
            for i in reversed(range(self.chips.count())):
                w = self.chips.takeAt(i).widget()
                if w:
                    w.deleteLater()
            self.chips.addWidget(Chip(rank, "accent"))
            for t in sorted(res["mods"] - {None}):
                self.chips.addWidget(Chip(tr("mod.state." + t) if t in ("block", "mute", "hideAvatar") else t,
                                          "danger"))
            rows = []
            if u:
                rows.append((tr("mod.info.status"), f"{u.get('status', '?')}  {u.get('statusDescription') or ''}"))
                rows.append((tr("mod.info.platform"), u.get("last_platform") or "–"))
            elif res["user_err"]:
                rows.append((tr("mod.info.user"), res["user_err"]))
            loc = parse_location(snap["location"])
            if loc["valid"] and any(p.get("uid") == uid for p in snap["players"]):
                rows.append((tr("mod.info.instance"), f"{snap['world_name'] or loc['world_id']} #{loc['name']} "
                                                      f"({tr('mod.info.with_you')})"))
            m = res["member"]
            if m:
                self.ctx.members[uid] = {**self.ctx.members.get(uid, {}), **m}
                roles = ", ".join(self.ctx.role_names(F.member_role_ids(m))) or tr("common.none")
                rows.append((tr("mod.info.group"), tr("mod.info.member_roles", roles=roles)))
                rows.append((tr("mod.info.joined"), F.fmt_dt(m.get("joinedAt"))))
            elif res["member_err"]:
                rows.append((tr("mod.info.group"), res["member_err"]))
            warns = self.ctx.modstore.count_for_user(uid, "WARN")
            rows.append((tr("mod.info.warnings"), str(warns)))
            self.info.set_rows(rows)
            self.update_gates()
        self.ctx.run(work, done, owner=self, silent=True)
