"""VRChat Group Manager."""
import os
import re
from pathlib import Path

CONTACT = "https://github.com/Kasunya"  # Kontakt für VRChat (Pflichtangabe im User-Agent)


def _read_version() -> str:
    try:
        from ._version import __version__  # vom Build erzeugt (build.ps1)
        return __version__
    except ImportError:
        pass
    try:  # Start aus dem Quellcode: zentrale Quelle ist pyproject.toml
        text = (Path(__file__).resolve().parents[2] / "pyproject.toml").read_text(encoding="utf-8")
        m = re.search(r'^version\s*=\s*"([^"]+)"', text, re.M)
        if m:
            return m.group(1)
    except OSError:
        pass
    return "0.0.0"


def _read_channel() -> str:
    """Build-Kanal: "stable" (normale Version) oder "beta" (separate Testversion, build.ps1 -Beta)."""
    env = os.environ.get("VRCGM_CHANNEL")
    if env:
        return env
    import sys
    if not getattr(sys, "frozen", False):
        return "stable"  # Quellcode/Tests sind immer "stable" – nur die gebaute EXE trägt den Kanal
    try:
        from ._build import CHANNEL  # vom Build erzeugt (build.ps1)
        return CHANNEL
    except ImportError:
        return "stable"


__version__ = _read_version()
CHANNEL = _read_channel()
IS_BETA = CHANNEL == "beta"

# Die Beta ist vollständig getrennt: eigener Name, eigene Daten, eigener Mutex, eigene EXE.
APP_NAME = "VRChat Group Manager" + (" Beta" if IS_BETA else "")
APP_ID = "VRChatGroupManager" + ("Beta" if IS_BETA else "")
DISPLAY_VERSION = __version__ + ("-beta" if IS_BETA else "")
USER_AGENT = f"VRChatGroupManager/{DISPLAY_VERSION} {CONTACT}"
