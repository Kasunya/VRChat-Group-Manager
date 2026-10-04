"""Gruppenübersicht (wie die Gruppenseite auf vrchat.com): Banner, Icon, Name, Online/Mitglieder/Kurzcode,
neueste Posts, nächstes Event, Sprachen, Links, Beschreibung und Regeln."""
from __future__ import annotations

from PySide6.QtCore import QUrl, Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QGridLayout, QPlainTextEdit, QWidget

from ...api import ApiError, NotFound
from ...core import fields as F
from ...core.actions import API
from ...core.languages import language_name
from ...i18n import tr
from ..widgets import (Button, Card, Chip, FlowLayout, IconButton, ImageView, SectionCard, clear_layout, copy_text,
                       hbox, label, scroll_wrap, vbox)
from .base import Page

MAX_POSTS = 5


class OverviewPage(Page):
    key = "overview"
    interval_setting = "refresh_dashboard"

    def __init__(self, ctx):
        super().__init__(ctx, tr("nav.overview"))
        self.add_refresh_button()
        content = QWidget()
        lay = vbox(spacing=16)
        content.setLayout(lay)
        self.root.addWidget(scroll_wrap(content), 1)

        # ---- Kopf: Banner, Icon, Name, Zahlen
        head = Card(padding=0)
        self.banner = ImageView(10, 200, circle=False, radius=12, expand=True)
        head.lay.addWidget(self.banner)
        self.icon = ImageView(112, placeholder="?", ring=4)
        self.name = label("", h1=True)
        self.online = Chip("", "success")
        self.members = Chip("", "info")
        self.code = label("", mono=True, selectable=True)
        copy = IconButton("copy", tr("common.copy"))
        copy.clicked.connect(lambda: (copy_text(self.code.text()), self.ctx.toast(tr("common.copied"), "success")))
        info = vbox(self.name, hbox(self.online, self.members, self.code, copy, "stretch", spacing=8), spacing=6)
        head.lay.addLayout(hbox(self.icon, info, "stretch", spacing=18, margins=(20, 0, 20, 16)))
        lay.addWidget(head)

        grid = QGridLayout()
        grid.setSpacing(16)
        # ---- Posts
        self.posts_card = SectionCard(tr("ov.posts"), API)
        self.posts_box = vbox(spacing=8)
        self.posts_card.body.addLayout(self.posts_box)
        more = Button(tr("ov.all_posts"), "megaphone", small=True)
        more.clicked.connect(lambda: self.ctx.navigate.emit("posts", None))
        self.posts_card.body.addLayout(hbox("stretch", more))
        # ---- nächstes Event
        self.event_card = SectionCard(tr("ov.next_event"), API)
        self.event_box = vbox(spacing=6)
        self.event_card.body.addLayout(self.event_box)
        self.event_card.body.addStretch(1)
        ev_btns = hbox("stretch", spacing=8)
        all_ev = Button(tr("ov.all_events"), "calendar", small=True)
        all_ev.clicked.connect(lambda: self.ctx.navigate.emit("events", None))
        self.create_ev = Button(tr("events.new"), "plus", "primary", small=True)
        self.create_ev.clicked.connect(lambda: self.ctx.navigate.emit("events", "create"))
        ev_btns.addWidget(all_ev)
        ev_btns.addWidget(self.create_ev)
        self.event_card.body.addLayout(ev_btns)
        # ---- Sprachen / Links
        self.lang_card = SectionCard(tr("ov.languages"))
        self.lang_flow = FlowLayout(spacing=8)
        lh = QWidget()
        lh.setLayout(self.lang_flow)
        self.lang_card.body.addWidget(lh)
        self.link_card = SectionCard(tr("ov.links"))
        self.link_box = vbox(spacing=6)
        self.link_card.body.addLayout(self.link_box)
        # ---- Beschreibung / Regeln
        self.about_card = SectionCard(tr("ov.about"))
        self.about = label("", wrap=True, selectable=True)
        self.about.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.about_card.body.addWidget(self.about)
        self.about_card.body.addStretch(1)
        self.rules_card = SectionCard(tr("ov.rules"))
        self.rules = QPlainTextEdit()
        self.rules.setReadOnly(True)
        self.rules.setMinimumHeight(220)
        self.rules_card.body.addWidget(self.rules)

        grid.addWidget(self.posts_card, 0, 0)
        grid.addWidget(self.event_card, 0, 1)
        grid.addWidget(self.lang_card, 1, 0)
        grid.addWidget(self.link_card, 1, 1)
        grid.addWidget(self.about_card, 2, 0)
        grid.addWidget(self.rules_card, 2, 1)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        lay.addLayout(grid)
        lay.addStretch(1)

    def on_group_changed(self) -> None:
        self.render_group()
        clear_layout(self.posts_box)
        clear_layout(self.event_box)

    # ---------------------------------------------------------------- Anzeige
    def render_group(self) -> None:
        g = self.ctx.group
        self.banner.set_url(g.get("bannerUrl", ""))
        self.icon.set_placeholder(F.group_name(g))
        self.icon.set_url(g.get("iconUrl", ""))
        self.name.setText(F.group_name(g))
        self.online.setText(f"●  {tr('ov.online', n=g.get('onlineMemberCount', '–'))}")
        self.members.setText(tr("ov.members", n=g.get("memberCount", "–")))
        code = g.get("shortCode", "")
        self.code.setText(f"{code}.{g['discriminator']}" if code and g.get("discriminator") else code)
        clear_layout(self.lang_flow)
        langs = F.as_list(g.get("languages"))
        for code in langs:
            self.lang_flow.addWidget(Chip(f"{code.upper()} · {language_name(code)}", "accent"))
        if not langs:
            self.lang_flow.addWidget(label(tr("ov.none"), muted=True))
        clear_layout(self.link_box)
        links = F.as_list(g.get("links"))
        for link in links:
            b = Button(link, "external-link")
            b.setToolTip(link)
            b.clicked.connect(lambda _=False, u=link: QDesktopServices.openUrl(QUrl(u)))
            self.link_box.addWidget(b)
        if not links:
            self.link_box.addWidget(label(tr("ov.none"), muted=True))
        self.about.setText(g.get("description", "") or tr("ov.none"))
        self.rules.setPlainText(g.get("rules", "") or tr("ov.none"))
        self.create_ev.setVisible(bool(self.ctx.check("event_manage")))

    def render_posts(self, posts: list) -> None:
        clear_layout(self.posts_box)
        for p in posts[:MAX_POSTS]:
            c = Card(padding=12, alt=True)
            c.lay.addWidget(label(p.get("title", ""), h2=False))
            c.lay.itemAt(0).widget().setStyleSheet("font-weight: 600;")
            c.lay.addWidget(label(F.fmt_dt(p.get("createdAt")), muted=True))
            text = (p.get("text") or "").strip()
            c.lay.addWidget(label(text[:280] + ("…" if len(text) > 280 else ""), wrap=True, selectable=True))
            self.posts_box.addWidget(c)
        if not posts:
            self.posts_box.addWidget(label(tr("ov.no_posts"), muted=True))

    def render_event(self, ev: dict) -> None:
        clear_layout(self.event_box)
        if not ev:
            self.event_box.addWidget(label(tr("ov.no_event"), muted=True))
            return
        if ev.get("imageUrl"):
            img = ImageView(10, 120, circle=False, radius=10, expand=True)
            img.set_url(ev["imageUrl"])
            self.event_box.addWidget(img)
        t = label(ev.get("title", ""), h2=True)
        self.event_box.addWidget(t)
        self.event_box.addWidget(label(f"{F.fmt_dt(ev.get('startsAt'))} – {F.fmt_dt(ev.get('endsAt'))}", muted=True))
        desc = (ev.get("description") or "").strip()
        if desc:
            self.event_box.addWidget(label(desc[:300], wrap=True))

    # ---------------------------------------------------------------- Laden
    def refresh(self, silent: bool = True) -> None:
        if not self.ctx.group_id or not self.ctx.api:
            return
        self.loading = True
        self.render_group()
        api, gid = self.ctx.api, self.ctx.group_id

        def work():
            out = {"group": None, "posts": [], "event": {}}
            try:
                out["group"] = api.groups.get(gid, include_roles=False, cache_ttl=0)
            except ApiError:
                pass
            try:
                out["posts"] = sorted(api.groups.posts(gid), key=lambda p: p.get("createdAt") or "", reverse=True)
            except ApiError:
                pass
            try:
                out["event"] = api.calendar.next(gid)
            except NotFound:
                out["event"] = {}
            except ApiError:
                pass
            return out

        def done(res):
            self.mark_loaded()
            if res["group"]:
                self.ctx.group.update({k: v for k, v in res["group"].items() if k != "roles"})
                self.render_group()
            self.render_posts(res["posts"])
            self.render_event(res["event"] if isinstance(res["event"], dict) and res["event"].get("id") else {})

        def failed(_exc):
            self.mark_loaded()
            return silent
        self.ctx.run(work, done, failed, owner=self, silent=silent)
