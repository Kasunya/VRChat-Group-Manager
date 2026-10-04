"""Gruppeneinstellungen (PUT /groups/{id}). Felder laut UpdateGroupRequest der Spezifikation:
name, shortCode, description, rules, joinState, languages, links, iconId, bannerId.
"Regeln" sind ein echtes Gruppenfeld (``rules``), keine Ankündigung. ``privacy`` ist NICHT änderbar.
Icon/Banner: Bild hochladen (POST /file/image) oder aus eigenen Bildern wählen (GET /files), übernommen beim Speichern."""
from __future__ import annotations

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRect, Qt
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QComboBox, QFileDialog, QFormLayout, QLineEdit, QPlainTextEdit, QWidget

from ...core import fields as F
from ...core.actions import ACTIONS, API, NA
from ...core.languages import LANGUAGES, language_name
from ...i18n import tr
from ..widgets import (Button, Card, Dialog, FlowLayout, IconButton, ImageView, KindBadge, SectionCard, confirm, gate,
                       hbox, label, scroll_wrap, vbox)
from .base import Page

JOIN_STATES = ("open", "request", "invite", "closed")
MAX_LINKS = 3
# Upload-Zweck laut ImagePurpose: Icon -> "icon", Banner -> "gallery" (für Gruppen nicht gesondert dokumentiert)
IMAGE_TAG = {"icon": "icon", "banner": "gallery"}


def image_png(path: str, square: bool, max_w: int) -> tuple[bytes, QImage] | None:
    """Bild laden, für Icons mittig quadratisch zuschneiden, verkleinern und als PNG kodieren."""
    img = QImage(path)
    if img.isNull():
        return None
    if square and img.width() != img.height():
        side = min(img.width(), img.height())
        img = img.copy(QRect((img.width() - side) // 2, (img.height() - side) // 2, side, side))
    if img.width() > max_w:
        img = img.scaledToWidth(max_w, Qt.SmoothTransformation)
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    return bytes(data), img


def file_image_url(f: dict) -> str:
    """Bild-URL der neuesten Version eines File-Objekts."""
    versions = [v for v in F.as_list(f.get("versions")) if isinstance(v, dict) and v.get("file")]
    if versions:
        last = max(versions, key=lambda v: v.get("version", 0))
        return F.get(last, "file.url") or f"https://api.vrchat.cloud/api/1/file/{f.get('id')}/{last.get('version')}/file"
    return ""


class LinkList(QWidget):
    """Bis zu drei Links, je Zeile mit Entfernen-Knopf, darunter „Link hinzufügen“."""

    def __init__(self):
        super().__init__()
        self.lay = vbox(spacing=6)
        self.setLayout(self.lay)
        self.rows: list[tuple[QWidget, QLineEdit]] = []
        self.add_btn = Button(tr("gs.add_link"), "plus")
        self.add_btn.clicked.connect(lambda: self.add("").setFocus())
        self.lay.addWidget(self.add_btn)

    def add(self, text: str) -> QLineEdit:
        row = QWidget()
        edit = QLineEdit(text)
        edit.setPlaceholderText("https://…")
        rm = IconButton("x", tr("gs.remove_link"), "subtle-danger")
        row.setLayout(hbox(edit, rm, spacing=6))
        rm.clicked.connect(lambda: self.remove(row))
        self.lay.insertWidget(len(self.rows), row)
        self.rows.append((row, edit))
        self._update()
        return edit

    def _drop(self, row: QWidget) -> None:
        self.lay.removeWidget(row)  # sofort aus dem Layout, nicht erst beim verzögerten Löschen
        row.setParent(None)
        row.deleteLater()

    def remove(self, row: QWidget) -> None:
        self.rows = [(r, e) for r, e in self.rows if r is not row]
        self._drop(row)
        self._update()

    def set_links(self, links: list[str]) -> None:
        for row, _ in self.rows:
            self._drop(row)
        self.rows = []
        for link in links[:MAX_LINKS]:
            self.add(link)
        self._update()

    def links(self) -> list[str]:
        return [e.text().strip() for _, e in self.rows if e.text().strip()][:MAX_LINKS]

    def _update(self) -> None:
        self.add_btn.setVisible(len(self.rows) < MAX_LINKS)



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
        self.pending: dict[str, str] = {}  # neue iconId/bannerId bis zum Speichern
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
        self.langs = [self._lang_box() for _ in range(3)]
        self.links = LinkList()
        form.addRow(tr("gs.name"), self.name)
        form.addRow(tr("gs.code"), self.code)
        form.addRow(tr("gs.description"), vbox(self.desc, self.desc_count, spacing=2))
        form.addRow(tr("gs.join_state"), self.join)
        form.addRow(tr("gs.languages"), vbox(*self.langs, spacing=6))
        form.addRow(tr("gs.links"), self.links)
        basics.body.addLayout(form)
        lay.addWidget(basics)

        rules = SectionCard(tr("gs.rules"), API)
        rules.body.addWidget(label(tr("gs.rules_hint"), muted=True, wrap=True))
        self.rules = QPlainTextEdit()
        self.rules.setMinimumHeight(160)
        rules.body.addWidget(self.rules)
        lay.addWidget(rules)

        images = SectionCard(tr("gs.images"), API)
        self.icon_view = ImageView(96, circle=False, radius=16)
        self.banner_view = ImageView(10, 140, circle=False, expand=True)
        self.image_buttons = []
        rows = []
        for kind in ("icon", "banner"):
            up = Button(tr(f"gs.upload_{kind}"), "upload")
            up.clicked.connect(lambda _=False, k=kind: self.upload(k))
            pick = Button(tr("gs.pick_existing"), "image")
            pick.clicked.connect(lambda _=False, k=kind: self.pick(k))
            self.image_buttons += [up, pick]
            rows.append(hbox(up, pick, "stretch"))
        self.icon_state = label("", muted=True, wrap=True)
        self.banner_state = label("", muted=True, wrap=True)
        images.body.addLayout(hbox(self.icon_view, vbox(label(tr("gs.icon"), section=True), rows[0], self.icon_state,
                                                        "stretch"), spacing=16))
        images.body.addWidget(label(tr("gs.banner"), section=True))
        images.body.addWidget(self.banner_view)
        images.body.addLayout(rows[1])
        images.body.addWidget(self.banner_state)
        images.body.addWidget(label(ACTIONS["group_image_upload"].description, muted=True, wrap=True))
        lay.addWidget(images)

        privacy = SectionCard(tr("gs.privacy"), NA)
        self.privacy = label("", wrap=True)
        privacy.body.addWidget(self.privacy)
        privacy.body.addWidget(label(ACTIONS["group_privacy"].description, muted=True, wrap=True))
        lay.addWidget(privacy)
        lay.addStretch(1)
        self.editors = (self.name, self.code, self.desc, self.join, *self.langs, self.links, self.rules)

    @staticmethod
    def _lang_box() -> QComboBox:
        box = QComboBox()
        box.addItem(tr("gs.lang_none"), "")
        for code, name in sorted(LANGUAGES.items(), key=lambda kv: kv[1].lower()):
            box.addItem(f"{name}  ({code})", code)
        return box

    def on_group_changed(self) -> None:
        self.fill()

    def on_show(self, arg=None) -> None:
        self.fill()

    def refresh(self, silent: bool = True) -> None:
        self.fill()

    def fill(self) -> None:
        g = self.ctx.group
        self.mark_loaded()
        self.pending = {}
        self.name.setText(g.get("name", ""))
        self.code.setText(g.get("shortCode", ""))
        self.desc.setPlainText(g.get("description", ""))
        self.join.setCurrentIndex(max(0, self.join.findData(g.get("joinState", "open"))))
        langs = F.as_list(g.get("languages"))
        for i, box in enumerate(self.langs):
            code = langs[i].lower() if i < len(langs) else ""
            if code and box.findData(code) < 0:
                box.addItem(language_name(code), code)  # unbekannter Code bleibt erhalten
            box.setCurrentIndex(max(0, box.findData(code)))
        self.links.set_links(F.as_list(g.get("links")))
        self.rules.setPlainText(g.get("rules", "") or "")
        self.icon_view.set_url(g.get("iconUrl", ""))
        self.banner_view.set_url(g.get("bannerUrl", ""))
        self.icon_state.setText("")
        self.banner_state.setText("")
        self.privacy.setText(tr("gs.privacy_value", value=g.get("privacy", "default")))
        chk = self.ctx.check("group_edit")
        gate(self.save_btn, chk)
        for w in self.editors:
            w.setEnabled(bool(chk))
            w.setToolTip("" if chk else chk.reason)
        img_chk = self.ctx.check("group_image_upload")
        for b in self.image_buttons:
            gate(b, img_chk)

    def collect(self) -> dict:
        g = self.ctx.group
        langs = []
        for box in self.langs:
            code = box.currentData()
            if code and code not in langs:
                langs.append(code)
        new = {
            "name": self.name.text().strip(),
            "shortCode": self.code.text().strip(),
            "description": self.desc.toPlainText().strip(),
            "joinState": self.join.currentData(),
            "languages": langs,
            "links": self.links.links(),
            "rules": self.rules.toPlainText(),
            "iconId": self.pending.get("icon") or g.get("iconId") or None,
            "bannerId": self.pending.get("banner") or g.get("bannerId") or None,
        }
        old = {"name": g.get("name", ""), "shortCode": g.get("shortCode", ""), "description": g.get("description", ""),
               "joinState": g.get("joinState", "open"), "languages": [x.lower() for x in F.as_list(g.get("languages"))],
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
        for key in ("iconId", "bannerId"):
            if changes.get(key) and not str(changes[key]).startswith("file_"):
                return tr("gs.err_file")
        return ""

    # ---------------------------------------------------------------- Icon / Banner
    def _set_pending(self, kind: str, file_id: str, img: QImage | None = None, url: str = "") -> None:
        self.pending[kind] = file_id
        view = self.icon_view if kind == "icon" else self.banner_view
        if img is not None:
            view.url = ""
            view._set_image(img, animate=True)
        elif url:
            view.set_url(url)
        (self.icon_state if kind == "icon" else self.banner_state).setText(tr("gs.image_pending"))

    def upload(self, kind: str) -> None:
        path, _ = QFileDialog.getOpenFileName(self, tr(f"gs.upload_{kind}"), "",
                                              tr("gs.image_filter") + " (*.png *.jpg *.jpeg *.webp *.bmp)")
        if not path:
            return
        res = image_png(path, square=kind == "icon", max_w=1024 if kind == "icon" else 2048)
        if res is None:
            self.ctx.toast(tr("gs.image_invalid"), "warning")
            return
        png, img = res
        state = self.icon_state if kind == "icon" else self.banner_state
        state.setText(tr("gs.uploading"))
        api, tag = self.ctx.api, IMAGE_TAG[kind]

        def done(f):
            fid = (f or {}).get("id", "")
            if not str(fid).startswith("file_"):
                state.setText(tr("gs.upload_failed"))
                return
            self._set_pending(kind, fid, img=img)
            self.ctx.toast(tr("gs.uploaded"), "success")

        def failed(exc):
            state.setText(tr("gs.upload_failed") + f" {exc}")
        self.ctx.run(lambda: api.files.upload_image(png, tag), done, failed, owner=self)

    def pick(self, kind: str) -> None:
        api, tag = self.ctx.api, IMAGE_TAG[kind]

        def done(files):
            files = [f for f in (files or []) if file_image_url(f)]
            d = Dialog(self, tr("gs.pick_title"), 640)
            if not files:
                d.body.addWidget(label(tr("gs.pick_empty"), muted=True, wrap=True))
            host = QWidget()
            flow = FlowLayout(spacing=10)
            host.setLayout(flow)
            for f in files:
                card = Card(hoverable=True, padding=6)
                view = ImageView(132 if kind == "banner" else 96, 74 if kind == "banner" else 96, circle=False, radius=8)
                view.set_url(file_image_url(f))
                card.lay.addWidget(view)
                card.clicked.connect(lambda f=f: (self._set_pending(kind, f["id"], url=file_image_url(f)), d.accept()))
                flow.addWidget(card)
            if files:
                scroll = scroll_wrap(host)
                scroll.setMinimumHeight(320)
                d.body.addWidget(scroll)
            d.add_button(tr("common.cancel"))
            d.exec()
        self.ctx.run(lambda: api.files.list(tag), done, owner=self)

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
