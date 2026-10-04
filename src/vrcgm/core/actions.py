"""Kennzeichnung aller Aktionen: VRCHAT API / LOCAL / NICHT VERFÜGBAR.

Strikt getrennt: persönlicher User-Block ≠ Instanz-Moderation ≠ Group Kick ≠ Group Ban ≠ lokale Warnung.
Bezeichnungen und Beschreibungen stehen im Textkatalog (``action.<key>`` / ``action.<key>.desc``).
"""
from __future__ import annotations

from dataclasses import dataclass

from ..i18n import tr

# Interne Kennungen (werden so auch in der Moderationshistorie gespeichert – nicht übersetzen)
API = "VRCHAT API"
LOCAL = "LOCAL"
NA = "NICHT VERFÜGBAR"


@dataclass(frozen=True)
class Action:
    key: str
    kind: str
    permission: str = ""       # benötigtes Gruppenrecht (leer = keins)
    targets_member: bool = False  # Rollenhierarchie gegenüber dem Ziel prüfen
    destructive: bool = False
    needs_reason: bool = False

    @property
    def label(self) -> str:
        return tr(f"action.{self.key}")

    @property
    def description(self) -> str:
        return tr(f"action.{self.key}.desc")


_ACTIONS = [
    # ---- LOCAL
    Action("warn", LOCAL, needs_reason=True),
    Action("note", LOCAL, needs_reason=True),
    Action("ban_reason", LOCAL),
    # ---- GRUPPE (VRChat API)
    Action("group_kick", API, "group-members-remove", True, True, True),
    Action("group_ban", API, "group-bans-manage", True, True, True),
    Action("group_unban", API, "group-bans-manage", False, True),
    Action("role_assign", API, "group-roles-assign", True),
    Action("role_remove", API, "group-roles-assign", True, True),
    Action("role_manage", API, "group-roles-manage"),
    Action("request_respond", API, "group-members-manage"),
    Action("invite_manage", API, "group-invites-manage"),
    Action("announcement_manage", API, "group-announcement-manage"),
    Action("audit_view", API, "group-audit-view"),
    Action("group_edit", API, "group-data-manage"),
    Action("bans_view", API, "group-bans-manage"),
    Action("group_image_upload", API, "group-data-manage"),
    Action("event_manage", API, "group-calendar-manage"),
    # ---- PERSÖNLICH (VRChat API, nur eigener Account)
    Action("block", API, destructive=True),
    Action("unblock", API),
    Action("mute", API),
    Action("unmute", API),
    # ---- NICHT VERFÜGBAR
    Action("instance_kick", NA),
    Action("group_privacy", NA),
]

ACTIONS: dict[str, Action] = {a.key: a for a in _ACTIONS}
