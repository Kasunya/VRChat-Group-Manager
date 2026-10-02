"""VRChat Group Manager."""
from pathlib import Path
import re

APP_NAME = "VRChat Group Manager"
APP_ID = "VRChatGroupManager"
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


__version__ = _read_version()
USER_AGENT = f"VRChatGroupManager/{__version__} {CONTACT}"
