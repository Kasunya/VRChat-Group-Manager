"""Unit-Tests der API-Schicht mit gemockter VRChat-API (httpx.MockTransport)."""
import base64
import json

import httpx
import pytest

from vrcgm.api import VRChatApi, VRCClient
from vrcgm.api.client import cookie_allowed
from vrcgm.api.errors import (ApiError, Forbidden, InvalidCredentials, NetworkError, NotFound, RateLimited,
                              SessionExpired)


class FakeClock:
    def __init__(self):
        self.t = 0.0
        self.sleeps = []

    def time(self):
        return self.t

    def sleep(self, s):
        self.sleeps.append(s)
        self.t += s


def make(handler, **kw):
    clock = FakeClock()
    c = VRCClient("Test/1.0 test", cookies={"auth": "authcookie_abc"}, transport=httpx.MockTransport(handler),
                  sleep=clock.sleep, clock=clock.time, **kw)
    return c, clock


def test_user_agent_and_cookie_sent():
    seen = {}

    def h(req):
        seen["ua"] = req.headers["User-Agent"]
        seen["cookie"] = req.headers.get("Cookie")
        return httpx.Response(200, json={"id": "usr_1"})
    c, _ = make(h)
    assert c.get("/users/usr_1") == {"id": "usr_1"}
    assert seen["ua"] == "Test/1.0 test"
    assert seen["cookie"] == "auth=authcookie_abc"


def test_pagination_collects_all_pages():
    calls = []

    def h(req):
        off, n = int(req.url.params["offset"]), int(req.url.params["n"])
        calls.append(off)
        total = 230
        return httpx.Response(200, json=[{"i": i} for i in range(off, min(off + n, total))])
    c, _ = make(h)
    out = c.paged("/groups/grp_x/members")
    assert len(out) == 230
    assert calls == [0, 100, 200]


def test_pagination_with_results_object():
    def h(req):
        off = int(req.url.params["offset"])
        return httpx.Response(200, json={"results": [{"i": 1}] * (100 if off == 0 else 5)})
    c, _ = make(h)
    assert len(c.paged("/x")) == 105


@pytest.mark.parametrize("status,exc", [(401, SessionExpired), (403, Forbidden), (404, NotFound)])
def test_error_mapping(status, exc):
    c, _ = make(lambda req: httpx.Response(status, json={"error": {"message": "nope", "status_code": status}}))
    with pytest.raises(exc) as ei:
        c.get("/groups/grp_x")
    assert ei.value.status == status


def test_error_texts_german():
    c, _ = make(lambda req: httpx.Response(401, json={"error": {"message": "\"Missing Credentials\""}}))
    with pytest.raises(SessionExpired) as ei:
        c.get("/auth/user")
    assert str(ei.value) == "VRChat Session abgelaufen. Bitte erneut anmelden."
    c, _ = make(lambda req: httpx.Response(403))
    with pytest.raises(Forbidden) as ei:
        c.request("DELETE", "/groups/g/members/u")
    assert "Keine Berechtigung" in str(ei.value)
    c, _ = make(lambda req: httpx.Response(404))
    with pytest.raises(NotFound) as ei:
        c.get("/users/x")
    assert str(ei.value) == "Objekt/User/Gruppe nicht gefunden."


def test_429_respects_retry_after_then_succeeds():
    n = {"i": 0}

    def h(req):
        n["i"] += 1
        if n["i"] == 1:
            return httpx.Response(429, headers={"Retry-After": "7"})
        return httpx.Response(200, json={"ok": True})
    c, clock = make(h)
    assert c.get("/x") == {"ok": True}
    assert 7 in clock.sleeps


def test_429_gives_up_with_rate_limit_error():
    c, clock = make(lambda req: httpx.Response(429, headers={"Retry-After": "2"}), max_retries=2)
    with pytest.raises(RateLimited) as ei:
        c.get("/x")
    assert str(ei.value) == "VRChat Rate Limit erreicht. Wartezeit wird eingehalten."
    assert clock.sleeps.count(2) == 2


def test_5xx_backoff_and_retry():
    n = {"i": 0}

    def h(req):
        n["i"] += 1
        return httpx.Response(502) if n["i"] < 3 else httpx.Response(200, json=[1])
    c, clock = make(h)
    assert c.get("/x") == [1]
    assert 2 in clock.sleeps and 4 in clock.sleeps


def test_5xx_not_retried_for_post():
    n = {"i": 0}

    def h(req):
        n["i"] += 1
        return httpx.Response(500)
    c, _ = make(h)
    with pytest.raises(ApiError) as ei:
        c.request("POST", "/groups/g/bans", json={"userId": "usr_1"})
    assert ei.value.status == 500 and n["i"] == 1


def test_network_error():
    def h(req):
        raise httpx.ConnectError("boom")
    c, _ = make(h, max_retries=1)
    with pytest.raises(NetworkError):
        c.get("/x")


def test_get_cache_and_reset_after_write():
    n = {"get": 0}

    def h(req):
        if req.method == "GET":
            n["get"] += 1
            return httpx.Response(200, json={"n": n["get"]})
        return httpx.Response(200, json={})
    c, _ = make(h)
    assert c.get("/a", cache_ttl=60) == {"n": 1}
    assert c.get("/a", cache_ttl=60) == {"n": 1}
    c.request("POST", "/b", json={})
    assert c.get("/a", cache_ttl=60) == {"n": 2}


def test_min_interval_queue():
    c, clock = make(lambda req: httpx.Response(200, json={}), min_interval=0.5)
    c.get("/a")
    c.get("/b")
    assert any(abs(s - 0.5) < 1e-9 for s in clock.sleeps)


def test_session_expired_callback():
    c, _ = make(lambda req: httpx.Response(401))
    hit = []
    c.on_session_expired = lambda: hit.append(1)
    with pytest.raises(SessionExpired):
        c.get("/groups/g")
    assert hit == [1]


def test_cookies_only_to_vrchat_hosts():
    assert cookie_allowed("https://api.vrchat.cloud/api/1/file/x")
    assert cookie_allowed("https://vrchat.com/home")
    assert not cookie_allowed("https://files.vrchat.cloud.evil.com/x")
    assert not cookie_allowed("https://d348imysud55la.cloudfront.net/x.png")


def test_image_redirect_does_not_leak_cookie():
    seen = []

    def h(req):
        seen.append((req.url.host, req.headers.get("Cookie")))
        if req.url.host == "api.vrchat.cloud":
            return httpx.Response(302, headers={"Location": "https://cdn.example.net/img.png"})
        return httpx.Response(200, content=b"PNG")
    c, _ = make(h)
    assert c.fetch_bytes("https://api.vrchat.cloud/api/1/image/file_x/1/256") == b"PNG"
    assert seen[0] == ("api.vrchat.cloud", "auth=authcookie_abc")
    assert seen[1] == ("cdn.example.net", None)


# ---------------------------------------------------------------- Login / Services
def test_login_basic_auth_and_2fa_and_cookie_capture():
    state = {}

    def h(req):
        if req.url.path.endswith("/auth/user"):
            auth = req.headers.get("Authorization")
            if auth:
                state["auth"] = base64.b64decode(auth.split()[1]).decode()
                return httpx.Response(200, json={"requiresTwoFactorAuth": ["emailOtp"]},
                                      headers={"Set-Cookie": "auth=authcookie_new; Path=/; HttpOnly"})
            return httpx.Response(200, json={"id": "usr_me", "displayName": "Me"})
        if req.url.path.endswith("/emailotp/verify"):
            assert json.loads(req.content) == {"code": "123456"}
            return httpx.Response(200, json={"verified": True},
                                  headers={"Set-Cookie": "twoFactorAuth=tfa_tok; Path=/; HttpOnly"})
        return httpx.Response(404)
    clock = FakeClock()
    c = VRCClient("T/1 t", transport=httpx.MockTransport(h), sleep=clock.sleep, clock=clock.time)
    api = VRChatApi(c)
    res = api.auth.login("me@mail.de", "p@ss:wort")
    assert res.needs_2fa and res.two_factor == ["emailOtp"]
    assert state["auth"] == "me%40mail.de:p%40ss%3Awort"
    assert c.cookies["auth"] == "authcookie_new"
    assert api.auth.verify_2fa("emailOtp", "123456")
    assert c.cookies["twoFactorAuth"] == "tfa_tok"
    assert api.auth.current_user()["id"] == "usr_me"


def test_login_wrong_password():
    clock = FakeClock()
    c = VRCClient("T/1 t", transport=httpx.MockTransport(lambda r: httpx.Response(401, json={
        "error": {"message": "Invalid Username/Email or Password"}})), sleep=clock.sleep, clock=clock.time)
    hit = []
    c.on_session_expired = lambda: hit.append(1)
    with pytest.raises(InvalidCredentials):
        VRChatApi(c).auth.login("a", "b")
    assert hit == []  # ein falsches Passwort ist kein Session-Ablauf


def test_expired_session_on_current_user():
    c, _ = make(lambda r: httpx.Response(401, json={"error": {"message": "Missing Credentials"}}))
    with pytest.raises(SessionExpired):
        VRChatApi(c).auth.current_user()


def test_group_endpoints_paths_and_bodies():
    seen = []

    def h(req):
        seen.append((req.method, req.url.path, json.loads(req.content) if req.content else None))
        return httpx.Response(200, json={})
    c, _ = make(h)
    api = VRChatApi(c)
    api.groups.ban("grp_1", "usr_2")
    api.groups.unban("grp_1", "usr_2")
    api.groups.kick("grp_1", "usr_2")
    api.groups.respond_request("grp_1", "usr_2", accept=False, block=True)
    api.groups.add_role("grp_1", "usr_2", "grol_3")
    api.playermod.moderate("usr_2", "block")
    api.playermod.unmoderate("usr_2", "mute")
    assert seen == [
        ("POST", "/api/1/groups/grp_1/bans", {"userId": "usr_2"}),
        ("DELETE", "/api/1/groups/grp_1/bans/usr_2", None),
        ("DELETE", "/api/1/groups/grp_1/members/usr_2", None),
        ("PUT", "/api/1/groups/grp_1/requests/usr_2", {"action": "reject", "block": True}),
        ("PUT", "/api/1/groups/grp_1/members/usr_2/roles/grol_3", None),
        ("POST", "/api/1/auth/user/playermoderations", {"moderated": "usr_2", "type": "block"}),
        ("PUT", "/api/1/auth/user/unplayermoderate", {"moderated": "usr_2", "type": "mute"}),
    ]


def test_missing_permission_403_on_ban():
    c, _ = make(lambda r: httpx.Response(403, json={"error": {"message": "You don't have permission"}}))
    with pytest.raises(Forbidden) as ei:
        VRChatApi(c).groups.ban("grp_1", "usr_2")
    assert "Gruppenrolle" in str(ei.value)
