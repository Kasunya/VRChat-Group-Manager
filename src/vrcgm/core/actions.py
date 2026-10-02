"""Kennzeichnung aller Aktionen: VRCHAT API / LOCAL / NICHT VERFÜGBAR.

Strikt getrennt: persönlicher User-Block ≠ Instanz-Moderation ≠ Group Kick ≠ Group Ban ≠ lokale Warnung.
"""
from __future__ import annotations

from dataclasses import dataclass

API = "VRCHAT API"
LOCAL = "LOCAL"
NA = "NICHT VERFÜGBAR"


@dataclass(frozen=True)
class Action:
    key: str
    kind: str
    label: str
    description: str
    permission: str = ""       # benötigtes Gruppenrecht (leer = keins)
    targets_member: bool = False  # Rollenhierarchie gegenüber dem Ziel prüfen
    destructive: bool = False
    needs_reason: bool = False


_ACTIONS = [
    # ---- LOCAL
    Action("warn", LOCAL, "Warnen", "Lokale Warnung. Wird nur in diesem Tool gespeichert, VRChat erfährt davon nichts.",
           needs_reason=True),
    Action("note", LOCAL, "Notiz", "Lokale Notiz zum User. Nur in diesem Tool gespeichert.", needs_reason=True),
    Action("ban_reason", LOCAL, "Ban-Grund", "Lokal gespeicherter Grund zu einem Gruppen-Ban."),
    # ---- GRUPPE (VRChat API)
    Action("group_kick", API, "Aus Gruppe entfernen",
           "Entfernt den User aus der GRUPPE (DELETE /groups/{groupId}/members/{userId}). "
           "Das ist KEIN Kick aus einer Instanz.", "group-members-remove", True, True, True),
    Action("group_ban", API, "Gruppen-Ban", "Bannt den User aus der Gruppe (POST /groups/{groupId}/bans).",
           "group-bans-manage", True, True, True),
    Action("group_unban", API, "Gruppen-Ban aufheben", "Hebt den Gruppen-Ban auf (DELETE /groups/{groupId}/bans/{userId}).",
           "group-bans-manage", False, True),
    Action("role_assign", API, "Rolle zuweisen", "PUT /groups/{groupId}/members/{userId}/roles/{roleId}",
           "group-roles-assign", True),
    Action("role_remove", API, "Rolle entziehen", "DELETE /groups/{groupId}/members/{userId}/roles/{roleId}",
           "group-roles-assign", True, True),
    Action("role_manage", API, "Rollen verwalten", "Rollen erstellen, bearbeiten, löschen, sortieren (/groups/{groupId}/roles).",
           "group-roles-manage"),
    Action("request_respond", API, "Beitrittsanfragen bearbeiten", "PUT /groups/{groupId}/requests/{userId}",
           "group-members-manage"),
    Action("invite_manage", API, "Einladungen verwalten", "GET/POST /groups/{groupId}/invites, DELETE …/invites/{userId}",
           "group-invites-manage"),
    Action("announcement_manage", API, "Ankündigungen/Posts verwalten",
           "/groups/{groupId}/announcement und /groups/{groupId}/posts", "group-announcement-manage"),
    Action("audit_view", API, "Audit-Log ansehen", "GET /groups/{groupId}/auditLogs", "group-audit-view"),
    Action("group_edit", API, "Gruppe bearbeiten", "PUT /groups/{groupId}", "group-data-manage"),
    Action("bans_view", API, "Bans ansehen", "GET /groups/{groupId}/bans", "group-bans-manage"),
    # ---- PERSÖNLICH (VRChat API, nur eigener Account)
    Action("block", API, "Blockieren", "Persönlicher Block, betrifft NUR deinen Account (POST /auth/user/playermoderations).",
           destructive=True),
    Action("unblock", API, "Entblocken", "Block aufheben (PUT /auth/user/unplayermoderate)."),
    Action("mute", API, "Stummschalten", "Persönliches Stummschalten, betrifft NUR deinen Account."),
    Action("unmute", API, "Entmuten", "Stummschaltung aufheben (PUT /auth/user/unplayermoderate)."),
    # ---- NICHT VERFÜGBAR
    Action("instance_kick", NA, "Aus Instanz kicken",
           "VRChat API unterstützt diese Aktion derzeit nicht direkt. Instanz-Kicks gehen nur im Spiel über das "
           "Gruppen-Moderationsmenü."),
    Action("group_privacy", NA, "Privatsphäre ändern",
           "Das Feld 'privacy' ist laut Spezifikation nicht Teil von PUT /groups/{groupId} (UpdateGroupRequest)."),
    Action("group_image_upload", NA, "Icon/Banner hochladen",
           "Für Gruppen-Icons/-Banner gibt es keinen dokumentierten Upload-Zweck (ImagePurpose). "
           "Vorhandene Datei-IDs (file_…) können gesetzt werden."),
]

ACTIONS: dict[str, Action] = {a.key: a for a in _ACTIONS}
