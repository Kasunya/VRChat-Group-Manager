"""Updates über GitHub Releases (öffentliches Repo, keine Anmeldung nötig).

Ablauf: Releases abfragen -> passendes neueres Release für diesen Kanal finden -> Installer im Hintergrund laden und
prüfen (Größe + SHA-256 aus GitHub) -> auf Wunsch still installieren und die App neu starten.

Kanäle: Die normale Version nimmt nur Releases, die keine Vorabversion sind und den Asset
``VRChatGroupManager-Setup-<ver>.exe`` haben. Die Beta nimmt auch Vorabversionen mit
``VRChatGroupManager-Beta-Setup-<ver>.exe``. So aktualisiert sich jede Variante nur mit ihrem eigenen Installer.
"""
from __future__ import annotations

import hashlib
import logging
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import httpx

from . import IS_BETA, USER_AGENT, __version__

log = logging.getLogger(__name__)

GITHUB_REPO = "Kasunya/VRChat-Group-Manager"
RELEASES_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases"
RELEASES_PAGE = f"https://github.com/{GITHUB_REPO}/releases"
# Downloads nur von GitHub selbst (Release-Assets leiten auf diese Hosts weiter)
ALLOWED_HOSTS = ("github.com", "api.github.com", "objects.githubusercontent.com",
                 "release-assets.githubusercontent.com")


class UpdateError(Exception):
    pass


@dataclass
class UpdateInfo:
    version: str
    notes: str
    page_url: str
    asset_name: str
    asset_url: str
    size: int
    sha256: str  # leer, wenn GitHub keinen Digest liefert


def parse_version(text: str) -> tuple[int, ...]:
    """"v1.2.3", "1.2.3-beta" -> (1, 2, 3); Unlesbares -> (0,)."""
    m = re.match(r"^\s*v?(\d+(?:\.\d+)*)", text or "")
    return tuple(int(x) for x in m.group(1).split(".")) if m else (0,)


def asset_name(version: str, beta: bool = IS_BETA) -> str:
    return f"VRChatGroupManager{'-Beta' if beta else ''}-Setup-{version}.exe"


def pick_update(releases: list, current: str = __version__, beta: bool = IS_BETA) -> UpdateInfo | None:
    """Neuestes passendes Release, das neuer als ``current`` ist (oder None)."""
    best: tuple[tuple[int, ...], UpdateInfo] | None = None
    cur = parse_version(current)
    for r in releases or []:
        if not isinstance(r, dict) or r.get("draft"):
            continue
        if r.get("prerelease") and not beta:
            continue
        ver = parse_version(r.get("tag_name", ""))
        if ver <= cur:
            continue
        vstr = ".".join(map(str, ver))
        want = asset_name(vstr, beta)
        asset = next((a for a in r.get("assets") or [] if a.get("name") == want), None)
        if not asset or not asset.get("browser_download_url"):
            continue
        digest = str(asset.get("digest") or "")
        info = UpdateInfo(version=vstr, notes=(r.get("body") or "").strip(), page_url=r.get("html_url") or RELEASES_PAGE,
                          asset_name=want, asset_url=asset["browser_download_url"], size=int(asset.get("size") or 0),
                          sha256=digest[7:].lower() if digest.startswith("sha256:") else "")
        if best is None or ver > best[0]:
            best = (ver, info)
    return best[1] if best else None


def _client(transport: httpx.BaseTransport | None = None) -> httpx.Client:
    return httpx.Client(timeout=30, follow_redirects=True, transport=transport,
                        headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"})


def check(transport: httpx.BaseTransport | None = None) -> UpdateInfo | None:
    """Fragt GitHub nach Releases (ohne Cookies/Tokens)."""
    with _client(transport) as c:
        r = c.get(RELEASES_API, params={"per_page": 20})
        if r.status_code == 404:
            return None  # Repo (noch) nicht vorhanden
        if r.status_code != 200:
            raise UpdateError(f"GitHub {r.status_code}")
        return pick_update(r.json())


def download(info: UpdateInfo, folder: Path, progress: Callable[[int, int], None] | None = None,
             transport: httpx.BaseTransport | None = None) -> Path:
    """Installer laden, Größe und SHA-256 prüfen. Liegt er schon geprüft vor, wird nicht erneut geladen."""
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / info.asset_name
    if target.exists() and _verify(target, info):
        return target
    part = target.with_suffix(".part")
    with _client(transport) as c, c.stream("GET", info.asset_url) as r:
        if r.url.host not in ALLOWED_HOSTS:
            raise UpdateError(f"Unerwarteter Download-Host: {r.url.host}")
        if r.status_code != 200:
            raise UpdateError(f"Download {r.status_code}")
        total = int(r.headers.get("content-length") or info.size or 0)
        done = 0
        with open(part, "wb") as fh:
            for chunk in r.iter_bytes(1 << 16):
                fh.write(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
    if not _verify(part, info):
        part.unlink(missing_ok=True)
        raise UpdateError("Prüfsumme stimmt nicht – Download verworfen")
    part.replace(target)
    for old in folder.glob("*.exe"):  # ältere geladene Installer aufräumen
        if old != target:
            old.unlink(missing_ok=True)
    return target


def _verify(path: Path, info: UpdateInfo) -> bool:
    if info.size and path.stat().st_size != info.size:
        return False
    if info.sha256:
        h = hashlib.sha256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest() == info.sha256
    return True


def can_install() -> bool:
    """Nur die installierte (gebaute) App kann sich selbst aktualisieren, nicht der Quellcode-Start."""
    return bool(getattr(sys, "frozen", False)) and sys.platform == "win32"


def launch_installer(path: Path, relaunch: bool) -> None:
    """Installer still starten (er beendet die laufende App selbst und startet sie mit /LAUNCH=1 neu)."""
    args = [str(path), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART"]
    if relaunch:
        args.append("/LAUNCH=1")
    flags = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    subprocess.Popen(args, creationflags=flags, close_fds=True)
    log.info("Installer started for update (%s, relaunch=%s)", path.name, relaunch)
