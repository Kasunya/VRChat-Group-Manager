"""Profil im VRCX-Stil: Banner, überlappender runder Avatar, Badges, Tabs Info / Gruppen / JSON.

Das Profil wird direkt als Roh-JSON über den eigenen Client geladen (GET /users/{id}); dadurch werden
Bio und Banner zuverlässig aus den Originalfeldern ``bio`` / ``profilePicOverride`` /
``currentAvatarImageUrl`` gelesen."""
from __future__ import annotations

from PySide6.QtCore import QAbstractListModel, QModelIndex, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QListView, QMenu, QStackedWidget, QStyle, QStyledItemDelegate, QWidget

from ...api import ApiError, NotFound
from ...core import fields as F
from ...core.actions import API, LOCAL
from ...i18n import tr
from ..images import images
from ..jsonview import JsonView
from ..theme import theme
from ..widgets import (Button, Card, Chip, FlowLayout, ImageView, KVGrid, SearchField, SectionCard, Segmented,
                       Skeleton, clear_layout, copy_text, hbox, label, rounded_pixmap, scroll_wrap, vbox)
from .base import Page

STATUS_TOKEN = {"join me": "info", "active": "success", "ask me": "warning", "busy": "danger"}
PLATFORMS = {"standalonewindows": "PC", "android": "Android / Quest", "ios": "iOS"}
LANGS = {"eng": "English", "deu": "Deutsch", "fra": "Français", "spa": "Español", "ita": "Italiano",
         "por": "Português", "nld": "Nederlands", "pol": "Polski", "rus": "Русский", "jpn": "日本語",
         "kor": "한국어", "zho": "中文", "tur": "Türkçe", "swe": "Svenska", "dan": "Dansk", "nor": "Norsk",
         "fin": "Suomi", "ces": "Čeština", "ukr": "Українська", "ase": "ASL", "gsg": "DGS"}


class GroupGridModel(QAbstractListModel):
    def __init__(self):
        super().__init__()
        self.rows: list[dict] = []
        self.all: list[dict] = []
        images().loaded.connect(lambda url, _: self._loaded(url))

    def set_rows(self, rows):
        self.beginResetModel()
        self.all = rows
        self.rows = rows
        self.endResetModel()

    def filter(self, q: str):
        q = q.lower().strip()
        self.beginResetModel()
        self.rows = [g for g in self.all if not q or q in F.group_name(g).lower()]
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):  # noqa: N802
        return len(self.rows)

    def data(self, index, role=Qt.DisplayRole):
        if role == Qt.UserRole:
            return self.rows[index.row()]
        if role == Qt.ToolTipRole:
            return F.group_name(self.rows[index.row()])
        return None

    def _loaded(self, url):
        for i, g in enumerate(self.rows):
            if g.get("iconUrl") == url:
                self.dataChanged.emit(self.index(i), self.index(i))


class GroupGridDelegate(QStyledItemDelegate):
    def sizeHint(self, opt, index):  # noqa: N802
        return QSize(240, 60)

    def paint(self, p: QPainter, opt, index):
        t = theme()
        g = index.data(Qt.UserRole)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        r = opt.rect.adjusted(4, 4, -4, -4)
        if opt.state & QStyle.State_MouseOver:
            p.setPen(Qt.NoPen)
            p.setBrush(t.c("hover"))
            p.drawRoundedRect(QRectF(r), 8, 8)
        img = images().get(g.get("iconUrl", ""))
        icon_r = QRect(r.x() + 6, r.y() + (r.height() - 40) // 2, 40, 40)
        if img is not None:
            p.drawPixmap(icon_r, rounded_pixmap(img, 40, 40, 8, dpr=2.0))
        else:
            p.setPen(Qt.NoPen)
            p.setBrush(t.c("panel_alt"))
            p.drawRoundedRect(QRectF(icon_r), 8, 8)
        p.setPen(t.c("text"))
        f = p.font()
        f.setBold(True)
        p.setFont(f)
        tx = icon_r.right() + 10
        p.drawText(QRect(tx, r.y() + 8, r.right() - tx, 20), Qt.AlignLeft | Qt.AlignVCenter,
                   p.fontMetrics().elidedText(F.group_name(g), Qt.ElideRight, r.right() - tx))
        f.setBold(False)
        p.setFont(f)
        p.setPen(t.c("text_muted"))
        extra = "  ★" if g.get("isRepresenting") else ""
        p.drawText(QRect(tx, r.y() + 28, r.right() - tx, 18), Qt.AlignLeft | Qt.AlignVCenter,
                   tr("groups.members", n=g.get("memberCount", "?")) + extra)
        p.restore()


class ProfilePage(Page):
    key = "profile"

    def __init__(self, ctx):
        super().__init__(ctx, "")
        self.uid = ""
        self.user: dict = {}
        self.groups: list | None = None
        self.member: dict | None = None
        self.title_label.hide()
        self.back = Button(tr("common.back"), "arrow-left")
        self.back.clicked.connect(lambda: self.ctx.navigate.emit("_back", None))
        self.btn_mod = Button(tr("members.moderate"), "gavel", "primary")
        self.btn_mod.clicked.connect(lambda: self.ctx.open_moderation.emit(self.uid, F.user_name(self.user)))
        self.btn_copy = Button(tr("common.copy_id"), "copy")
        self.btn_copy.clicked.connect(lambda: (copy_text(self.uid), self.ctx.toast(tr("common.copied"), "success")))
        self.btn_reload = Button(tr("common.refresh"), "refresh-cw")
        self.btn_reload.clicked.connect(lambda: self.load(self.uid))
        self.root.itemAt(0).layout().insertWidget(0, self.back)
        for b in (self.btn_reload, self.btn_copy, self.btn_mod):
            self.actions.addWidget(b)

        body = hbox(spacing=16)
        # ---- linke Spalte
        left = QWidget()
        left.setFixedWidth(360)
        self.left_lay = vbox(spacing=12)
        left.setLayout(self.left_lay)
        self.head = Card(padding=0)
        self.banner = ImageView(358, 150, circle=False, radius=theme().radius)
        self.avatar = ImageView(92, ring=4, placeholder="?")
        self.avatar.setParent(self.head)
        hb = vbox(spacing=4, margins=(16, 56, 16, 16))
        self.name = label("", h1=True)
        self.name.setWordWrap(True)
        self.name.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.pronouns = label("", muted=True)
        self.status = label("")
        self.chips = FlowLayout()
        chip_host = QWidget()
        chip_host.setLayout(self.chips)
        self.badges = FlowLayout(spacing=4)
        badge_host = QWidget()
        badge_host.setLayout(self.badges)
        for w in (self.name, self.pronouns, self.status, chip_host, badge_host):
            hb.addWidget(w)
        self.head.lay.setSpacing(0)
        self.head.lay.addWidget(self.banner)
        self.head.lay.addLayout(hb)
        self.left_lay.addWidget(self.head)
        self.avatar_card = SectionCard(tr("profile.avatar"))
        self.avatar_thumb = ImageView(64, circle=False, radius=8)
        self.avatar_info = label("", muted=True, wrap=True)
        self.avatar_card.body.addLayout(hbox(self.avatar_info, self.avatar_thumb, spacing=12))
        self.left_lay.addWidget(self.avatar_card)
        self.rep_card = SectionCard(tr("profile.represented"))
        self.rep_name = label("")
        self.rep_name.setStyleSheet("font-weight: 600;")
        self.rep_banner = ImageView(326, 80, circle=False, radius=8)
        self.rep_card.body.addWidget(self.rep_name)
        self.rep_card.body.addWidget(self.rep_banner)
        self.left_lay.addWidget(self.rep_card)
        self.left_lay.addStretch(1)
        left_scroll = scroll_wrap(left)
        left_scroll.setFixedWidth(372)
        body.addWidget(left_scroll)

        # ---- rechte Seite: Tabs
        right = vbox(spacing=12)
        self.tabs = Segmented([tr("profile.tab.info"), tr("profile.tab.groups"), tr("profile.tab.json")])
        right.addWidget(self.tabs)
        self.stack = QStackedWidget()
        self.tabs.changed.connect(self.stack.setCurrentIndex)
        right.addWidget(self.stack, 1)
        body.addLayout(right, 1)

        # Info
        info = QWidget()
        il = vbox(spacing=12)
        info.setLayout(il)
        self.bio_card = SectionCard(tr("profile.bio"))
        self.bio = label("", wrap=True, selectable=True)
        self.bio_links = vbox(spacing=4)
        self.bio_card.body.addWidget(self.bio)
        self.bio_card.body.addLayout(self.bio_links)
        self.note_card = SectionCard(tr("profile.note"))
        self.note = label("", wrap=True, selectable=True)
        self.note_card.body.addWidget(self.note)
        self.info_card = SectionCard(tr("profile.info"))
        self.info_kv = KVGrid()
        self.info_card.body.addWidget(self.info_kv)
        self.group_card = SectionCard(tr("profile.in_group"), API)
        self.group_kv = KVGrid()
        self.role_chips = FlowLayout()
        rch = QWidget()
        rch.setLayout(self.role_chips)
        self.btn_roles = Button(tr("profile.edit_roles"), "shield", small=True)
        self.btn_roles.clicked.connect(self.roles_menu)
        self.group_card.body.addWidget(self.group_kv)
        self.group_card.body.addWidget(rch)
        self.group_card.body.addLayout(hbox(self.btn_roles, "stretch"))
        self.local_card = SectionCard(tr("profile.local"), LOCAL)
        self.local_kv = KVGrid()
        self.local_card.body.addWidget(self.local_kv)
        cols = hbox(spacing=12)
        c1, c2 = vbox(self.bio_card, self.note_card, "stretch", spacing=12), vbox(self.info_card, self.group_card,
                                                                                 self.local_card, "stretch",
                                                                                 spacing=12)
        cols.addLayout(c1, 3)
        cols.addLayout(c2, 2)
        il.addLayout(cols)
        self.stack.addWidget(scroll_wrap(info))

        # Gruppen
        groups = QWidget()
        gl = vbox(spacing=8)
        groups.setLayout(gl)
        self.groups_total = label("", h2=True)
        self.groups_search = SearchField(tr("profile.groups_search"))
        self.groups_search.setMaximumWidth(260)
        gl.addLayout(hbox(self.groups_total, "stretch", self.groups_search))
        self.gmodel = GroupGridModel()
        self.glist = QListView()
        self.glist.setViewMode(QListView.IconMode)
        self.glist.setResizeMode(QListView.Adjust)
        self.glist.setMovement(QListView.Static)
        self.glist.setUniformItemSizes(True)
        self.glist.setGridSize(QSize(248, 66))
        self.glist.setMouseTracking(True)
        self.glist.setModel(self.gmodel)
        self.glist.setItemDelegate(GroupGridDelegate(self.glist))
        self.groups_search.textChanged.connect(self.gmodel.filter)
        gl.addWidget(self.glist, 1)
        self.stack.addWidget(groups)

        # JSON
        self.json = JsonView("profil")
        self.stack.addWidget(self.json)

        self.content = QWidget()
        self.content.setLayout(body)
        self.skeleton = Skeleton(lines=4, avatar=True, rows=3)
        self.root.addWidget(self.skeleton)
        self.root.addWidget(self.content, 1)
        ctx.members_changed.connect(self._render_group_section)
        ctx.case_added.connect(lambda e: e.get("user_id") == self.uid and self._render_local())

    def _place_avatar(self) -> None:
        self.avatar.move(16, 150 - 46)
        self.avatar.raise_()  # überlappt das Banner (wie VRCX)

    def resizeEvent(self, e):  # noqa: N802
        super().resizeEvent(e)
        self._place_avatar()

    def showEvent(self, e):  # noqa: N802
        super().showEvent(e)
        self._place_avatar()

    def on_show(self, arg=None) -> None:
        if arg:
            self.load(arg)

    # ---------------------------------------------------------------- Laden
    def load(self, uid: str) -> None:
        self.uid = uid
        self.content.hide()
        self.skeleton.show()
        api, gid = self.ctx.api, self.ctx.group_id

        def work():
            user = api.users.get(uid, cache_ttl=0)
            try:
                groups = api.users.groups(uid)
            except ApiError:
                groups = None  # Gruppen evtl. privat
            member = None
            if gid:
                try:
                    member = api.groups.member(gid, uid)
                except NotFound:
                    member = None
                except ApiError:
                    member = self.ctx.members.get(uid)
            return user, groups, member

        def done(res):
            self.user, self.groups, self.member = res
            self.ctx.db.cache_user(self.user)
            if self.member:
                self.ctx.members[uid] = {**self.ctx.members.get(uid, {}), **self.member}
            self.render()
            self.skeleton.hide()
            self.content.show()

        def failed(exc):
            self.skeleton.hide()
            self.ctx.navigate.emit("_back", None)
        self.ctx.run(work, done, failed, owner=self)

    # ---------------------------------------------------------------- Darstellung
    def render(self) -> None:
        u = self.user
        name = F.user_name(u)
        self.name.setText(name)
        self.avatar.set_placeholder(name)
        self.avatar.set_url(F.user_icon(u))
        self.banner.set_url(F.user_banner(u))
        pron = F.get(u, "pronouns")
        self.pronouns.setText(pron)
        self.pronouns.setVisible(bool(pron))
        status = F.user_status(u)
        token = STATUS_TOKEN.get(status, "text_muted")
        self.status.setText(f"●  {F.get(u, 'statusDescription') or status}")
        self.status.setStyleSheet(f"color: {theme().hex(token)};")
        clear_layout(self.chips)
        rank, _ = F.trust_rank(u)
        self.chips.addWidget(Chip(rank, "accent"))
        plat = PLATFORMS.get(str(F.get(u, "last_platform")).lower())
        if plat:
            self.chips.addWidget(Chip(plat, "info"))
        if F.get(u, "isFriend", default=False):
            self.chips.addWidget(Chip(tr("profile.friend"), "success"))
        if F.get(u, "ageVerified", default=False):
            self.chips.addWidget(Chip("18+", "warning"))
        for code in F.user_languages(u)[:4]:
            self.chips.addWidget(Chip(f"{LANGS.get(code, code.upper())}", "text"))
        clear_layout(self.badges)
        for b in [b for b in F.as_list(F.get(u, "badges", default=[])) if isinstance(b, dict)
                  and b.get("showcased", True)][:10]:
            iv = ImageView(32, circle=False, radius=6)
            iv.set_url(b.get("badgeImageUrl", ""))
            iv.setToolTip(f"{b.get('badgeName', '')}\n{b.get('badgeDescription', '')}".strip())
            self.badges.addWidget(iv)

        tags = [t.replace("author_tag_", "") for t in F.as_list(F.get(u, "currentAvatarTags", default=[]))][:6]
        clone = u.get("allowAvatarCopying")
        lines = [", ".join(tags) if tags else tr("profile.no_avatar_tags")]
        if clone is not None:
            lines.append(tr("profile.cloning", state=tr("common.on") if clone else tr("common.off")))
        self.avatar_info.setText("\n".join(lines))
        self.avatar_thumb.set_url(F.get(u, "currentAvatarThumbnailImageUrl"))

        rep = next((g for g in (self.groups or []) if g.get("isRepresenting")), None)
        self.rep_card.setVisible(bool(rep))
        if rep:
            self.rep_name.setText(f"{F.group_name(rep)}  ({rep.get('memberCount', 0)})")
            self.rep_banner.set_url(rep.get("bannerUrl", ""))

        bio = F.get(u, "bio")
        self.bio.setText(bio or tr("profile.no_bio"))
        self.bio.setProperty("muted", not bio)
        self.bio.style().unpolish(self.bio)
        self.bio.style().polish(self.bio)
        clear_layout(self.bio_links)
        for link in F.as_list(F.get(u, "bioLinks", default=[]))[:5]:
            lbl = label(f'<a href="{link}" style="color:{theme().hex("accent")}">{link}</a>')
            lbl.setOpenExternalLinks(True)
            self.bio_links.addWidget(lbl)
        note = F.get(u, "note")
        self.note.setText(note)
        self.note_card.setVisible(bool(note))

        loc = str(F.get(u, "location", default="")).lower()
        loc_text = (tr("loc.offline") if loc in ("", "offline") else tr("loc.private") if loc == "private"
                    else tr("loc.traveling") if loc == "traveling" else tr("loc.instance"))
        self.info_kv.set_rows([(tr("profile.last_activity"), F.fmt_dt(F.get(u, "last_activity"))),
                               (tr("profile.last_login"), F.fmt_dt(F.get(u, "last_login"))),
                               (tr("profile.date_joined"), F.fmt_dt(F.get(u, "date_joined"), False)),
                               (tr("profile.location"), loc_text)])
        self._render_group_section()
        self._render_local()

        gl = self.groups or []
        self.groups_total.setText(tr("profile.groups_total", n=len(gl)) if self.groups is not None
                                  else tr("profile.groups_hidden"))
        self.gmodel.set_rows(sorted(gl, key=lambda g: (not g.get("isRepresenting"), F.group_name(g).lower())))
        self.groups_search.clear()

        self.json.title = name
        self.json.set_sources({tr("json.src.raw"): u, tr("json.src.member"): self.member,
                               tr("json.src.groups"): self.groups})

    def _render_group_section(self) -> None:
        if not self.uid:
            return
        m = self.ctx.members.get(self.uid) or self.member
        clear_layout(self.role_chips)
        if m:
            self.group_kv.set_rows([(tr("profile.joined"), F.fmt_dt(m.get("joinedAt"))),
                                    (tr("col.user_id"), self.uid)])
            for name in self.ctx.role_names(F.member_role_ids(m)) or [tr("profile.no_roles")]:
                self.role_chips.addWidget(Chip(name, "accent"))
        else:
            self.group_kv.set_rows([(tr("profile.membership"), tr("mod.info.no_member")),
                                    (tr("col.user_id"), self.uid)])
        self.btn_roles.setEnabled(bool(m) and self.ctx.gctx.has("group-roles-assign"))
        if not self.btn_roles.isEnabled():
            self.btn_roles.setToolTip(self.ctx.check("role_assign").reason or tr("mod.info.no_member"))

    def _render_local(self) -> None:
        hist = self.ctx.modstore.history(self.uid)
        warns = sum(1 for h in hist if h["action"] == "WARN")
        last = hist[0] if hist else None
        self.local_kv.set_rows([(tr("profile.warnings"), str(warns)), (tr("profile.cases"), str(len(hist))),
                                (tr("profile.last_case"), f"{last['case_id']} · {last['action']}" if last else "–")])

    def roles_menu(self) -> None:
        m = self.ctx.members.get(self.uid) or self.member
        if not m:
            return
        menu = QMenu(self)
        current = set(F.member_role_ids(m))
        name = F.user_name(self.user)
        for r in self.ctx.sorted_roles():
            rid = r.get("id")
            has = rid in current
            key = "role_remove" if has else "role_assign"
            act = menu.addAction(("✓  " if has else "     ") + r.get("name", rid))
            chk = self.ctx.check(key, m, rid)
            act.setEnabled(bool(chk))
            act.setToolTip(chk.reason if not chk else "")
            act.triggered.connect(lambda _=False, k=key, role=rid: self.ctx.perform(
                k, self.uid, name, role_id=role, source=tr("source.profile"), owner=self,
                on_done=lambda ok: ok and self._render_group_section()))
        menu.setToolTipsVisible(True)
        menu.exec(self.btn_roles.mapToGlobal(self.btn_roles.rect().bottomLeft()))
