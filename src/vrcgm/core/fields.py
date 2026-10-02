"""Zentrale, robuste Feldzugriffe auf VRChat-JSON-Antworten.

API-Antworten werden als dict verarbeitet. Felder können fehlen, ``null`` sein oder
(selten) umbenannt werden – deshalb laufen alle Zugriffe über diese Funktionen.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any


def get(d: Any, *keys: str, default: Any = "") -> Any:
    """Erster vorhandener, nicht-leerer Wert aus mehreren möglichen Feldnamen.
    Unterstützt Punkt-Pfade (``"user.displayName"``)."""
    if not isinstance(d, dict):
        return default
    for key in keys:
        cur: Any = d
        for part in key.split("."):
            if isinstance(cur, dict) and part in cur:
                cur = cur[part]
            else:
                cur = None
                break
        if cur not in (None, "", [], {}):
            return cur
    return default


def as_list(v: Any) -> list:
    return v if isinstance(v, list) else []


def parse_dt(value: Any) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def fmt_dt(value: Any, with_time: bool = True) -> str:
    dt = parse_dt(value) if not isinstance(value, datetime) else value
    if not dt:
        return "–"
    if dt.tzinfo:
        dt = dt.astimezone()
    from ..i18n import tr
    return dt.strftime(tr("fmt.datetime") if with_time else tr("fmt.date"))


# ---------------------------------------------------------------- User
def user_id(u: dict) -> str:
    return get(u, "id", "userId")


def user_name(u: dict) -> str:
    return get(u, "displayName", "display_name", "username", default=user_id(u) or "?")


def user_icon(u: dict) -> str:
    """Kleines rundes Profilbild (wie VRCX: userIcon > profilePicOverrideThumbnail > Avatar-Thumbnail)."""
    return get(u, "userIcon", "iconUrl", "profilePicOverrideThumbnail", "profilePicOverride",
               "currentAvatarThumbnailImageUrl", "thumbnailUrl", "imageUrl")


def user_banner(u: dict) -> str:
    """Großes Bannerbild (VRCX: profilePicOverride > currentAvatarImageUrl)."""
    return get(u, "profilePicOverride", "currentAvatarImageUrl", "bannerUrl", "currentAvatarThumbnailImageUrl")


TRUST_RANKS = (("system_trust_veteran", "Trusted User", "trust_trusted"),
               ("system_trust_trusted", "Known User", "trust_known"),
               ("system_trust_known", "User", "trust_user"),
               ("system_trust_basic", "New User", "trust_new"))


def trust_rank(u: dict) -> tuple[str, str]:
    tags = as_list(get(u, "tags", default=[]))
    for tag, label, token in TRUST_RANKS:
        if tag in tags:
            return label, token
    return "Visitor", "trust_visitor"


def user_languages(u: dict) -> list[str]:
    return [t[9:] for t in as_list(get(u, "tags", default=[])) if str(t).startswith("language_")]


def user_status(u: dict) -> str:
    return str(get(u, "status", default="offline")).lower()


# ---------------------------------------------------------------- Gruppenmitglied
def member_user_id(m: dict) -> str:
    return get(m, "userId", "user.id")


def member_user(m: dict) -> dict:
    u = get(m, "user", default={})
    return u if isinstance(u, dict) else {}


def member_name(m: dict) -> str:
    return get(m, "user.displayName", "displayName", default=member_user_id(m) or "?")


def member_icon(m: dict) -> str:
    return user_icon(member_user(m)) or get(m, "user.iconUrl", "user.thumbnailUrl")


def member_role_ids(m: dict) -> list[str]:
    return as_list(get(m, "roleIds", default=[])) + [r for r in as_list(get(m, "mRoleIds", default=[]))
                                                     if r not in as_list(get(m, "roleIds", default=[]))]


# ---------------------------------------------------------------- Gruppe
def group_id(g: dict) -> str:
    """Bei /users/{id}/groups ist ``id`` die Mitgliedschafts-ID, die Gruppen-ID steht in ``groupId``."""
    gid = get(g, "groupId")
    if gid:
        return gid
    i = get(g, "id")
    return i if str(i).startswith("grp_") else ""


def group_name(g: dict) -> str:
    return get(g, "name", default=group_id(g) or "?")


def group_code(g: dict) -> str:
    code, disc = get(g, "shortCode"), get(g, "discriminator")
    return f"{code}.{disc}" if code and disc else code
