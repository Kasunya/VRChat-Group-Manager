from vrcgm.core.location import parse_location


def test_group_instance():
    p = parse_location("wrld_abc:12345~group(grp_x)~groupAccessType(plus)~region(eu)")
    assert p["valid"] and p["world_id"] == "wrld_abc" and p["name"] == "12345"
    assert p["group_id"] == "grp_x" and p["type"] == "Group+" and p["region"] == "EU"


def test_group_public_and_members():
    assert parse_location("wrld_a:1~group(grp_x)~groupAccessType(public)")["type"] == "Group Public"
    assert parse_location("wrld_a:1~group(grp_x)~groupAccessType(members)")["type"] == "Group"


def test_friends_hidden_private():
    assert parse_location("wrld_a:1~hidden(usr_o)~region(jp)") | {} and \
        parse_location("wrld_a:1~hidden(usr_o)")["type"] == "Friends+"
    f = parse_location("wrld_a:1~friends(usr_o)")
    assert f["type"] == "Friends" and f["owner_id"] == "usr_o"
    assert parse_location("wrld_a:1~private(usr_o)")["type"] == "Invite"
    p = parse_location("wrld_a:1~private(usr_o)~canRequestInvite~region(use)")
    assert p["type"] == "Invite+" and p["can_request_invite"] and p["region"] == "USE"


def test_public_default_region():
    p = parse_location("wrld_a:99")
    assert p["type"] == "Public" and p["region"] == "US"


def test_invalid_locations():
    for loc in ("", None, "offline", "private", "traveling"):
        p = parse_location(loc)
        assert not p["valid"]
    assert parse_location("traveling")["type"] == "traveling"


def test_nonce_and_strict_ignored():
    p = parse_location("wrld_a:5~hidden(usr_o)~region(eu)~nonce(abc-def)~strict")
    assert p["type"] == "Friends+" and p["strict"] and p["region"] == "EU"
