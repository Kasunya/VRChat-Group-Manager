"""Rechteprüfung vor jeder Aktion: Gruppen-Permissions + Rollenhierarchie.

Grundsätze:
- Rechte kommen ausschließlich aus der API (``/users/{id}/groups/permissions`` bzw. ``myMember.permissions``).
  Niemals "Owner = alles erlaubt" annehmen.
- Rollenhierarchie: kleinere ``order`` = höhere Rolle. Man kann nur Mitglieder mit niedrigerer Rolle
  moderieren und nur Rollen unterhalb der eigenen höchsten Rolle vergeben.
- Der Server bleibt die letzte Instanz; ein 403 wird trotzdem sauber gemeldet.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

from ..i18n import has_text, tr
from . import fields as F
from .actions import ACTIONS, NA

INF = float("inf")

# Bekannte Gruppenrechte (Anzeigenamen im Textkatalog unter ``perm.<name>``)
KNOWN_PERMISSIONS = (
    "group-announcement-manage", "group-audit-view", "group-bans-manage", "group-calendar-manage", "group-data-manage",
    "group-default-role-manage", "group-galleries-manage", "group-instance-manage", "group-instance-moderate",
    "group-invites-manage", "group-members-manage", "group-members-remove", "group-members-viewall",
    "group-roles-assign", "group-roles-manage",
)

MANAGEMENT_PERMISSIONS = {"*", "group-bans-manage", "group-members-remove", "group-members-manage",
                          "group-roles-assign", "group-roles-manage", "group-data-manage", "group-audit-view",
                          "group-invites-manage", "group-announcement-manage", "group-instance-moderate"}


def permission_label(perm: str, catalog: dict | None = None) -> str:
    """Übersetzter Name; unbekannte Rechte mit dem (englischen) Namen aus der API."""
    if has_text(f"perm.{perm}"):
        return tr(f"perm.{perm}")
    if catalog and catalog.get(perm):
        return catalog[perm]
    return perm


def has_management(perms: Iterable[str]) -> bool:
    return bool(MANAGEMENT_PERMISSIONS.intersection(perms or []))


@dataclass
class Check:
    allowed: bool
    reason: str = ""

    def __bool__(self) -> bool:
        return self.allowed


@dataclass
class GroupContext:
    """Was der eingeloggte Account in der geöffneten Gruppe darf."""

    permissions: set[str] = field(default_factory=set)
    my_user_id: str = ""
    owner_id: str = ""
    my_role_ids: list[str] = field(default_factory=list)
    roles: dict[str, dict] = field(default_factory=dict)  # roleId -> Rolle
    catalog: dict[str, str] = field(default_factory=dict)  # Permission -> Anzeigename

    def has(self, perm: str) -> bool:
        return "*" in self.permissions or perm in self.permissions

    def role_order(self, role_id: str) -> float:
        r = self.roles.get(role_id)
        if not r or r.get("defaultRole"):
            return INF
        o = r.get("order")
        return float(o) if isinstance(o, (int, float)) else INF

    def rank_of(self, role_ids: Iterable[str], user_id: str = "") -> float:
        if user_id and self.owner_id and user_id == self.owner_id:
            return -1.0  # Owner steht in VRChat über allen Rollen
        return min((self.role_order(r) for r in role_ids or []), default=INF)

    @property
    def my_rank(self) -> float:
        return self.rank_of(self.my_role_ids, self.my_user_id)

    def missing(self, perm: str) -> Check:
        return Check(False, tr("perm.missing", perm=permission_label(perm, self.catalog)))

    def check(self, action_key: str, target: dict | None = None, role_id: str = "") -> Check:
        """Prüft eine Aktion. ``target`` ist ein Gruppenmitglied (dict) oder None."""
        action = ACTIONS[action_key]
        if action.kind == NA:
            return Check(False, tr("perm.not_available", desc=action.description))
        if action.permission and not self.has(action.permission):
            return self.missing(action.permission)
        if action.targets_member and target is not None:
            tid = F.member_user_id(target) or F.user_id(target)
            if tid and tid == self.my_user_id:
                return Check(False, tr("perm.self"))
            if tid and self.owner_id and tid == self.owner_id:
                return Check(False, tr("perm.owner"))
            target_rank = self.rank_of(F.member_role_ids(target), tid)
            if not self.my_rank < target_rank:
                return Check(False, tr("perm.hierarchy_member"))
        if role_id and action_key in ("role_assign", "role_remove", "role_manage"):
            role = self.roles.get(role_id) or {}
            if role.get("defaultRole"):
                if action_key == "role_manage":
                    if not self.has("group-default-role-manage"):
                        return self.missing("group-default-role-manage")
                    return Check(True)
                return Check(False, tr("perm.default_role"))
            if not self.my_rank < self.role_order(role_id) and self.role_order(role_id) != INF:
                return Check(False, tr("perm.hierarchy_role"))
        return Check(True)
