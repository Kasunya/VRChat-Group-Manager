import re
from pathlib import Path

import vrcgm

ROOT = Path(__file__).parents[1]


def test_version_from_pyproject():
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert vrcgm.__version__ == re.search(r'^version\s*=\s*"([^"]+)"', text, re.M).group(1)


def test_user_agent_format():
    # Community-Doku: "<application-name>/<application-version> <contact_url>"
    assert re.fullmatch(r"VRChatGroupManager/\d+\.\d+\.\d+\S* https?://\S+", vrcgm.USER_AGENT)


def test_scripts_with_non_ascii_have_utf8_bom():
    """Windows PowerShell 5.1 und Inno Setup lesen UTF-8 nur mit BOM korrekt (sonst Parserfehler/Umlautsalat)."""
    for name in ("build.ps1", "installer/vrcgm.iss"):
        raw = (ROOT / name).read_bytes()
        if any(b > 127 for b in raw):
            assert raw.startswith(b"\xef\xbb\xbf"), f"{name} braucht UTF-8 mit BOM"


def test_installer_app_id_matches_pyproject():
    app_id = re.search(r'app_id\s*=\s*"\{([^}]+)\}"', (ROOT / "pyproject.toml").read_text(encoding="utf-8")).group(1)
    iss = (ROOT / "installer" / "vrcgm.iss").read_text(encoding="utf-8-sig")
    assert "AppId={{" + app_id + "}" in iss
