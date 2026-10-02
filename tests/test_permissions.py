from vrcgm.core.permissions import GroupContext

ROLES = {
    "grol_admin": {"id": "grol_admin", "name": "Admin", "order": 0},
    "grol_mod": {"id": "grol_mod", "name": "Moderator", "order": 1},
    "grol_vip": {"id": "grol_vip", "name": "VIP", "order": 2},
    "grol_member": {"id": "grol_member", "name": "Member", "order": 3, "defaultRole": True},
}


def ctx(perms, my_roles=("grol_mod",), owner="usr_owner"):
    return GroupContext(permissions=set(perms), my_user_id="usr_me", owner_id=owner,
                        my_role_ids=list(my_roles), roles=ROLES)


def member(uid, *roles):
    return {"userId": uid, "roleIds": list(roles)}


def test_missing_permission_disables_with_tooltip():
    c = ctx(["group-members-remove"])
    chk = c.check("group_ban", member("usr_x"))
    assert not chk
    assert chk.reason == "Dafür fehlt deiner Rolle die Berechtigung „Bans verwalten“."


def test_star_permission_grants_everything_but_hierarchy_still_applies():
    c = ctx(["*"])
    assert c.check("group_ban", member("usr_x", "grol_vip"))
    assert not c.check("group_ban", member("usr_y", "grol_admin"))
    assert not c.check("group_ban", member("usr_z", "grol_mod"))  # gleich hoch


def test_owner_is_never_assumed_to_have_permissions():
    c = GroupContext(permissions=set(), my_user_id="usr_owner", owner_id="usr_owner", roles=ROLES)
    assert not c.check("group_kick", member("usr_x"))


def test_cannot_target_owner_or_self():
    c = ctx(["*"], my_roles=("grol_admin",))
    assert "Owner" in c.check("group_kick", member("usr_owner")).reason
    assert "selbst" in c.check("group_kick", member("usr_me")).reason


def test_member_without_roles_is_lowest():
    c = ctx(["group-bans-manage"])
    assert c.check("group_ban", member("usr_x"))
    assert c.check("group_ban", member("usr_x", "grol_member"))


def test_role_assignment_hierarchy():
    c = ctx(["group-roles-assign"])
    assert c.check("role_assign", member("usr_x"), role_id="grol_vip")
    assert not c.check("role_assign", member("usr_x"), role_id="grol_admin")
    assert not c.check("role_assign", member("usr_x"), role_id="grol_mod")
    assert not c.check("role_assign", member("usr_x"), role_id="grol_member")


def test_not_available_action():
    c = ctx(["*"])
    chk = c.check("instance_kick")
    assert not chk and "NICHT VERFÜGBAR" in chk.reason


def test_personal_actions_need_no_group_permission():
    assert ctx([]).check("block")
    assert ctx([]).check("warn")
