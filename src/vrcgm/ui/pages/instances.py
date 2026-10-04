"""Instanzen: aktuelle Instanz über das VRChat-Log (LOCAL, wie VRCX) und aktive Gruppen-Instanzen (API)."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QMenu, QSplitter, QStackedWidget, QWidget

from ...api import ApiError
from ...core import fields as F
from ...core.actions import API, LOCAL
from ...core.location import parse_location, region_label
from ...i18n import tr
from ..icons import icon
from ..tables import Col, RecordModel, Table
from ..widgets import Button, Chip, Dialog, KVGrid, SectionCard, Segmented, copy_text, hbox, json_pretty, label, vbox
from .base import Page, StateView


class InstancesPage(Page):
    key = "instances"
    interval_setting = "refresh_instances"

    def __init__(self, ctx):
        super().__init__(ctx, tr("nav.instances"), tr("instances.subtitle"))
        self.add_refresh_button()
        self._seen = -1
        self._detail: dict = {}
        self._detail_loc = ""
        self._icons: dict[str, str] = {}   # Profilbilder von Spielern, die keine Gruppenmitglieder sind
        self._icon_pending: set[str] = set()

        split = QSplitter(Qt.Vertical)
        split.setChildrenCollapsible(False)
        self.root.addWidget(split, 1)

        # ---- aktuelle Instanz (LOCAL)
        top = QWidget()
        tl = hbox(spacing=12)
        top.setLayout(tl)
        cur = SectionCard(tr("instances.current"), LOCAL)
        cur.header.insertWidget(2, Chip(tr("instances.from_log"), "text_muted"))
        self.vr_state = Chip("", "text_muted")
        cur.header.addWidget(self.vr_state)
        # Tabs: Spielerliste | Instanz-Infos
        self.cur_tabs = Segmented([tr("instances.tab.players"), tr("instances.tab.info")])
        cur.body.addWidget(self.cur_tabs)
        self.cur_stack = QStackedWidget()
        self.cur_tabs.changed.connect(self.cur_stack.setCurrentIndex)
        cur.body.addWidget(self.cur_stack, 1)
        players_tab, info_tab = QWidget(), QWidget()
        pl, il = vbox(spacing=8), vbox(spacing=8)
        players_tab.setLayout(pl)
        info_tab.setLayout(il)
        self.cur_kv = KVGrid()
        il.addWidget(self.cur_kv)
        il.addStretch(1)
        self.players_model = RecordModel([
            Col(tr("col.name"), lambda p: p["name"], 220, avatar=lambda p: p.get("icon", ""),
                sort=lambda p: p["name"].lower()),
            Col(tr("instances.col.since"), lambda p: p["since"].strftime("%H:%M") if p.get("since") else "",
                70, sort=lambda p: p.get("since")),
            Col(tr("instances.col.group"), self._player_group, 220,
                color=lambda p: "accent" if p.get("uid") in self.ctx.members else "text_muted"),
            Col(tr("col.user_id"), lambda p: p.get("uid") or tr("instances.no_id"), stretch=True),
        ])
        self.players = Table(self.players_model, lambda p: f"{p['name']} {p.get('uid', '')}")
        self.players.doubleClicked.connect(lambda _: self.moderate_selected())
        self.players.setContextMenuPolicy(Qt.CustomContextMenu)
        self.players.customContextMenuRequested.connect(self.player_menu)
        self.players_state = StateView(self.players, empty_icon="users")
        pl.addWidget(label(tr("instances.players_hint"), muted=True))
        pl.addWidget(self.players_state, 1)
        self.cur_stack.addWidget(players_tab)
        self.cur_stack.addWidget(info_tab)
        tl.addWidget(cur, 3)

        feed = SectionCard(tr("instances.feed"), LOCAL)
        feed.setFixedWidth(320)
        self.feed_model = RecordModel([
            Col(tr("col.time"), lambda e: e["time"].strftime("%H:%M:%S"), 70),
            Col(tr("col.event"), self._event_text, stretch=True,
                color=lambda e: {"join": "success", "leave": "danger", "instance": "accent"}.get(e["kind"], "text_muted")),
        ])
        self.feed = Table(self.feed_model)
        self.feed.setSortingEnabled(False)
        self.feed.horizontalHeader().hide()
        feed.body.addWidget(self.feed, 1)
        tl.addWidget(feed)
        split.addWidget(top)

        # ---- Gruppen-Instanzen (API)
        bottom = SectionCard(tr("instances.group"), API)
        self.gi_model = RecordModel([
            Col(tr("instances.col.world"), lambda i: F.get(i, "world.name", default=parse_location(i.get("location"))["world_id"]),
                260, avatar=lambda i: F.get(i, "world.thumbnailImageUrl")),
            Col(tr("instances.col.instance"), lambda i: "#" + parse_location(i.get("location"))["name"], 110),
            Col(tr("instances.col.region"), lambda i: region_label(parse_location(i.get("location"))["region"]), 110),
            Col(tr("instances.col.type"), lambda i: parse_location(i.get("location"))["type"], 120),
            Col(tr("instances.col.members"), lambda i: i.get("memberCount", ""), 140, sort=lambda i: i.get("memberCount", 0)),
            Col(tr("instances.col.location"), lambda i: i.get("location", ""), stretch=True),
        ])
        self.gi = Table(self.gi_model, lambda i: f"{F.get(i, 'world.name')} {i.get('location', '')}")
        self.gi.doubleClicked.connect(lambda _: self.instance_details())
        bottom.body.addWidget(label(tr("instances.group_hint"), muted=True, wrap=True))
        self.gi_state = StateView(self.gi, empty_icon="globe")
        bottom.body.addWidget(self.gi_state, 1)
        split.addWidget(bottom)
        split.setSizes([520, 300])

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(1000)
        ctx.members_changed.connect(lambda: self.players_model.layoutChanged.emit())

    # ---------------------------------------------------------------- LOCAL
    def _player_group(self, p: dict) -> str:
        m = self.ctx.members.get(p.get("uid") or "")
        if m:
            return ", ".join(self.ctx.role_names(F.member_role_ids(m))) or tr("instances.member")
        if p.get("uid") and p.get("uid") == self.ctx.me.get("id"):
            return tr("instances.you")
        return tr("instances.not_member") if self.ctx.members_complete else "…"

    @staticmethod
    def _event_text(e: dict) -> str:
        return {"join": tr("feed.join", name=e["name"]), "leave": tr("feed.leave", name=e["name"]),
                "instance": tr("feed.instance", loc=e["text"][:40]), "left": tr("feed.left")}.get(e["kind"], e["text"])

    def _tick(self) -> None:
        if not self.isVisible():
            return
        w = self.ctx.watcher
        if w.version == self._seen:
            return
        self._seen = w.version
        self.render_current()

    def render_current(self) -> None:
        snap = self.ctx.watcher.snapshot()
        self.vr_state.setText(tr("instances.vrchat_running") if snap["running"] else tr("instances.vrchat_off"))
        self.vr_state.token = "success" if snap["running"] else "text_muted"
        self.vr_state._style()
        loc = parse_location(snap["location"])
        d = self._detail if self._detail_loc == snap["location"] else {}
        if not loc["valid"]:
            self.cur_kv.set_rows([(tr("instances.state"), snap["error"] or tr("instances.none"))])
        else:
            gid = loc["group_id"]
            gname = F.group_name(self.ctx.group) if gid and gid == self.ctx.group_id else gid or "–"
            cap = d.get("capacity")
            self.cur_kv.set_rows([
                (tr("instances.world"), snap["world_name"] or F.get(d, "world.name") or loc["world_id"]),
                (tr("instances.instance"), f"#{loc['name']}  ·  {loc['type']}  ·  {region_label(loc['region'])}"),
                (tr("instances.group_label"), gname + (f"  ({loc['group_access']})" if loc["group_access"] else "")),
                (tr("instances.owner"), loc["owner_id"] or d.get("ownerId") or "–"),
                (tr("instances.players"), f"{len(snap['players'])}" + (f" / {cap}" if cap else "")),
                (tr("instances.id"), loc["raw"]),
            ])
            if snap["location"] != self._detail_loc and self.ctx.api:
                self._detail_loc = location = snap["location"]
                api = self.ctx.api

                def done(res, location=location):
                    self._detail = res or {}
                    self._seen = -1
                self.ctx.run(lambda: api.instances.get(location), done, owner=self, silent=True)
        players = sorted(snap["players"], key=lambda p: p["name"].lower())
        missing = []
        for p in players:
            uid = p.get("uid") or ""
            m = self.ctx.members.get(uid)
            p["icon"] = (F.member_icon(m) if m else "") or self._icons.get(uid, "")
            if not p["icon"] and uid:
                cached = self.ctx.db.cached_user(uid)
                if cached and F.user_icon(cached):
                    p["icon"] = self._icons[uid] = F.user_icon(cached)
                else:
                    missing.append(uid)
        self.load_icons(missing)
        self.players_model.set_rows(players)
        if players:
            self.players_state.show_content()
        else:
            self.players_state.show_empty(tr("instances.no_players"), tr("instances.no_players_hint"))
        self.feed_model.set_rows(snap["events"][:200])

    def load_icons(self, uids: list[str]) -> None:
        """Profilbilder von Nicht-Mitgliedern nachladen (GET /users/{id}, zwischengespeichert)."""
        todo = [u for u in uids if u not in self._icon_pending and u not in self._icons]
        if not todo or not self.ctx.api:
            return
        self._icon_pending.update(todo)
        api, db = self.ctx.api, self.ctx.db

        def work():
            out = {}
            for uid in todo:
                try:
                    u = api.users.get(uid, cache_ttl=600)
                except ApiError:
                    out[uid] = ""  # nicht erneut versuchen
                    continue
                db.cache_user(u)
                out[uid] = F.user_icon(u)
            return out

        def done(icons):
            self._icons.update(icons)
            self._icon_pending.difference_update(todo)
            self._seen = -1  # neu zeichnen

        def failed(_exc):
            self._icon_pending.difference_update(todo)
            return True
        self.ctx.run(work, done, failed, owner=self, silent=True)

    def selected_player(self) -> dict | None:
        return self.players.current_row()

    def moderate_selected(self) -> None:
        p = self.selected_player()
        if not p:
            return
        if not p.get("uid"):
            self.ctx.toast(tr("instances.no_id_hint"), "warning")
            return
        self.ctx.open_moderation.emit(p["uid"], p["name"])

    def player_menu(self, pos) -> None:
        p = self.players.row_at(pos)
        if not p or not p.get("uid"):
            return
        menu = QMenu(self)
        menu.addAction(icon("gavel"), tr("members.moderate"), lambda: self.ctx.open_moderation.emit(p["uid"], p["name"]))
        menu.addAction(icon("user"), tr("members.profile"), lambda: self.ctx.open_profile.emit(p["uid"]))
        menu.addSeparator()
        na = menu.addAction(icon("user-x"), tr("instances.kick_na"))
        na.setEnabled(False)
        menu.addAction(icon("copy"), tr("common.copy_id"), lambda: copy_text(p["uid"]))
        menu.exec(self.players.viewport().mapToGlobal(pos))

    # ---------------------------------------------------------------- API
    def refresh(self, silent: bool = True) -> None:
        self._seen = -1
        if not self.ctx.group_id or not self.ctx.api:
            return
        self.loading = True
        if not self.gi_model.rows:
            self.gi_state.loading()
        api, gid = self.ctx.api, self.ctx.group_id

        def done(items):
            self.mark_loaded()
            self.gi_model.set_rows(items or [])
            if items:
                self.gi_state.show_content()
            else:
                self.gi_state.show_empty(tr("instances.group_none"))

        def failed(exc):
            self.mark_loaded()
            if not self.gi_model.rows:
                self.gi_state.show_error(str(exc))
            return silent
        self.ctx.run(lambda: api.groups.instances(gid, cache_ttl=0), done, failed, owner=self, silent=silent)
        if not self.ctx.members_complete and not self.ctx.members_loading:
            self.ctx.load_members(owner=self)

    def instance_details(self) -> None:
        it = self.gi.current_row()
        if not it:
            return
        loc = it.get("location", "")
        api = self.ctx.api

        def done(d):
            p = parse_location(loc)
            dlg = Dialog(self, tr("instances.details"), 620)
            dlg.body.addWidget(KVGrid([
                (tr("instances.world"), F.get(d, "world.name", default=p["world_id"])),
                (tr("instances.instance"), f"#{p['name']}  ·  {p['type']}  ·  {region_label(p['region'])}"),
                (tr("instances.players"), f"{d.get('userCount', d.get('n_users', '?'))} / {d.get('capacity', '?')}"),
                (tr("instances.owner"), d.get("ownerId") or p["owner_id"] or "–"),
                (tr("instances.id"), loc)]))
            users = F.as_list(d.get("users"))
            if users:
                dlg.body.addWidget(label(tr("instances.api_players"), section=True))
                m = RecordModel([Col(tr("col.name"), F.user_name, 220, avatar=F.user_icon),
                                 Col(tr("col.user_id"), F.user_id, stretch=True)])
                m.set_rows(users)
                t = Table(m)
                t.setMinimumHeight(240)
                t.doubleClicked.connect(lambda _: (dlg.accept(), self.ctx.open_moderation.emit(
                    F.user_id(t.current_row()), F.user_name(t.current_row()))))
                dlg.body.addWidget(t)
            else:
                dlg.body.addWidget(label(tr("instances.no_api_players"), muted=True, wrap=True))
            raw = Button(tr("instances.copy_json"), "file-json")
            raw.clicked.connect(lambda: copy_text(json_pretty(d)))
            dlg.buttons.insertWidget(0, raw)
            dlg.add_button(tr("common.close"), "primary", "accept")
            dlg.exec()
        self.ctx.run(lambda: api.instances.get(loc, cache_ttl=0), done, owner=self)

    def on_show(self, arg=None) -> None:
        self._seen = -1
        super().on_show(arg)
