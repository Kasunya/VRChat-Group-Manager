"""Spielerliste der aktuellen Instanz (wie „Player List“ in VRCX).

Spieler und Beitrittszeiten kommen LOKAL aus dem VRChat-Log, Details (Rang, Status, Plattform, Sprachen, Bio-Links,
eigene Notiz) per GET /users/{id} (zwischengespeichert). Welt-Infos über GET /instances/{location}."""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QTimer, QUrl, Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QMenu

from ...api import ApiError
from ...core import fields as F
from ...core.actions import API, LOCAL
from ...core.languages import language_name
from ...core.location import parse_location, region_label
from ...i18n import tr
from ..icons import icon
from ..tables import Col, RecordModel, Table
from ..widgets import Card, Chip, ImageView, KVGrid, KindBadge, copy_text, hbox, label, vbox
from .base import Page, StateView

STATUS_TOKEN = {"join me": "info", "active": "success", "ask me": "warning", "busy": "danger"}
PLATFORM = {"standalonewindows": "PC", "android": "Quest/Android", "ios": "iOS"}


def elapsed(since: datetime | None, now: datetime | None = None) -> str:
    """Zeit seit dem Beitritt kompakt: 45s, 4m, 1h 05m."""
    if not since:
        return ""
    secs = int(((now or datetime.now(since.tzinfo)) - since).total_seconds())
    if secs < 60:
        return f"{max(secs, 0)}s"
    mins = secs // 60
    return f"{mins}m" if mins < 60 else f"{mins // 60}h {mins % 60:02d}m"


class PlayersPage(Page):
    key = "players"

    def __init__(self, ctx):
        super().__init__(ctx, tr("nav.players"), tr("players.subtitle"))
        self.add_refresh_button()
        self._seen = -1
        self._loc = ""
        self._world: dict = {}
        self._instance: dict = {}
        self._users: dict[str, dict] = {}     # uid -> User (API oder Cache)
        self._fresh: set[str] = set()         # in dieser Sitzung von der API geladen
        self._pending: set[str] = set()
        self.kind_row(KindBadge(LOCAL, tr("instances.from_log")), KindBadge(API, "GET /users/{id}"))

        # ---- Kopf: Welt
        head = Card(padding=14)
        self.thumb = ImageView(176, 132, circle=False, radius=10)
        self.world = label("", h2=True)
        self.author = label("", muted=True)
        self.chips = hbox(spacing=6)
        self.count = label("", h2=True)
        self.desc = label("", muted=True, wrap=True)
        mid = vbox(self.world, self.author, self.chips, self.count, self.desc, "stretch", spacing=4)
        self.meta = KVGrid()
        self.meta.setFixedWidth(260)
        head.lay.addLayout(hbox(self.thumb, mid, self.meta, spacing=16))
        self.root.addWidget(head)

        # ---- Tabelle
        self.model = RecordModel([
            Col(tr("players.col.timer"), lambda p: elapsed(p.get("since")), 70,
                sort=lambda p: -(p["since"].timestamp()) if p.get("since") else 0),
            Col(tr("players.col.name"), lambda p: p["name"], 220, sort=lambda p: p["name"].lower(),
                color=lambda p: self._rank(p)[1], avatar=lambda p: F.user_icon(self._u(p)) or p.get("icon", "")),
            Col(tr("players.col.rank"), lambda p: self._rank(p)[0], 110, color=lambda p: self._rank(p)[1],
                sort=lambda p: self._rank_order(p)),
            Col(tr("players.col.status"), self._status_text, 220, color=self._status_color),
            Col(tr("players.col.icons"), self._icons, 120),
            Col(tr("players.col.platform"), lambda p: PLATFORM.get(self._u(p).get("last_platform", ""), "–")
                if self._u(p) else "", 100),
            Col(tr("players.col.languages"), lambda p: "  ".join(c.upper() for c in F.user_languages(self._u(p))),
                120, tooltip=lambda p: ", ".join(language_name(c) for c in F.user_languages(self._u(p)))),
            Col(tr("players.col.bio_links"), lambda p: self._links_text(p), 140,
                tooltip=lambda p: "\n".join(self._links(p))),
            Col(tr("players.col.note"), lambda p: (self._u(p).get("note") or "").replace("\n", " "), stretch=True,
                tooltip=lambda p: self._u(p).get("note") or ""),
        ])
        self.table = Table(self.model, lambda p: f"{p['name']} {p.get('uid', '')} {self._u(p).get('note', '')}")
        self.table.doubleClicked.connect(lambda _: self.moderate(self.table.current_row()))
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self.menu)
        self.state = StateView(self.table, empty_icon="users")
        self.root.addWidget(self.state, 1)
        self.status = label("", muted=True)
        self.root.addWidget(self.status)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(1000)
        self._ticks = 0
        ctx.members_changed.connect(lambda: self.model.layoutChanged.emit())

    # ---------------------------------------------------------------- Werte
    def _u(self, p: dict) -> dict:
        return self._users.get(p.get("uid") or "", {})

    def _rank(self, p: dict) -> tuple[str, str]:
        u = self._u(p)
        if not u:
            return ("…" if p.get("uid") else "–"), "text_muted"
        label_, token = F.trust_rank(u)
        return label_, token

    def _rank_order(self, p: dict) -> int:
        order = {"trust_trusted": 0, "trust_known": 1, "trust_user": 2, "trust_new": 3, "trust_visitor": 4}
        return order.get(self._rank(p)[1], 5)

    def _status_text(self, p: dict) -> str:
        u = self._u(p)
        if not u:
            return ""
        return f"●  {u.get('statusDescription') or ''}".rstrip()

    def _status_color(self, p: dict) -> str:
        return STATUS_TOKEN.get(F.user_status(self._u(p)), "text_muted")

    def _icons(self, p: dict) -> str:
        u, uid, out = self._u(p), p.get("uid") or "", []
        if uid and uid == self.ctx.me.get("id"):
            out.append(tr("players.icon.you"))
        if uid in self.ctx.members:
            out.append(tr("players.icon.member"))
        if u.get("isFriend"):
            out.append(tr("players.icon.friend"))
        if "system_supporter" in F.as_list(u.get("tags")):
            out.append("VRC+")
        return " · ".join(out)

    def _links(self, p: dict) -> list[str]:
        return [x for x in F.as_list(self._u(p).get("bioLinks")) if x]

    def _links_text(self, p: dict) -> str:
        hosts = [QUrl(x).host().removeprefix("www.") or x for x in self._links(p)]
        return ", ".join(hosts)

    # ---------------------------------------------------------------- Aktualisierung
    def _tick(self) -> None:
        if not self.isVisible():
            return
        self._ticks += 1
        w = self.ctx.watcher
        if w.version != self._seen:
            self._seen = w.version
            self.render()
        elif self._ticks % 5 == 0:
            self.model.layoutChanged.emit()  # Timer-Spalte weiterzählen

    def on_show(self, arg=None) -> None:
        self._seen = -1
        self.mark_loaded()

    def refresh(self, silent: bool = True) -> None:
        self._fresh.clear()
        self._loc = ""
        self._seen = -1
        self.render()
        self.mark_loaded()

    def render(self) -> None:
        snap = self.ctx.watcher.snapshot()
        loc = parse_location(snap["location"])
        players = list(snap["players"])
        for p in players:
            uid = p.get("uid") or ""
            m = self.ctx.members.get(uid)
            if m:
                p["icon"] = F.member_icon(m)
            if uid and uid not in self._users:
                cached = self.ctx.db.cached_user(uid)
                if cached:
                    self._users[uid] = cached
        players.sort(key=lambda p: p["since"].timestamp() if p.get("since") else 0)
        self.model.set_rows(players)
        if players:
            self.state.show_content()
        else:
            self.state.show_empty(tr("instances.no_players"), tr("instances.no_players_hint"))
        self.render_head(snap, loc, players)
        self.load_users([p["uid"] for p in players if p.get("uid") and p["uid"] not in self._fresh])
        if loc["valid"] and snap["location"] != self._loc and self.ctx.api:
            self._loc = location = snap["location"]
            api = self.ctx.api

            def done(d, location=location):
                if location == self._loc:
                    self._instance = d or {}
                    self._world = F.get(d, "world", default={}) or {}
                    self.render_head(self.ctx.watcher.snapshot(), parse_location(location), self.model.rows)
            self.ctx.run(lambda: api.instances.get(location), done, owner=self, silent=True)

    def render_head(self, snap: dict, loc: dict, players: list) -> None:
        w, d = self._world, self._instance
        if not loc["valid"]:
            self.world.setText(snap["error"] or tr("instances.none"))
            self.author.setText("")
            self.count.setText("")
            self.desc.setText("")
            self.meta.set_rows([])
            self.thumb.set_url("")
            while self.chips.count():
                item = self.chips.takeAt(0)
                if item.widget():
                    item.widget().deleteLater()
            return
        self.world.setText(snap["world_name"] or w.get("name") or loc["world_id"])
        self.author.setText(w.get("authorName", ""))
        self.thumb.set_url(w.get("thumbnailImageUrl") or w.get("imageUrl") or "")
        while self.chips.count():
            item = self.chips.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.chips.addWidget(Chip(loc["type"], "accent"))
        self.chips.addWidget(Chip(region_label(loc["region"]), "info"))
        self.chips.addWidget(Chip("#" + loc["name"], "text_muted"))
        platforms = sorted({PLATFORM.get(u.get("platform", ""), u.get("platform", ""))
                            for u in F.as_list(w.get("unityPackages")) if isinstance(u, dict) and u.get("platform")})
        for plat in platforms:
            self.chips.addWidget(Chip(plat, "success"))
        self.chips.addStretch(1)
        me = next((p for p in players if p.get("uid") == self.ctx.me.get("id")), None)
        since = me.get("since") if me else min((p["since"] for p in players if p.get("since")), default=None)
        self.count.setText(f"{len(players)}  —  {elapsed(since)}" if since else str(len(players)))
        self.desc.setText((w.get("description") or "")[:400])
        rec, cap = w.get("recommendedCapacity"), w.get("capacity") or d.get("capacity")
        rows = [(tr("players.capacity"), f"{rec} ({cap})" if rec and cap else str(cap or "–")),
                (tr("players.updated"), F.fmt_dt(w.get("updated_at"))),
                (tr("players.created"), F.fmt_dt(w.get("created_at")))]
        if w.get("visits") is not None:
            rows.append((tr("players.visits"), f"{w['visits']:,}".replace(",", ".")))
        self.meta.set_rows(rows)

    def load_users(self, uids: list[str]) -> None:
        todo = [u for u in uids if u not in self._pending]
        if not todo or not self.ctx.api:
            return
        self._pending.update(todo)
        api, db = self.ctx.api, self.ctx.db
        self.status.setText(tr("players.loading", n=len(todo)))

        def work(progress):
            for uid in todo:
                try:
                    u = api.users.get(uid, cache_ttl=600)
                except ApiError:
                    progress((uid, None))
                    continue
                db.cache_user(u)
                progress((uid, u))

        def step(item):
            uid, u = item
            self._pending.discard(uid)
            self._fresh.add(uid)
            if u:
                self._users[uid] = u
            self.model.layoutChanged.emit()

        def done(_):
            self._pending.difference_update(todo)
            self.status.setText(tr("players.hint"))

        def failed(_exc):
            self._pending.difference_update(todo)
            self.status.setText("")
            return True
        self.ctx.run(work, done, failed, owner=self, silent=True, progress=step)

    # ---------------------------------------------------------------- Aktionen
    def moderate(self, p: dict | None) -> None:
        if not p:
            return
        if not p.get("uid"):
            self.ctx.toast(tr("instances.no_id_hint"), "warning")
            return
        self.ctx.open_moderation.emit(p["uid"], p["name"])

    def menu(self, pos) -> None:
        p = self.table.row_at(pos)
        if not p or not p.get("uid"):
            return
        uid = p["uid"]
        m = QMenu(self)
        m.addAction(icon("gavel"), tr("members.moderate"), lambda: self.moderate(p))
        m.addAction(icon("user"), tr("members.profile"), lambda: self.ctx.open_profile.emit(uid))
        m.addAction(icon("globe"), tr("mod.open_website"),
                    lambda: QDesktopServices.openUrl(QUrl(f"https://vrchat.com/home/user/{uid}")))
        links = self._links(p)
        if links:
            sub = m.addMenu(icon("link"), tr("players.col.bio_links"))
            for link in links:
                sub.addAction(link, lambda u=link: QDesktopServices.openUrl(QUrl(u)))
        m.addSeparator()
        m.addAction(icon("copy"), tr("common.copy_id"), lambda: copy_text(uid))
        m.addAction(icon("copy"), tr("players.copy_name"), lambda: copy_text(p["name"]))
        m.exec(self.table.viewport().mapToGlobal(pos))
