"""Updates über GitHub Releases: Kanalwahl, Versionsvergleich, Download mit Prüfsumme."""
import hashlib

import httpx
import pytest

from vrcgm import updater


def rel(tag, assets, prerelease=False, draft=False, body="Änderungen"):
    return {"tag_name": tag, "prerelease": prerelease, "draft": draft, "body": body,
            "html_url": f"https://github.com/{updater.GITHUB_REPO}/releases/tag/{tag}",
            "assets": [{"name": n, "size": 3, "digest": "sha256:" + hashlib.sha256(b"abc").hexdigest(),
                        "browser_download_url": f"https://github.com/{updater.GITHUB_REPO}/releases/download/{tag}/{n}"}
                       for n in assets]}


RELEASES = [
    rel("v1.2.0-beta", ["VRChatGroupManager-Beta-Setup-1.2.0.exe"], prerelease=True),
    rel("v1.1.5", ["VRChatGroupManager-Setup-1.1.5.exe", "VRChatGroupManager-Beta-Setup-1.1.5.exe"]),
    rel("v1.3.0", ["VRChatGroupManager-Setup-1.3.0.exe"], draft=True),
    rel("v1.1.4", ["VRChatGroupManager-Setup-1.1.4.exe"]),
]


def test_parse_version():
    assert updater.parse_version("v1.2.3") == (1, 2, 3)
    assert updater.parse_version("1.10.0-beta") == (1, 10, 0)
    assert updater.parse_version("1.10.0") > updater.parse_version("1.9.9")
    assert updater.parse_version("quatsch") == (0,)


def test_stable_ignores_prerelease_and_drafts():
    info = updater.pick_update(RELEASES, current="1.1.4", beta=False)
    assert info.version == "1.1.5" and info.asset_name == "VRChatGroupManager-Setup-1.1.5.exe"
    assert info.sha256 == hashlib.sha256(b"abc").hexdigest() and info.notes == "Änderungen"


def test_beta_takes_newest_beta_asset():
    info = updater.pick_update(RELEASES, current="1.1.4", beta=True)
    assert info.version == "1.2.0" and info.asset_name == "VRChatGroupManager-Beta-Setup-1.2.0.exe"


def test_no_update_when_current_is_newest():
    assert updater.pick_update(RELEASES, current="1.1.5", beta=False) is None
    assert updater.pick_update([], current="1.0.0", beta=False) is None


def test_check_handles_missing_repo():
    transport = httpx.MockTransport(lambda req: httpx.Response(404, json={"message": "Not Found"}))
    assert updater.check(transport) is None


def _info(digest_ok=True, url=None):
    data = b"abc"
    return updater.UpdateInfo(version="9.9.9", notes="", page_url=updater.RELEASES_PAGE,
                              asset_name="VRChatGroupManager-Setup-9.9.9.exe",
                              asset_url=url or "https://github.com/x/y/releases/download/v9.9.9/a.exe", size=len(data),
                              sha256=hashlib.sha256(data if digest_ok else b"other").hexdigest())


def test_download_verifies_checksum(tmp_path):
    transport = httpx.MockTransport(lambda req: httpx.Response(200, content=b"abc"))
    seen = []
    path = updater.download(_info(), tmp_path, lambda d, t: seen.append((d, t)), transport=transport)
    assert path.read_bytes() == b"abc" and seen[-1] == (3, 3)
    with pytest.raises(updater.UpdateError):
        updater.download(_info(digest_ok=False), tmp_path / "x", transport=transport)
    assert not list((tmp_path / "x").glob("*.exe")) and not list((tmp_path / "x").glob("*.part"))


def test_download_refuses_foreign_host(tmp_path):
    transport = httpx.MockTransport(lambda req: httpx.Response(200, content=b"abc"))
    with pytest.raises(updater.UpdateError):
        updater.download(_info(url="https://evil.example.com/a.exe"), tmp_path, transport=transport)


def test_source_run_never_installs():
    assert updater.can_install() is False  # Tests laufen aus dem Quellcode
