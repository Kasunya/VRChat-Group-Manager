"""Gruppeneinstellungen (PUT /groups/{id}). Felder laut UpdateGroupRequest der Spezifikation:
name, shortCode, description, rules, joinState, languages, links, iconId, bannerId.
"Regeln" sind ein echtes Gruppenfeld (``rules``), keine Ankündigung. ``privacy`` ist NICHT änderbar."""
from __future__ import annotations

from PySide6.QtWidgets import QComboBox, QFormLayout, QLineEdit, QPlainTextEdit, QWidget

from ...core import fields as F
from ...core.actions import ACTIONS, API, NA
from ...i18n import tr
from ..widgets import Button, ImageView, KindBadge, SectionCard, confirm, gate, hbox, label, scroll_wrap, vbox
from .base import Page

JOIN_STATES = ("open", "request", "invite", "closed")


class GroupSettingsPage(Page):
    key = "groupsettings"

    def __init__(self, ctx):
        super().__init__(ctx, tr("nav.groupsettings"), tr("gs.subtitle"))
        self.save_btn = Button(tr("common.save"), "save", "primary")
        self.reset_btn = Button(tr("gs.reset"), "refresh-cw")
        self.save_btn.clicked.connect(self.save)
        self.reset_btn.clicked.connect(self.fill)
        self.actions.addWidget(KindBadge(API, "PUT /groups/{id}"))
        self.actions.addWidget(self.reset_btn)
        self.actions.addWidget(self.save_btn)
        content = QWidget()
        lay = vbox(spacing=16)
        content.setLayout(lay)
        self.root.addWidget(scroll_wrap(content), 1)

        basics = SectionCard(tr("gs.basics"))
        form = QFormLayout()
        form.setSpacing(10)
        self.name = QLineEdit()
        self.name.setMaxLength(64)
        self.code = QLineEdit()
        self.code.setMaxLength(6)
        self.desc = QPlainTextEdit()
        self.desc.setFixedHeight(90)
        self.desc_count = label("", muted=True)
        self.desc.textChanged.connect(lambda: self.desc_count.setText(f"{len(self.desc.toPlainText())}/250"))
        self.join = QComboBox()
        for s in JOIN_STATES:
            self.join.addItem(tr("dash.join_state." + s), s)
        self.langs = QLineEdit()
        self.langs.setPlaceholderText("deu, eng")
        self.links = QPlainTextEdit()
        self.links.setFixedHeight(70)
        self.links.setPlaceholderText(tr("gs.links_ph"))
        form.addRow(tr("gs.name"), self.name)
        form.addRow(tr("gs.code"), self.code)
        form.addRow(tr("gs.description"), vbox(self.desc, self.desc_count, spacing=2))
        form.addRow(tr("gs.join_state"), self.join)
        form.addRow(tr("gs.languages"), self.langs)
        form.addRow(tr("gs.links"), self.links)
        basics.body.addLayout(form)
        lay.addWidget(basics)

        rules = SectionCard(tr("gs.rules"), API)
        rules.body.addWidget(label(tr("gs.rules_hint"), muted=True, wrap=True))
        self.rules = QPlainTextEdit()
        self.rules.setMinimumHeight(160)
        rules.body.addWidget(self.rules)
        lay.addWidget(rules)

        images = SectionCard(tr("gs.images"))
        self.icon_view = ImageView(72, circle=False, radius=14)
        self.banner_view = ImageView(10, 90, circle=False, expand=True)
        self.icon_id = QLineEdit()
        self.icon_id.setPlaceholderText("file_…")
        self.banner_id = QLineEdit()
        self.banner_id.setPlaceholderText("file_…")
        images.body.addLayout(hbox(self.icon_view, vbox(label(tr("gs.icon_id"), muted=True), self.icon_id), spacing=16))
        images.body.addWidget(self.banner_view)
        images.body.addLayout(vbox(label(tr("gs.banner_id"), muted=True), self.banner_id))
        upload = Button(ACTIONS["group_image_upload"].label, "upload")
        gate(upload, ctx.check("group_image_upload"))
        images.body.addLayout(hbox(upload, KindBadge(NA), "stretch"))
        images.body.addWidget(label(ACTIONS["group_image_upload"].description, muted=True, wrap=True))
        lay.addWidget(images)

        privacy = SectionCard(tr("gs.privacy"), NA)
        self.privacy = label("", wrap=True)
        privacy.body.addWidget(self.privacy)
        privacy.body.addWidget(label(ACTIONS["group_privacy"].description, muted=True, wrap=True))
        lay.addWidget(privacy)
        lay.addStretch(1)
        self.editors = (self.name, self.code, self.desc, self.join, self.langs, self.links, self.rules,
                        self.icon_id, self.banner_id)

    def on_group_changed(self) -> None:
        self.fill()

    def on_show(self, arg=None) -> None:
        self.fill()

    def refresh(self, silent: bool = True) -> None:
        self.fill()

    def fill(self) -> None:
        g = self.ctx.group
        self.mark_loaded()
        self.name.setText(g.get("name", ""))
        self.code.setText(g.get("shortCode", ""))
        self.desc.setPlainText(g.get("description", ""))
        self.join.setCurrentIndex(max(0, self.join.findData(g.get("joinState", "open"))))
        self.langs.setText(", ".join(F.as_list(g.get("languages"))))
        self.links.setPlainText("\n".join(F.as_list(g.get("links"))))
        self.rules.setPlainText(g.get("rules", "") or "")
        self.icon_id.setText(g.get("iconId", "") or "")
        self.banner_id.setText(g.get("bannerId", "") or "")
        self.icon_view.set_url(g.get("iconUrl", ""))
        self.banner_view.set_url(g.get("bannerUrl", ""))
        self.privacy.setText(tr("gs.privacy_value", value=g.get("privacy", "default")))
        chk = self.ctx.check("group_edit")
        gate(self.save_btn, chk)
        for w in self.editors:
            w.setEnabled(bool(chk))
            w.setToolTip("" if chk else chk.reason)

    def collect(self) -> dict:
        g = self.ctx.group
        new = {
            "name": self.name.text().strip(),
            "shortCode": self.code.text().strip(),
            "description": self.desc.toPlainText().strip(),
            "joinState": self.join.currentData(),
            "languages": [x.strip().lower() for x in self.langs.text().replace(";", ",").split(",") if x.strip()][:3],
            "links": [x.strip() for x in self.links.toPlainText().splitlines() if x.strip()][:3],
            "rules": self.rules.toPlainText(),
            "iconId": self.icon_id.text().strip() or None,
            "bannerId": self.banner_id.text().strip() or None,
        }
        old = {"name": g.get("name", ""), "shortCode": g.get("shortCode", ""), "description": g.get("description", ""),
               "joinState": g.get("joinState", "open"), "languages": F.as_list(g.get("languages")),
               "links": F.as_list(g.get("links")), "rules": g.get("rules", "") or "",
               "iconId": g.get("iconId") or None, "bannerId": g.get("bannerId") or None}
        return {k: v for k, v in new.items() if v != old.get(k)}

    def validate(self, changes: dict) -> str:
        if "name" in changes and not 3 <= len(changes["name"]) <= 64:
            return tr("gs.err_name")
        if "shortCode" in changes and not 3 <= len(changes["shortCode"]) <= 6:
            return tr("gs.err_code")
        if "description" in changes and len(changes["description"]) > 250:
            return tr("gs.err_desc")
        if any(len(x) != 3 for x in changes.get("languages", [])):
            return tr("gs.err_lang")
        for key in ("iconId", "bannerId"):
            if changes.get(key) and not str(changes[key]).startswith("file_"):
                return tr("gs.err_file")
        return ""

    def save(self) -> None:
        changes = self.collect()
        if not changes:
            self.ctx.toast(tr("gs.no_changes"), "info")
            return
        err = self.validate(changes)
        if err:
            self.ctx.toast(err, "warning")
            return
        if not confirm(self, tr("gs.save_title"), tr("gs.save_confirm", fields=", ".join(changes)), tr("common.save"),
                       danger=False, kind=API):
            return
        api, gid = self.ctx.api, self.ctx.group_id

        def done(group):
            if isinstance(group, dict) and group:
                self.ctx.group.update({k: v for k, v in group.items() if k != "roles"})
            else:
                self.ctx.group.update(changes)
            self.ctx.record("group_edit", "", F.group_name(self.ctx.group), source=tr("source.groupsettings"),
                            details=tr("details.group_changed", fields=", ".join(changes)))
            self.ctx.toast(tr("gs.saved"), "success")
            self.fill()
        self.ctx.run(lambda: api.groups.update(gid, changes), done, owner=self)
