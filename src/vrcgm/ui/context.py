"""Gemeinsamer App-Zustand: Session, geöffnete Gruppe, Rechte, Moderation. Die UI greift nur hierüber
auf API und Datenbank zu."""
from __future__ import annotations

import logging
import traceback
from typing import Any, Callable

from PySide6.QtCore import QObject, Signal

from .. import USER_AGENT
from ..api import ApiError, Forbidden, InvalidCredentials, NetworkError, SessionExpired, VRChatApi, VRCClient
from ..core import fields as F
from ..core.actions import ACTIONS, API, LOCAL
from ..core.logwatcher import LogWatcher
from ..core.permissions import Check, GroupContext
from ..i18n import tr
from ..storage.db import Database
from ..storage.modstore import ModStore
from ..storage.sessions import DEVICE, SessionStore
from ..storage.settings import Settings
from .worker import run_async

log = logging.getLogger(__name__)


class AppContext(QObject):
    session_started = Signal()
    session_ended = Signal(str)
    group_opened = Signal()
    members_changed = Signal()
    roles_changed = Signal()
    bans_changed = Signal()
    case_added = Signal(dict)
    navigate = Signal(str, object)
    open_profile = Signal(str)
    open_moderation = Signal(str, str)  # userId, Name
    _expired = Signal()

    def __init__(self, db: Database, settings: Settings, watcher: LogWatcher):
        super().__init__()
        self.db, self.settings, self.watcher = db, settings, watcher
        self.sessions = SessionStore(db)
        self.modstore = ModStore(db)
        self.modstore.listeners.append(lambda e: self.case_added.emit(e))
        self.api: VRChatApi | None = None
        self.client_options: dict = {}  # z. B. transport/min_interval für Tests
        self.me: dict = {}
        self.toast: Callable[[str, str], None] = lambda text, kind="info": None
        self.window = None
        self._relogging = False
        self._expired.connect(self._on_expired)
        self.reset_group()

    # ================================================================ Session
    def make_client(self, cookies: dict | None = None) -> VRCClient:
        c = VRCClient(USER_AGENT, cookies=cookies, **self.client_options)
        c.on_session_expired = self._expired.emit  # kommt aus Worker-Threads -> per Signal in den UI-Thread
        return c

    @property
    def logged_in(self) -> bool:
        return self.api is not None and bool(self.me)

    def start_session(self, client: VRCClient, user: dict, save: bool) -> bool:
        self.api = VRChatApi(client)
        self.me = user
        saved = False
        if save:
            saved = self.sessions.save(user, client.cookies)
        else:
            self.db.upsert_account(user.get("id", ""), F.user_name(user), user.get("username", ""), F.user_icon(user))
        self.settings.set("last_account", user.get("id", ""))
        self.session_started.emit()
        return saved

    def refresh_saved_session(self) -> None:
        """Nach Requests können sich Cookies ändern -> verschlüsselt nachspeichern."""
        if self.api and self.me and self.db.session_blob(self.me.get("id", "")):
            self.sessions.save(self.me, self.api.client.cookies)

    def logout(self, forget: bool = False) -> None:
        if self.me and forget:
            self.sessions.forget(self.me.get("id", ""))
        api = self.api
        if api and forget:
            run_async(api.auth.logout)
        self._clear_session()
        self.session_ended.emit("")

    def _clear_session(self) -> None:
        self.api = None
        self.me = {}
        self.reset_group()

    def relogin(self, uid: str, ok: Callable[[VRCClient, dict], None], fail: Callable[[str], None]) -> None:
        """Abgelaufene Sitzung mit dem gemerkten Passwort erneuern (wie VRCX). Mit gemerktem 2FA-Gerät ohne Code."""
        creds = self.sessions.password(uid)
        if not creds:
            fail("")
            return
        client = self.make_client(self.sessions.load(DEVICE + uid) or {})
        api = VRChatApi(client)

        def done(res):
            if res.needs_2fa or not res.user:
                log.info("Re-login: 2FA code required")
                fail(tr("login.relogin_2fa"))
                return
            log.info("Session renewed with saved password")
            ok(client, res.user)

        def failed(exc):
            if isinstance(exc, InvalidCredentials):
                self.sessions.forget_password(uid)  # Passwort wurde geändert
                fail(tr("login.relogin_bad_pw"))
            else:
                fail(tr("login.check_failed", error=str(exc)))
            return True
        self.run(lambda: api.auth.login(*creds), done, failed)

    def _on_expired(self) -> None:
        if not self.api or self._relogging:
            return
        uid = self.me.get("id", "")
        if uid:
            self.sessions.discard(uid)  # Session ist ungültig -> verwerfen
        if uid and self.sessions.password(uid):
            self._relogging = True

            def ok(client, user):
                self._relogging = False
                self.api, self.me = VRChatApi(client), user
                self.sessions.save(user, client.cookies)
                self.toast(tr("session.renewed"), "success")

            def fail(msg):
                self._relogging = False
                self._clear_session()
                self.session_ended.emit(msg or tr("session.expired"))
            self.relogin(uid, ok, fail)
            return
        self._clear_session()
        self.session_ended.emit(tr("session.expired"))

    # ================================================================ Hintergrund + Fehler
    def run(self, fn: Callable, ok: Callable[[Any], None] | None = None,
            err: Callable[[BaseException], None] | None = None, owner: QObject | None = None,
            silent: bool = False, progress: Callable[[Any], None] | None = None) -> None:
        def on_err(exc: BaseException) -> None:
            handled = err(exc) if err else None
            if handled is not True:
                self.handle_error(exc, silent=silent)
        run_async(fn, ok, on_err, owner, progress)

    def handle_error(self, exc: BaseException, silent: bool = False) -> None:
        if isinstance(exc, SessionExpired):
            return  # wird über _on_expired behandelt
        if isinstance(exc, ApiError):
            log.info("API error: %s", exc)
            if not silent:
                self.toast(str(exc), "error")
            return
        log.error("Unexpected error: %s", "".join(traceback.format_exception(exc)))
        if silent:
            return
        if self.window is not None:
            from .widgets import ErrorDialog
            ErrorDialog(self.window, tr("error.unexpected"), "".join(traceback.format_exception(exc))).exec()

    # ================================================================ Gruppe
    def reset_group(self) -> None:
        self.group: dict = {}
        self.group_id = ""
        self.gctx = GroupContext()
        self.roles: dict[str, dict] = {}
        self.members: dict[str, dict] = {}
        self.members_complete = False
        self.members_loading = False

    def open_group(self, gid: str, ok: Callable[[], None], err: Callable[[BaseException], Any] | None = None,
                   owner=None) -> None:
        api, me = self.api, self.me

        def work():
            group = api.groups.get(gid, include_roles=True, cache_ttl=0)
            try:
                roles = api.groups.roles(gid, cache_ttl=0)
            except (Forbidden, ApiError):
                roles = F.as_list(group.get("roles"))
            perms: list = []
            try:
                perms = F.as_list(api.users.group_permissions(me["id"], [gid]).get(gid))
            except ApiError:
                pass
            if not perms:
                perms = F.as_list(F.get(group, "myMember.permissions", default=[]))
            try:
                catalog = {p.get("name"): p.get("displayName") or p.get("name")
                           for p in api.groups.permissions_catalog(gid) if isinstance(p, dict)}
            except ApiError:
                catalog = {}
            return group, roles, perms, catalog

        def done(res):
            group, roles, perms, catalog = res
            self.reset_group()
            self.group, self.group_id = group, gid
            self.roles = {r.get("id"): r for r in roles if isinstance(r, dict) and r.get("id")}
            my_member = F.get(group, "myMember", default={}) or {}
            self.gctx = GroupContext(permissions=set(perms), my_user_id=me.get("id", ""),
                                     owner_id=group.get("ownerId", ""),
                                     my_role_ids=F.member_role_ids(my_member), roles=self.roles, catalog=catalog)
            self.db.touch_group(me.get("id", ""), gid, F.group_name(group), group.get("iconUrl", ""))
            last = dict(self.settings.get("last_group") or {})
            last[me.get("id", "")] = gid
            self.settings.set("last_group", last)
            self.group_opened.emit()
            ok()
        self.run(work, done, err, owner)

    def reload_roles(self, owner=None) -> None:
        gid, api = self.group_id, self.api

        def done(roles):
            self.roles = {r.get("id"): r for r in roles if isinstance(r, dict) and r.get("id")}
            self.gctx.roles = self.roles
            self.roles_changed.emit()
        self.run(lambda: api.groups.roles(gid, cache_ttl=0), done, owner=owner, silent=True)

    def load_members(self, on_page: Callable[[list], None] | None = None, done: Callable[[], None] | None = None,
                     owner=None, silent: bool = True) -> None:
        if self.members_loading or not self.api:
            return
        self.members_loading = True
        gid, api = self.group_id, self.api
        fresh: dict[str, dict] = {}

        def work(progress):
            def page(items):
                progress(items)
            return api.groups.members(gid, on_page=page)

        def on_progress(items):
            if gid != self.group_id:
                return
            for m in items:
                fresh[F.member_user_id(m)] = m
            if on_page:
                on_page(items)

        def finished(_):
            self.members_loading = False
            if gid != self.group_id:
                return
            self.members = fresh
            self.members_complete = True
            self.members_changed.emit()
            if done:
                done()

        def failed(exc):
            self.members_loading = False
            if done:
                done()
        self.run(work, finished, failed, owner, silent, on_progress)

    def role_names(self, role_ids: list[str]) -> list[str]:
        out = []
        for rid in role_ids or []:
            r = self.roles.get(rid)
            if r and not r.get("defaultRole"):
                out.append(r.get("name") or rid)
        return out

    def sorted_roles(self) -> list[dict]:
        return sorted(self.roles.values(), key=lambda r: (r.get("order") is None, r.get("order") or 0))

    def name_of(self, uid: str) -> str:
        m = self.members.get(uid)
        if m:
            return F.member_name(m)
        for p in self.watcher.snapshot()["players"]:
            if p.get("uid") == uid:
                return p.get("name") or uid
        cached = self.db.cached_user(uid)
        return F.user_name(cached) if cached else uid

    # ================================================================ Rechte + Moderation
    def check(self, action: str, target: dict | None = None, role_id: str = "") -> Check:
        return self.gctx.check(action, target, role_id)

    def member_or_stub(self, uid: str) -> dict:
        return self.members.get(uid) or {"userId": uid, "roleIds": []}

    def record(self, action_key: str, user_id: str, user_name: str, reason: str = "", source: str = "",
               result: str = "ok", details: str = "", kind: str = "") -> dict:
        a = ACTIONS.get(action_key)
        return self.modstore.add(user_id=user_id, user_name=user_name, action=action_key.upper(),
                                 kind=kind or (a.kind if a else LOCAL), reason=reason,
                                 moderator_id=self.me.get("id", ""),
                                 moderator_name=F.user_name(self.me) if self.me else "", source=source,
                                 group_id=self.group_id, result=result, details=details)

    def perform(self, action_key: str, user_id: str, user_name: str, *, reason: str = "", source: str = "",
                role_id: str = "", on_done: Callable[[bool], None] | None = None, owner=None,
                quiet: bool = False) -> None:
        """Führt eine Moderationsaktion aus und protokolliert sie (aus jeder Ansicht)."""
        action = ACTIONS[action_key]
        if action.kind == LOCAL:
            self.record(action_key, user_id, user_name, reason, source)
            if not quiet:
                self.toast(tr("mod.saved_local", label=action.label), "success")
            if on_done:
                on_done(True)
            return
        target = self.member_or_stub(user_id) if action.targets_member else None
        chk = self.check(action_key, target, role_id)
        if not chk:
            self.toast(chk.reason, "warning")
            if on_done:
                on_done(False)
            return
        api, gid = self.api, self.group_id
        calls = {
            "group_kick": lambda: api.groups.kick(gid, user_id),
            "group_ban": lambda: api.groups.ban(gid, user_id),
            "group_unban": lambda: api.groups.unban(gid, user_id),
            "role_assign": lambda: api.groups.add_role(gid, user_id, role_id),
            "role_remove": lambda: api.groups.remove_role(gid, user_id, role_id),
            "block": lambda: api.playermod.moderate(user_id, "block"),
            "unblock": lambda: api.playermod.unmoderate(user_id, "block"),
            "mute": lambda: api.playermod.moderate(user_id, "mute"),
            "unmute": lambda: api.playermod.unmoderate(user_id, "mute"),
        }
        details = ""
        if role_id:
            details = tr("details.role", role=(self.roles.get(role_id) or {}).get("name", role_id))

        def ok(res):
            self.record(action_key, user_id, user_name, reason, source, "ok", details)
            if action_key == "group_kick" or action_key == "group_ban":
                self.members.pop(user_id, None)
                self.members_changed.emit()
            if action_key in ("role_assign", "role_remove") and user_id in self.members and isinstance(res, list):
                self.members[user_id]["roleIds"] = res
                self.members_changed.emit()
            if action_key in ("group_ban", "group_unban"):
                self.bans_changed.emit()
            if not quiet:
                self.toast(tr("mod.done_api", label=action.label, name=user_name), "success")
            if on_done:
                on_done(True)

        def fail(exc):
            if isinstance(exc, ApiError) and not isinstance(exc, (SessionExpired, NetworkError)):
                self.record(action_key, user_id, user_name, reason, source, "fehler", f"{exc.status}: {exc}")
            if not quiet:
                self.toast(tr("mod.failed", label=action.label, error=str(exc)), "error")
            if on_done:
                on_done(False)
            return True  # Fehler ist behandelt
        self.run(calls[action_key], ok, fail, owner)

    def moderator_label(self) -> str:
        return F.user_name(self.me) if self.me else "?"

    @staticmethod
    def kind_of(action_key: str) -> str:
        a = ACTIONS.get(action_key)
        return a.kind if a else API
