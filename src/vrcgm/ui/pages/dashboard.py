"""Dashboard: Kacheln (Mitglieder, Online, Instanzen, Bans, Beitrittsanfragen) mit Sprung in die Bereiche."""
from __future__ import annotations

from PySide6.QtWidgets import QGridLayout, QWidget

from ...api import ApiError
from ...core import fields as F
from ...core.location import parse_location
from ...i18n import tr
from ..icons import pixmap
from ..tables import Col, RecordModel, Table
from ..theme import theme
from ..widgets import Card, Chip, ImageView, SectionCard, Skeleton, hbox, label, scroll_wrap, vbox
from .base import Page

TILES = [("members", "users", "dash.members", "info"),
         ("online", "activity", "dash.online", "success"),
         ("instances", "globe", "dash.instances", "accent"),
         ("bans", "ban", "dash.bans", "danger"),
         ("requests", "inbox", "dash.requests", "warning")]
TARGET = {"members": "members", "online": "members", "instances": "instances", "bans": "bans",
          "requests": "requests"}


class Tile(Card):
    def __init__(self, icon_name: str, title: str, token: str):
        super().__init__(hoverable=True, padding=16)
        self.icon_name, self.token = icon_name, token
        self.setMinimumHeight(112)
        self.icon = label("")
        self.value = label("–", h1=True)
        self.title = label(title, muted=True)
        self.skel = Skeleton(lines=1, line_height=22)
        self.skel.setFixedHeight(36)
        self.lay.addLayout(hbox(self.title, "stretch", self.icon))
        self.lay.addWidget(self.value)
        self.lay.addWidget(self.skel)
        self.value.hide()
        theme().changed.connect(self._icon)
        self._icon()

    def _icon(self):
        self.icon.setPixmap(pixmap(self.icon_name, theme().hex(self.token), 22))

    def set_value(self, text: str, tooltip: str = "") -> None:
        self.skel.hide()
        self.value.show()
        self.value.setText(text)
        self.setToolTip(tooltip)

    def set_loading(self) -> None:
        self.value.hide()
        self.skel.show()


class DashboardPage(Page):
    key = "dashboard"
    interval_setting = "refresh_dashboard"

    def __init__(self, ctx):
        super().__init__(ctx, tr("nav.dashboard"))
        self.add_refresh_button()
        content = QWidget()
        lay = vbox(spacing=16)
        content.setLayout(lay)
        self.root.addWidget(scroll_wrap(content), 1)

        # Kopf mit Banner
        self.head = Card(padding=0)
        self.banner = ImageView(10, 140, circle=False, expand=True)
        self.icon = ImageView(72, circle=False, radius=14, ring=0)
        self.gname = label("", h1=True)
        self.gsub = label("", muted=True)
        self.gchips = hbox(spacing=6)
        head_row = hbox(self.icon, vbox(self.gname, self.gsub, self.gchips, spacing=4), "stretch",
                        spacing=16, margins=(16, 12, 16, 16))
        self.head.lay.setSpacing(0)
        self.head.lay.addWidget(self.banner)
        self.head.lay.addLayout(head_row)
        lay.addWidget(self.head)

        grid = QGridLayout()
        grid.setSpacing(12)
        self.tiles: dict[str, Tile] = {}
        for i, (key, ic, title, token) in enumerate(TILES):
            t = Tile(ic, tr(title), token)
            t.clicked.connect(lambda k=key: self.ctx.navigate.emit(TARGET[k], None))
            self.tiles[key] = t
            grid.addWidget(t, 0, i)
        lay.addLayout(grid)

        row = hbox(spacing=16)
        self.inst_card = SectionCard(tr("dash.current_instance"), "LOCAL")
        self.inst_text = label("", wrap=True)
        self.inst_card.body.addWidget(self.inst_text)
        self.inst_card.body.addStretch(1)
        row.addWidget(self.inst_card, 1)
        self.recent_card = SectionCard(tr("dash.recent_cases"), "LOCAL")
        self.recent_model = RecordModel([
            Col(tr("col.case"), lambda r: r["case_id"], 80),
            Col(tr("col.action"), lambda r: r["action"], 120),
            Col(tr("col.user"), lambda r: r.get("user_name") or r.get("user_id"), stretch=True),
            Col(tr("col.date"), lambda r: F.fmt_dt(r["created_at"]), 130),
        ])
        self.recent = Table(self.recent_model)
        self.recent.setFixedHeight(5 * 44 + 40)
        self.recent.doubleClicked.connect(lambda _: self.ctx.navigate.emit("moderation", None))
        self.recent_card.body.addWidget(self.recent)
        row.addWidget(self.recent_card, 2)
        lay.addLayout(row)
        lay.addStretch(1)
        ctx.case_added.connect(lambda _: self._recent())

    def on_group_changed(self) -> None:
        g = self.ctx.group
        self.banner.set_url(g.get("bannerUrl", ""))
        self.icon.set_placeholder(F.group_name(g))
        self.icon.set_url(g.get("iconUrl", ""))
        self.gname.setText(F.group_name(g))
        self.gsub.setText(f"{F.group_code(g)}  ·  {self.ctx.group_id}")
        while self.gchips.count():
            w = self.gchips.takeAt(0).widget()
            if w:
                w.deleteLater()
        roles = self.ctx.role_names(self.ctx.gctx.my_role_ids)
        self.gchips.addWidget(Chip(tr("dash.your_roles", roles=", ".join(roles) or tr("common.none")), "accent"))
        if self.ctx.gctx.owner_id == self.ctx.me.get("id"):
            self.gchips.addWidget(Chip(tr("dash.owner"), "warning"))
        self.gchips.addWidget(Chip(tr("dash.join_state." + str(g.get("joinState", "open"))), "text_muted"))
        self.gchips.addStretch(1)
        for t in self.tiles.values():
            t.set_loading()

    def on_show(self, arg=None) -> None:
        super().on_show(arg)
        self._instance()
        self._recent()

    def _recent(self) -> None:
        self.recent_model.set_rows(self.ctx.modstore.search(group_id=self.ctx.group_id, limit=5))

    def _instance(self) -> None:
        snap = self.ctx.watcher.snapshot()
        loc = parse_location(snap["location"])
        if not loc["valid"]:
            self.inst_text.setText(tr("dash.no_instance"))
            return
        ours = loc["group_id"] and loc["group_id"] == self.ctx.group_id
        self.inst_text.setText(tr("dash.instance_text", world=snap["world_name"] or loc["world_id"],
                                  name=loc["name"], type=loc["type"], n=len(snap["players"]))
                               + ("\n" + tr("dash.our_group") if ours else ""))

    def refresh(self, silent: bool = True) -> None:
        if not self.ctx.api or not self.ctx.group_id:
            return
        self.loading = True
        api, gid, g = self.ctx.api, self.ctx.group_id, self.ctx.gctx
        can_bans, can_req = g.has("group-bans-manage"), g.has("group-members-manage")

        def work():
            out = {"group": api.groups.get(gid, include_roles=False, cache_ttl=0)}
            try:
                out["instances"] = len(api.groups.instances(gid))
            except ApiError:
                out["instances"] = None
            if can_bans:
                try:
                    out["bans"] = len(api.groups.bans(gid, limit=1000))
                except ApiError:
                    out["bans"] = None
            if can_req:
                try:
                    out["requests"] = len(api.groups.requests(gid, limit=1000))
                except ApiError:
                    out["requests"] = None
            return out

        def done(res):
            self.mark_loaded()
            grp = res["group"]
            self.ctx.group.update({k: v for k, v in grp.items() if k != "roles"})
            self.tiles["members"].set_value(str(grp.get("memberCount", "–")))
            self.tiles["online"].set_value(str(grp.get("onlineMemberCount", "–")))
            inst = res.get("instances")
            self.tiles["instances"].set_value("–" if inst is None else str(inst))
            for key, allowed, perm in (("bans", can_bans, "group-bans-manage"),
                                       ("requests", can_req, "group-members-manage")):
                if not allowed:
                    self.tiles[key].set_value("—", self.ctx.gctx.missing(perm).reason)
                else:
                    v = res.get(key)
                    self.tiles[key].set_value("–" if v is None else (f"{v}+" if v >= 1000 else str(v)))
            self._instance()

        def failed(exc):
            self.mark_loaded()
            for t in self.tiles.values():
                if not t.value.isVisible():
                    t.set_value("–")
            return silent
        self.ctx.run(work, done, failed, owner=self, silent=silent)
