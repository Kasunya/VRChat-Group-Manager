"""Gefälschte VRChat-API (httpx.MockTransport) mit Beispieldaten für UI-Tests und Screenshots."""
from __future__ import annotations

import json
import re

import httpx

ME = "usr_11111111-1111-1111-1111-111111111111"
OWNER = "usr_99999999-9999-9999-9999-999999999999"
GID = "grp_aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"

ROLES = [
    {"id": "grol_admin", "name": "Admin", "order": 0, "permissions": ["*"], "isManagementRole": True},
    {"id": "grol_mod", "name": "Moderator", "order": 1, "isManagementRole": True,
     "permissions": ["group-members-remove", "group-bans-manage", "group-roles-assign", "group-audit-view",
                     "group-members-manage", "group-invites-manage", "group-announcement-manage",
                     "group-calendar-manage", "group-data-manage"]},
    {"id": "grol_vip", "name": "VIP", "order": 2, "permissions": [], "isSelfAssignable": True},
    {"id": "grol_member", "name": "Member", "order": 3, "permissions": [], "defaultRole": True},
]
NAMES = ["Anna", "Bjarne", "Chiara", "Dmitri", "Elif", "Finn", "Greta", "Hiro", "Ines", "Jonas", "Kaya", "Lio",
         "Mara", "Noah", "Olga", "Paul", "Qi", "Rosa", "Sven", "Tara"]


def uid(i: int) -> str:
    return f"usr_{i:08d}-0000-0000-0000-000000000000"


def member(i: int, roles=None) -> dict:
    return {"id": f"gmem_{i}", "groupId": GID, "userId": uid(i), "roleIds": roles or ["grol_member"],
            "joinedAt": f"2026-0{1 + i % 9}-1{i % 9}T12:00:00.000Z", "membershipStatus": "member",
            "user": {"id": uid(i), "displayName": NAMES[i % len(NAMES)] + (str(i) if i >= len(NAMES) else ""),
                     "iconUrl": ""}}


MEMBERS = [member(i, ["grol_vip"] if i % 5 == 0 else ["grol_mod"] if i == 3 else None) for i in range(60)]
GROUP = {"id": GID, "name": "Nachtwache Community", "shortCode": "NACHT", "discriminator": "1234",
         "description": "Eine freundliche Gruppe für Abende in VRChat.", "rules": "1. Freundlich bleiben\n2. Kein Spam",
         "memberCount": 61, "onlineMemberCount": 12, "joinState": "request", "privacy": "default", "ownerId": OWNER,
         "languages": ["deu", "eng"], "links": ["https://example.org"], "iconUrl": "", "bannerUrl": "",
         "myMember": {"userId": ME, "roleIds": ["grol_mod"], "permissions": ROLES[1]["permissions"]}}
USER = {"id": ME, "displayName": "Ich", "username": "ich", "bio": "Hallo!", "tags": ["system_trust_veteran"]}


def profile(u: str) -> dict:
    i = int(u[4:12]) if re.match(r"usr_\d{8}", u) else 1
    return {"id": u, "displayName": NAMES[i % len(NAMES)], "username": NAMES[i % len(NAMES)].lower(),
            "bio": "Ich mag Welten mit Musik 🎵\nZweite Zeile der Bio.", "bioLinks": ["https://vrchat.com"],
            "pronouns": "sie/ihr", "status": "active", "statusDescription": "Chillen",
            "tags": ["system_trust_trusted", "language_deu", "language_eng"], "last_platform": "standalonewindows",
            "date_joined": "2021-05-01", "last_login": "2026-10-01T20:00:00.000Z",
            "last_activity": "2026-10-02T10:00:00.000Z", "location": "private", "allowAvatarCopying": False,
            "currentAvatarTags": ["author_tag_cute"], "badges": [], "isFriend": i % 2 == 0}


def handler(req: httpx.Request) -> httpx.Response:
    p = req.url.path.replace("/api/1", "")
    m = req.method
    j = lambda data, code=200: httpx.Response(code, json=data)  # noqa: E731
    if p == "/auth/user":
        return j(USER)
    if p == f"/users/{ME}/groups":
        return j([{"id": "gmem_me", "groupId": GID, "name": GROUP["name"], "shortCode": "NACHT",
                   "discriminator": "1234", "memberCount": 61, "iconUrl": ""},
                  {"id": "gmem_2", "groupId": "grp_bbbbbbbb-0000-0000-0000-000000000000", "name": "Andere Gruppe",
                   "shortCode": "ANDR", "discriminator": "0001", "memberCount": 5, "iconUrl": ""}])
    if p == f"/users/{ME}/groups/permissions":
        return j({GID: ROLES[1]["permissions"]})
    if re.fullmatch(r"/users/usr_[^/]+/groups", p):
        return j([{"id": "gmem_x", "groupId": GID, "name": GROUP["name"], "memberCount": 61, "isRepresenting": True}])
    if re.fullmatch(r"/users/usr_[^/]+", p):
        return j(profile(p.split("/")[2]))
    if p == f"/groups/{GID}" and m == "GET":
        return j({**GROUP, "roles": ROLES})
    if p == f"/groups/{GID}" and m == "PUT":
        return j({**GROUP, **json.loads(req.content)})
    if p == f"/groups/{GID}/roles":
        return j(ROLES)
    if p == f"/groups/{GID}/permissions":
        return j([{"name": k, "displayName": k.replace("group-", "").replace("-", " ").title(), "allowedToAdd": True}
                  for k in ROLES[1]["permissions"] + ["group-roles-manage", "group-data-manage"]])
    if p == f"/groups/{GID}/members":
        off, n = int(req.url.params.get("offset", 0)), int(req.url.params.get("n", 100))
        return j(MEMBERS[off:off + n])
    if re.fullmatch(rf"/groups/{GID}/members/usr_[^/]+", p) and m == "GET":
        u = p.rsplit("/", 1)[1]
        mm = next((x for x in MEMBERS if x["userId"] == u), None)
        return j(mm) if mm else j({"error": {"message": "not found"}}, 404)
    if p == f"/groups/{GID}/bans":
        off = int(req.url.params.get("offset", 0))
        return j([] if off else [{**member(100 + i), "bannedAt": "2026-09-0%dT10:00:00Z" % (i + 1)} for i in range(4)])
    if p == f"/groups/{GID}/requests":
        return j([] if int(req.url.params.get("offset", 0)) else [member(200 + i) for i in range(3)])
    if p == f"/groups/{GID}/invites":
        return j([] if int(req.url.params.get("offset", 0)) else [member(300)])
    if p == f"/groups/{GID}/instances":
        return j([{"instanceId": "12345~group(x)", "memberCount": 7,
                   "location": f"wrld_abc:12345~group({GID})~groupAccessType(plus)~region(eu)",
                   "world": {"name": "The Great Pug", "thumbnailImageUrl": ""}}])
    if p == f"/groups/{GID}/auditLogTypes":
        return j(["group.user.ban", "group.member.role.assign", "group.member.join"])
    if p == f"/groups/{GID}/auditLogs":
        return j({"results": [
            {"id": f"gaud_{i}", "created_at": f"2026-10-0{1 + i % 2}T1{i}:00:00Z", "actorId": uid(3),
             "actorDisplayName": "Dmitri", "targetId": uid(i), "eventType": ["group.user.ban", "group.member.join",
                                                                              "group.member.role.assign"][i % 3],
             "description": "Beispiel-Eintrag", "data": {"roleId": "grol_vip"}} for i in range(8)],
            "hasNext": False, "totalCount": 8})
    if p == f"/groups/{GID}/announcement":
        return j({"title": "Event am Samstag", "text": "Treffpunkt 20 Uhr in der Lobby.",
                  "createdAt": "2026-10-01T18:00:00Z"})
    if p == f"/groups/{GID}/posts":
        return j({"posts": [{"id": "not_1", "title": "Willkommen", "text": "Schön, dass du da bist!",
                             "visibility": "group", "createdAt": "2026-09-20T12:00:00Z"}], "total": 1})
    if p == "/auth/user/playermoderations":
        return j([])
    if p.startswith("/instances/"):
        return j({"capacity": 32, "userCount": 7, "ownerId": GID, "world": {"name": "The Great Pug"}})
    if p in (f"/calendar/{GID}", f"/calendar/{GID}/next") and m == "GET":
        ev = {"id": "cal_1", "title": "Spieleabend", "description": "Wir spielen zusammen.", "category": "gaming",
              "accessType": "group", "startsAt": "2099-01-01T19:00:00.000Z", "endsAt": "2099-01-01T21:00:00.000Z",
              "languages": ["deu"], "platforms": ["standalonewindows"], "interestedUserCount": 4}
        return j(ev if p.endswith("/next") else {"results": [ev], "totalCount": 1, "hasNext": False})
    if p == "/file/image" and m == "POST":
        return j({"id": "file_00000000-0000-0000-0000-000000000001", "versions": []})
    if p == "/files":
        return j([{"id": "file_00000000-0000-0000-0000-000000000002",
                   "versions": [{"version": 1, "file": {"url": "https://api.vrchat.cloud/api/1/file/x/1/file"}}]}])
    if m in ("POST", "PUT", "DELETE"):
        return j({"ok": True})
    if not p.startswith("/"):
        return httpx.Response(404)
    return httpx.Response(404, json={"error": {"message": "unbekannt in FakeAPI", "status_code": 404}})
