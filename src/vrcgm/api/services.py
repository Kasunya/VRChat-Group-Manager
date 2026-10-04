"""Gekapselte VRChat-Endpunkte. Jeder Endpunkt ist gegen die Community-OpenAPI-Spezifikation
(github.com/vrchatapi/specification) geprüft. Die UI baut nie selbst HTTP-Requests."""
from __future__ import annotations

import base64
import re
from typing import Any, Callable
from urllib.parse import quote

from ..i18n import tr
from .client import VRCClient
from .errors import ApiError, InvalidCredentials, SessionExpired


USER_ID_RE = re.compile(r"usr_[0-9A-Za-z-]{8,40}")


def _q(value: str) -> str:
    return quote(str(value), safe="")


class LoginResult:
    """Ergebnis von ``AuthService.login``: entweder ``user`` oder benötigte 2FA-Typen."""

    def __init__(self, user: dict | None = None, two_factor: list[str] | None = None):
        self.user = user
        self.two_factor = two_factor or []

    @property
    def needs_2fa(self) -> bool:
        return bool(self.two_factor)


class AuthService:
    def __init__(self, c: VRCClient):
        self.c = c

    def login(self, username: str, password: str) -> LoginResult:
        """GET /auth/user mit Basic-Auth: base64(urlencode(user):urlencode(pass))."""
        token = base64.b64encode(f"{quote(username, safe='')}:{quote(password, safe='')}".encode()).decode()
        try:
            data = self.c.request("GET", "/auth/user", headers={"Authorization": f"Basic {token}"},
                                  notify_expired=False)
        except SessionExpired as exc:
            raise InvalidCredentials(401, tr("api.err.credentials"), exc.server_message) from None
        data = data or {}
        if "requiresTwoFactorAuth" in data:
            return LoginResult(two_factor=list(data.get("requiresTwoFactorAuth") or []))
        return LoginResult(user=data)

    def verify_2fa(self, kind: str, code: str) -> bool:
        """emailOtp -> /auth/twofactorauth/emailotp/verify, totp -> .../totp/verify, otp -> .../otp/verify."""
        path = {"emailOtp": "/auth/twofactorauth/emailotp/verify",
                "totp": "/auth/twofactorauth/totp/verify",
                "otp": "/auth/twofactorauth/otp/verify"}[kind]
        res = self.c.request("POST", path, json={"code": code}, notify_expired=False) or {}
        return bool(res.get("verified", True))

    def current_user(self, notify_expired: bool = True) -> dict:
        data = self.c.request("GET", "/auth/user", notify_expired=notify_expired) or {}
        if "requiresTwoFactorAuth" in data:
            raise SessionExpired(401, tr("api.err.2fa_pending"))
        return data

    def logout(self) -> None:
        self.c.request("PUT", "/logout", notify_expired=False)


class UserService:
    def __init__(self, c: VRCClient):
        self.c = c

    def get(self, uid: str, cache_ttl: float = 120) -> dict:
        return self.c.get(f"/users/{_q(uid)}", cache_ttl=cache_ttl) or {}

    def by_name(self, username: str) -> dict:
        """GET /users/{username}/name"""
        return self.c.get(f"/users/{_q(username)}/name", cache_ttl=300) or {}

    def search(self, query: str, n: int = 10) -> list:
        """GET /users?search="""
        return self.c.get("/users", params={"search": query, "n": n}, cache_ttl=60) or []

    def groups(self, uid: str) -> list:
        """GET /users/{userId}/groups"""
        return self.c.get(f"/users/{_q(uid)}/groups", cache_ttl=60) or []

    def group_permissions(self, uid: str, group_ids: list[str] | None = None) -> dict:
        """GET /users/{userId}/groups/permissions -> {groupId: [permission, ...]}"""
        params = {"groupIds": ",".join(group_ids)} if group_ids else None
        return self.c.get(f"/users/{_q(uid)}/groups/permissions", params=params, cache_ttl=60) or {}


class GroupService:
    def __init__(self, c: VRCClient):
        self.c = c

    def _p(self, gid: str, rest: str = "") -> str:
        return f"/groups/{_q(gid)}{rest}"

    # Gruppe
    def get(self, gid: str, include_roles: bool = True, cache_ttl: float = 30) -> dict:
        return self.c.get(self._p(gid), params={"includeRoles": "true" if include_roles else None},
                          cache_ttl=cache_ttl) or {}

    def update(self, gid: str, fields: dict) -> dict:
        return self.c.request("PUT", self._p(gid), json=fields) or {}

    def permissions_catalog(self, gid: str) -> list:
        """GET /groups/{id}/permissions - alle möglichen Rechte (Name, Anzeigename, Hilfe)."""
        return self.c.get(self._p(gid, "/permissions"), cache_ttl=3600) or []

    # Mitglieder
    def members(self, gid: str, on_page: Callable[[list], None] | None = None, limit: int = 20000) -> list:
        return self.c.paged(self._p(gid, "/members"), on_page=on_page, limit=limit)

    def search_members(self, gid: str, query: str, n: int = 100) -> list:
        res = self.c.get(self._p(gid, "/members/search"), params={"query": query, "n": n}) or {}
        return res.get("results", []) if isinstance(res, dict) else res

    def member(self, gid: str, uid: str, cache_ttl: float = 60) -> dict:
        return self.c.get(self._p(gid, f"/members/{_q(uid)}"), cache_ttl=cache_ttl) or {}

    def kick(self, gid: str, uid: str) -> Any:
        return self.c.request("DELETE", self._p(gid, f"/members/{_q(uid)}"))

    def add_role(self, gid: str, uid: str, role_id: str) -> list:
        return self.c.request("PUT", self._p(gid, f"/members/{_q(uid)}/roles/{_q(role_id)}")) or []

    def remove_role(self, gid: str, uid: str, role_id: str) -> list:
        return self.c.request("DELETE", self._p(gid, f"/members/{_q(uid)}/roles/{_q(role_id)}")) or []

    # Rollen
    def roles(self, gid: str, cache_ttl: float = 60) -> list:
        return self.c.get(self._p(gid, "/roles"), cache_ttl=cache_ttl) or []

    def create_role(self, gid: str, fields: dict) -> dict:
        return self.c.request("POST", self._p(gid, "/roles"), json=fields) or {}

    def update_role(self, gid: str, role_id: str, fields: dict) -> Any:
        return self.c.request("PUT", self._p(gid, f"/roles/{_q(role_id)}"), json=fields)

    def delete_role(self, gid: str, role_id: str) -> Any:
        return self.c.request("DELETE", self._p(gid, f"/roles/{_q(role_id)}"))

    # Bans
    def bans(self, gid: str, limit: int = 10000) -> list:
        return self.c.paged(self._p(gid, "/bans"), limit=limit)

    def ban(self, gid: str, uid: str) -> Any:
        return self.c.request("POST", self._p(gid, "/bans"), json={"userId": uid})

    def unban(self, gid: str, uid: str) -> Any:
        return self.c.request("DELETE", self._p(gid, f"/bans/{_q(uid)}"))

    # Join Requests
    def requests(self, gid: str, blocked: bool = False, limit: int = 5000) -> list:
        return self.c.paged(self._p(gid, "/requests"), params={"blocked": "true" if blocked else None},
                            limit=limit)

    def respond_request(self, gid: str, uid: str, accept: bool, block: bool = False) -> Any:
        body: dict = {"action": "accept" if accept else "reject"}
        if not accept and block:
            body["block"] = True
        return self.c.request("PUT", self._p(gid, f"/requests/{_q(uid)}"), json=body)

    # Einladungen
    def invites(self, gid: str, limit: int = 5000) -> list:
        return self.c.paged(self._p(gid, "/invites"), limit=limit)

    def invite(self, gid: str, uid: str) -> Any:
        return self.c.request("POST", self._p(gid, "/invites"), json={"userId": uid})

    def delete_invite(self, gid: str, uid: str) -> Any:
        return self.c.request("DELETE", self._p(gid, f"/invites/{_q(uid)}"))

    # Announcement / Posts
    def announcement(self, gid: str) -> dict:
        return self.c.get(self._p(gid, "/announcement")) or {}

    def create_announcement(self, gid: str, title: str, text: str, send_notification: bool = False) -> dict:
        return self.c.request("POST", self._p(gid, "/announcement"),
                              json={"title": title, "text": text, "sendNotification": send_notification}) or {}

    def delete_announcement(self, gid: str) -> Any:
        return self.c.request("DELETE", self._p(gid, "/announcement"))

    def posts(self, gid: str, limit: int = 300) -> list:
        res = self.c.get(self._p(gid, "/posts"), params={"n": 100, "offset": 0}) or {}
        if isinstance(res, dict):
            return res.get("posts") or res.get("results") or []
        return res[:limit]

    def create_post(self, gid: str, fields: dict) -> dict:
        return self.c.request("POST", self._p(gid, "/posts"), json=fields) or {}

    def update_post(self, gid: str, post_id: str, fields: dict) -> dict:
        return self.c.request("PUT", self._p(gid, f"/posts/{_q(post_id)}"), json=fields) or {}

    def delete_post(self, gid: str, post_id: str) -> Any:
        return self.c.request("DELETE", self._p(gid, f"/posts/{_q(post_id)}"))

    # Audit-Log
    def audit_types(self, gid: str) -> list:
        return self.c.get(self._p(gid, "/auditLogTypes"), cache_ttl=600) or []

    def audit_logs(self, gid: str, n: int = 100, offset: int = 0, event_types: list[str] | None = None,
                   actor_ids: list[str] | None = None, target_ids: list[str] | None = None,
                   start_date: str | None = None, end_date: str | None = None) -> dict:
        params = {"n": n, "offset": offset,
                  "eventTypes": ",".join(event_types) if event_types else None,
                  "actorIds": ",".join(actor_ids) if actor_ids else None,
                  "targetIds": ",".join(target_ids) if target_ids else None,
                  "startDate": start_date, "endDate": end_date}
        res = self.c.get(self._p(gid, "/auditLogs"), params=params) or {}
        if isinstance(res, list):
            return {"results": res, "hasNext": len(res) >= n, "totalCount": None}
        return res

    # Instanzen
    def instances(self, gid: str, cache_ttl: float = 20) -> list:
        return self.c.get(self._p(gid, "/instances"), cache_ttl=cache_ttl) or []


class CalendarService:
    """Gruppen-Events (Spezifikation: calendar.yaml)."""

    def __init__(self, c: VRCClient):
        self.c = c

    def events(self, gid: str, after: str | None = None, date: str | None = None, n: int = 100) -> list:
        """GET /calendar/{groupId} – optional nur Events ab ``after`` bzw. im Monat ``date`` (ISO-Zeit)."""
        res = self.c.get(f"/calendar/{_q(gid)}", params={"n": n, "offset": 0, "after": after, "date": date}) or {}
        return (res.get("results") or []) if isinstance(res, dict) else res

    def next(self, gid: str) -> dict:
        """GET /calendar/{groupId}/next – nächstes geplantes Event (404 = keins)."""
        return self.c.get(f"/calendar/{_q(gid)}/next", cache_ttl=60) or {}

    def create(self, gid: str, fields: dict) -> dict:
        return self.c.request("POST", f"/calendar/{_q(gid)}/event", json=fields) or {}

    def update(self, gid: str, event_id: str, fields: dict) -> dict:
        return self.c.request("PUT", f"/calendar/{_q(gid)}/{_q(event_id)}/event", json=fields) or {}

    def delete(self, gid: str, event_id: str) -> Any:
        return self.c.request("DELETE", f"/calendar/{_q(gid)}/{_q(event_id)}")


class FileService:
    def __init__(self, c: VRCClient):
        self.c = c

    def upload_image(self, png: bytes, tag: str) -> dict:
        """POST /file/image (multipart: file + tag, z. B. "icon" oder "gallery") -> File-Objekt mit ``id``."""
        return self.c.request("POST", "/file/image", files={"file": ("image.png", png, "image/png")},
                              data={"tag": tag}) or {}

    def list(self, tag: str, n: int = 60) -> list:
        """GET /files?tag=… – eigene hochgeladene Bilder."""
        return self.c.get("/files", params={"tag": tag, "n": n, "offset": 0}, cache_ttl=30) or []


class InstanceService:
    def __init__(self, c: VRCClient):
        self.c = c

    def get(self, location: str, cache_ttl: float = 60) -> dict:
        """GET /instances/{worldId}:{instanceId}"""
        return self.c.get("/instances/" + quote(location, safe=":~()_-.,+"), cache_ttl=cache_ttl) or {}


PLAYER_MOD_TYPES = ("block", "mute", "unmute", "muteChat", "unmuteChat", "hideAvatar", "showAvatar",
                    "interactOn", "interactOff")


class PlayerModerationService:
    """Persönliche Moderation – betrifft NUR den eigenen Account."""

    def __init__(self, c: VRCClient):
        self.c = c

    def list(self) -> list:
        return self.c.get("/auth/user/playermoderations", cache_ttl=30) or []

    def moderate(self, uid: str, mtype: str) -> Any:
        assert mtype in PLAYER_MOD_TYPES
        return self.c.request("POST", "/auth/user/playermoderations", json={"moderated": uid, "type": mtype})

    def unmoderate(self, uid: str, mtype: str) -> Any:
        assert mtype in PLAYER_MOD_TYPES
        return self.c.request("PUT", "/auth/user/unplayermoderate", json={"moderated": uid, "type": mtype})


class VRChatApi:
    """Bündelt alle Services über einem gemeinsamen Client (gemeinsame Queue + Cache)."""

    def __init__(self, client: VRCClient):
        self.client = client
        self.auth = AuthService(client)
        self.users = UserService(client)
        self.groups = GroupService(client)
        self.instances = InstanceService(client)
        self.calendar = CalendarService(client)
        self.files = FileService(client)
        self.playermod = PlayerModerationService(client)

    def resolve_user(self, text: str) -> dict:
        """User-ID, Profil-Link oder Username -> User-Objekt (GET /users/{id} bzw. /users/{name}/name)."""
        text = text.strip()
        m = USER_ID_RE.search(text)
        if m:
            return self.users.get(m.group(0))
        try:
            return self.users.by_name(text)
        except ApiError:
            for u in self.users.search(text, n=10):
                if str(u.get("displayName", "")).lower() == text.lower():
                    return u
            raise
