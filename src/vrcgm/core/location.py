"""Location-Parser (aus ``vrc_core.parse_location`` übernommen und erweitert).

Beispiel: ``wrld_x:12345~group(grp_x)~groupAccessType(members)~region(eu)``
"""
from __future__ import annotations

import re

GROUP_ACCESS = {"members": "Group", "plus": "Group+", "public": "Group Public"}
KNOWN_REGIONS = ("US", "USE", "USW", "EU", "JP")
_TAG_RE = re.compile(r"^([A-Za-z+]+)(?:\((.*)\))?$")


def parse_location(loc: str | None) -> dict:
    out = {"raw": loc or "", "world_id": "", "instance_id": "", "name": "", "type": "", "region": "",
           "owner_id": "", "group_id": "", "group_access": "", "can_request_invite": False,
           "strict": False, "valid": False}
    if not loc or ":" not in loc or not loc.startswith("wrld_"):
        out["type"] = loc or ""  # offline / private / traveling
        return out
    world, _, inst = loc.partition(":")
    parts = inst.split("~")
    tags: dict[str, str] = {}
    for p in parts[1:]:
        m = _TAG_RE.match(p)
        if m:
            tags[m.group(1)] = m.group(2) or ""
    out.update(world_id=world, instance_id=inst, name=parts[0], valid=True,
               region=(tags.get("region") or "us").upper(),
               can_request_invite="canRequestInvite" in tags, strict="strict" in tags)
    if "group" in tags:
        out.update(group_id=tags["group"], group_access=tags.get("groupAccessType", ""),
                   type=GROUP_ACCESS.get(tags.get("groupAccessType", ""), "Group"))
    elif "hidden" in tags:
        out.update(type="Friends+", owner_id=tags["hidden"])
    elif "friends" in tags:
        out.update(type="Friends", owner_id=tags["friends"])
    elif "private" in tags:
        out.update(type="Invite+" if "canRequestInvite" in tags else "Invite", owner_id=tags["private"])
    else:
        out["type"] = "Public"
    return out


def region_label(code: str) -> str:
    code = (code or "").upper()
    if code in KNOWN_REGIONS:
        from ..i18n import tr
        return tr(f"region.{code}")
    return code or "–"
