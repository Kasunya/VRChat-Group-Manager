"""Ankündigung (Announcement) und Gruppen-Posts verwalten."""
from __future__ import annotations

from PySide6.QtWidgets import QCheckBox, QComboBox, QLineEdit, QPlainTextEdit

from ...core import fields as F
from ...core.actions import API
from ...i18n import tr
from ..tables import Col, RecordModel, Table
from ..widgets import Button, Dialog, KindBadge, SectionCard, confirm, gate, hbox, label
from .base import Page, StateView


class PostDialog(Dialog):
    def __init__(self, parent, ctx, post: dict | None, announcement: bool = False):
        title = tr("posts.announcement_new") if announcement else (tr("posts.edit") if post else tr("posts.new"))
        super().__init__(parent, title, 560)
        post = post or {}
        self.announcement = announcement
        self.body.addWidget(KindBadge(API))
        if announcement:
            self.body.addWidget(label(tr("posts.announcement_warning"), muted=True, wrap=True))
        self.title_edit = QLineEdit(post.get("title", ""))
        self.title_edit.setPlaceholderText(tr("posts.title"))
        self.text = QPlainTextEdit(post.get("text", ""))
        self.text.setPlaceholderText(tr("posts.text"))
        self.text.setMinimumHeight(160)
        self.body.addWidget(self.title_edit)
        self.body.addWidget(self.text)
        self.visibility = QComboBox()
        self.visibility.addItem(tr("posts.vis.group"), "group")
        self.visibility.addItem(tr("posts.vis.public"), "public")
        self.visibility.setCurrentIndex(max(0, self.visibility.findData(post.get("visibility", "group"))))
        self.notify = QCheckBox(tr("posts.notify"))
        self.roles: dict[str, QCheckBox] = {}
        if not announcement:
            self.body.addLayout(hbox(label(tr("posts.visibility"), muted=True), self.visibility, "stretch"))
            current = set(post.get("roleIds") or [])
            role_box = SectionCard(tr("posts.roles"))
            role_box.body.addWidget(label(tr("posts.roles_hint"), muted=True, wrap=True))
            for r in ctx.sorted_roles():
                cb = QCheckBox(r.get("name", r.get("id")))
                cb.setChecked(r.get("id") in current)
                self.roles[r["id"]] = cb
                role_box.body.addWidget(cb)
            self.body.addWidget(role_box)
        self.body.addWidget(self.notify)
        self.add_button(tr("common.cancel"))
        self.ok = self.add_button(tr("common.save"), "primary", "accept")
        self._validate()
        self.title_edit.textChanged.connect(self._validate)
        self.text.textChanged.connect(self._validate)

    def _validate(self):
        self.ok.setEnabled(bool(self.title_edit.text().strip() and self.text.toPlainText().strip()))

    def values(self) -> dict:
        v = {"title": self.title_edit.text().strip(), "text": self.text.toPlainText().strip(),
             "sendNotification": self.notify.isChecked()}
        if not self.announcement:
            v["visibility"] = self.visibility.currentData()
            roles = [rid for rid, cb in self.roles.items() if cb.isChecked()]
            if roles:
                v["roleIds"] = roles
        return v


class PostsPage(Page):
    key = "posts"
    interval_setting = "refresh_lists"

    def __init__(self, ctx):
        super().__init__(ctx, tr("nav.posts"), tr("posts.subtitle"))
        self.add_refresh_button()
        self.announcement: dict = {}
        ann = SectionCard(tr("posts.announcement"), API)
        self.ann_title = label("", h2=True)
        self.ann_text = label("", wrap=True, selectable=True)
        self.ann_meta = label("", muted=True)
        self.btn_ann_new = Button(tr("posts.announcement_new"), "megaphone", "primary")
        self.btn_ann_del = Button(tr("posts.announcement_delete"), "trash-2", "subtle-danger")
        self.btn_ann_new.clicked.connect(self.new_announcement)
        self.btn_ann_del.clicked.connect(self.delete_announcement)
        ann.body.addWidget(self.ann_title)
        ann.body.addWidget(self.ann_text)
        ann.body.addWidget(self.ann_meta)
        ann.body.addLayout(hbox("stretch", self.btn_ann_del, self.btn_ann_new))
        self.root.addWidget(ann)

        posts = SectionCard(tr("posts.posts"), API)
        self.btn_new = Button(tr("posts.new"), "plus", "primary")
        self.btn_edit = Button(tr("posts.edit"), "pencil")
        self.btn_del = Button(tr("posts.delete"), "trash-2", "subtle-danger")
        self.btn_new.clicked.connect(lambda: self.edit(None))
        self.btn_edit.clicked.connect(lambda: self.edit(self.table.current_row()))
        self.btn_del.clicked.connect(self.delete)
        posts.header.addWidget(self.btn_del)
        posts.header.addWidget(self.btn_edit)
        posts.header.addWidget(self.btn_new)
        self.model = RecordModel([
            Col(tr("posts.title"), lambda p: p.get("title", ""), 260),
            Col(tr("posts.visibility"), lambda p: tr("posts.vis." + str(p.get("visibility", "group"))), 120),
            Col(tr("col.date"), lambda p: F.fmt_dt(p.get("createdAt")), 140, sort=lambda p: p.get("createdAt") or ""),
            Col(tr("posts.text"), lambda p: (p.get("text") or "").replace("\n", " "), stretch=True,
                tooltip=lambda p: p.get("text", "")),
        ])
        self.table = Table(self.model)
        self.table.doubleClicked.connect(lambda _: self.edit(self.table.current_row()))
        self.table.selectionModel().selectionChanged.connect(self.update_buttons)
        self.state = StateView(self.table, empty_icon="megaphone")
        posts.body.addWidget(self.state, 1)
        self.root.addWidget(posts, 1)
        self.update_buttons()

    def on_group_changed(self) -> None:
        self.model.set_rows([])
        self.announcement = {}
        self.state.loading()
        self.update_buttons()

    def update_buttons(self) -> None:
        chk = self.ctx.check("announcement_manage")
        for b in (self.btn_ann_new, self.btn_ann_del, self.btn_new, self.btn_edit, self.btn_del):
            gate(b, chk)
        if chk:
            has = self.table.current_row() is not None
            self.btn_edit.setEnabled(has)
            self.btn_del.setEnabled(has)
            self.btn_ann_del.setEnabled(bool(self.announcement.get("title")))

    def refresh(self, silent: bool = True) -> None:
        if not self.ctx.api or not self.ctx.group_id:
            return
        self.loading = True
        api, gid = self.ctx.api, self.ctx.group_id

        def work():
            return api.groups.announcement(gid), api.groups.posts(gid)

        def done(res):
            self.mark_loaded()
            self.announcement, posts = res
            a = self.announcement or {}
            self.ann_title.setText(a.get("title") or tr("posts.no_announcement"))
            self.ann_text.setText(a.get("text") or "")
            self.ann_meta.setText(F.fmt_dt(a.get("createdAt")) if a.get("createdAt") else "")
            self.model.set_rows(posts or [])
            if posts:
                self.state.show_content()
            else:
                self.state.show_empty(tr("posts.empty"))
            self.update_buttons()

        def failed(exc):
            self.mark_loaded()
            if not self.model.rows:
                self.state.show_error(str(exc))
            return silent
        self.ctx.run(work, done, failed, owner=self, silent=silent)

    def _log(self, details: str) -> None:
        self.ctx.record("announcement_manage", "", "", source=tr("source.posts"), details=details, kind=API)

    def new_announcement(self) -> None:
        dlg = PostDialog(self, self.ctx, None, announcement=True)
        if not dlg.exec():
            return
        v = dlg.values()
        api, gid = self.ctx.api, self.ctx.group_id

        def done(_):
            self._log(tr("details.announcement_created", title=v["title"]))
            self.ctx.toast(tr("posts.saved"), "success")
            self.refresh(silent=True)
        self.ctx.run(lambda: api.groups.create_announcement(gid, v["title"], v["text"], v["sendNotification"]),
                     done, owner=self)

    def delete_announcement(self) -> None:
        if not confirm(self, tr("posts.announcement_delete"), tr("posts.announcement_delete_confirm"), kind=API):
            return
        api, gid = self.ctx.api, self.ctx.group_id

        def done(_):
            self._log(tr("details.announcement_deleted"))
            self.refresh(silent=True)
        self.ctx.run(lambda: api.groups.delete_announcement(gid), done, owner=self)

    def edit(self, post: dict | None) -> None:
        if not self.ctx.check("announcement_manage"):
            return
        dlg = PostDialog(self, self.ctx, post)
        if not dlg.exec():
            return
        v = dlg.values()
        api, gid = self.ctx.api, self.ctx.group_id
        pid = (post or {}).get("id")

        def work():
            return api.groups.update_post(gid, pid, v) if pid else api.groups.create_post(gid, v)

        def done(_):
            self._log(tr("details.post_edited" if pid else "details.post_created", title=v["title"]))
            self.ctx.toast(tr("posts.saved"), "success")
            self.refresh(silent=True)
        self.ctx.run(work, done, owner=self)

    def delete(self) -> None:
        p = self.table.current_row()
        if not p or not confirm(self, tr("posts.delete"), tr("posts.delete_confirm", title=p.get("title")), kind=API):
            return
        api, gid = self.ctx.api, self.ctx.group_id

        def done(_):
            self._log(tr("details.post_deleted", title=p.get("title", "")))
            self.refresh(silent=True)
        self.ctx.run(lambda: api.groups.delete_post(gid, p["id"]), done, owner=self)
