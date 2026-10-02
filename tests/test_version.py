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
    guids = re.findall(r'#define AppIdGuid "\{([^}]+)\}"', iss)
    assert app_id in guids  # normale Version behält ihren AppId (Updates funktionieren weiter)
    assert len(set(guids)) == 2  # Beta hat einen eigenen AppId
    assert "AppId={{#AppIdGuid}" in iss


def _channel_info(channel: str) -> dict:
    """Startet einen frischen Python-Prozess im gewünschten Kanal und liest Namen/Pfade aus."""
    import json
    import os
    import subprocess
    import sys
    code = ("import json, vrcgm; from vrcgm.storage import paths; "
            "print(json.dumps({'id': vrcgm.APP_ID, 'name': vrcgm.APP_NAME, 'ua': vrcgm.USER_AGENT, "
            "'data': str(paths.data_dir()), 'local': str(paths.local_dir())}))")
    env = {**os.environ, "VRCGM_CHANNEL": channel, "PYTHONPATH": str(ROOT / "src")}
    env.pop("VRCGM_DATA_DIR", None)
    out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def test_beta_is_fully_separated_from_stable():
    stable, beta = _channel_info("stable"), _channel_info("beta")
    assert stable["id"] == "VRChatGroupManager" and beta["id"] == "VRChatGroupManagerBeta"
    assert beta["name"].endswith("Beta") and not stable["name"].endswith("Beta")
    assert stable["data"] != beta["data"] and stable["local"] != beta["local"]
    assert stable["data"].endswith("VRChatGroupManager") and beta["data"].endswith("VRChatGroupManagerBeta")
    assert "-beta " in beta["ua"] and "-beta" not in stable["ua"]
