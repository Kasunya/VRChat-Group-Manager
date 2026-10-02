"""LOCAL: VRChat-Logdatei mitlesen (wie VRCX' LogWatcher) – keine API-Requests.

Liest ``output_log_*.txt`` per Tail und leitet die aktuelle Instanz, die Spielerliste
und Join/Leave-Ereignisse ab. Beim ersten Einlesen (Verlauf) entsteht keine Event-Flut.
"""
from __future__ import annotations

import logging
import os
import re
import threading
from collections import deque
from datetime import datetime
from pathlib import Path

from ..i18n import tr
from .procs import is_process_running

log = logging.getLogger(__name__)


def default_log_dir() -> Path:
    base = os.environ.get("USERPROFILE") or str(Path.home())
    return Path(base) / "AppData" / "LocalLow" / "VRChat" / "VRChat"


RE_TIME = re.compile(r"^(\d{4}\.\d{2}\.\d{2} \d{2}:\d{2}:\d{2})")
RE_JOINING = re.compile(r"\[Behaviour\] Joining (wrld_\S+)")
RE_ROOM = re.compile(r"\[Behaviour\] Entering Room: (.+?)\s*$")
RE_PJOIN = re.compile(r"\[Behaviour\] OnPlayerJoined (.+?)(?: \((usr_[0-9A-Za-z-]+)\))?\s*$")
RE_PLEFT = re.compile(r"\[Behaviour\] OnPlayerLeft (.+?)(?: \((usr_[0-9A-Za-z-]+)\))?\s*$")


class LogParser:
    """Zustandsmaschine über Logzeilen. Rein funktional testbar (ohne Dateien/Threads)."""

    def __init__(self, max_events: int = 300):
        self.location = ""
        self.world_name = ""
        self.players: dict[str, dict] = {}
        self.events: deque = deque(maxlen=max_events)
        self.live = False  # False während der Verlauf eingelesen wird
        self.version = 0

    def _time(self, line: str) -> datetime:
        m = RE_TIME.match(line)
        if m:
            try:
                return datetime.strptime(m.group(1), "%Y.%m.%d %H:%M:%S")
            except ValueError:
                pass
        return datetime.now()

    def _event(self, kind: str, when: datetime, name: str = "", uid: str = "", text: str = "") -> None:
        if self.live:
            self.events.appendleft({"kind": kind, "time": when, "name": name, "uid": uid, "text": text})
        self.version += 1

    def reset(self, location: str = "") -> None:
        self.location, self.players = location, {}
        self.version += 1

    def feed(self, line: str) -> None:
        if "[Behaviour]" not in line:
            return
        m = RE_JOINING.search(line)
        if m:
            self.reset(m.group(1))
            self.world_name = ""
            self._event("instance", self._time(line), text=m.group(1))
            return
        m = RE_ROOM.search(line)
        if m:
            self.world_name = m.group(1)
            self.version += 1
            return
        if "[Behaviour] OnLeftRoom" in line:
            self.reset("")
            self._event("left", self._time(line))
            return
        m = RE_PJOIN.search(line)
        if m:
            name, uid = m.group(1), m.group(2) or ""
            when = self._time(line)
            self.players[uid or name] = {"name": name, "uid": uid, "since": when}
            self._event("join", when, name, uid)
            return
        m = RE_PLEFT.search(line)
        if m:
            name, uid = m.group(1), m.group(2) or ""
            self.players.pop(uid or name, None)
            self._event("leave", self._time(line), name, uid)


class LogWatcher:
    """Hintergrund-Thread: findet die neueste Logdatei und liest neue Zeilen nach."""

    def __init__(self, log_dir: Path | None = None, interval: float = 1.0, autostart: bool = True):
        self.log_dir = Path(log_dir) if log_dir else default_log_dir()
        self.interval = interval
        self.parser = LogParser()
        self.error = ""
        self.vrchat_running = False
        self.current_file: Path | None = None
        self._pos = 0
        self._buf = ""
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        if autostart:
            self.start()

    # ---------------------------------------------------------------- Steuerung
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="LogWatcher", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def set_log_dir(self, path: Path) -> None:
        with self._lock:
            self.log_dir = Path(path)
            self.current_file = None

    # ---------------------------------------------------------------- Zugriff
    @property
    def version(self) -> int:
        return self.parser.version

    def snapshot(self) -> dict:
        with self._lock:
            p = self.parser
            return {"location": p.location, "world_name": p.world_name,
                    "players": [dict(v) for v in p.players.values()], "events": list(p.events),
                    "error": self.error, "running": self.vrchat_running, "synced": p.live,
                    "file": str(self.current_file or "")}

    # ---------------------------------------------------------------- intern
    def newest_log(self) -> Path | None:
        try:
            logs = sorted(self.log_dir.glob("output_log_*.txt"), key=lambda p: p.stat().st_mtime)
            return logs[-1] if logs else None
        except OSError:
            return None

    def poll(self) -> None:
        """Ein Durchlauf (wird vom Thread zyklisch aufgerufen; auch für Tests nutzbar)."""
        with self._lock:
            f = self.newest_log()
            if f is None:
                self.error = tr("logwatcher.no_log", dir=self.log_dir)
                return
            if f != self.current_file:
                self.current_file, self._pos, self._buf = f, 0, ""
                self.parser.live = False
                self.parser.reset("")
                self.parser.events.clear()
            self.error = ""
            self._read()
            if not self.parser.live:
                self.parser.live = True
                self.parser.version += 1

    def _read(self) -> None:
        with open(self.current_file, "r", encoding="utf-8", errors="replace") as fh:
            fh.seek(self._pos)
            chunk = fh.read()
            self._pos = fh.tell()
        if not chunk:
            return
        lines = (self._buf + chunk).split("\n")
        self._buf = lines.pop()
        for line in lines:
            self.parser.feed(line.rstrip("\r"))

    def _loop(self) -> None:
        tick = 0
        while not self._stop.is_set():
            if tick % 5 == 0:
                running = is_process_running("VRChat.exe")
                if running != self.vrchat_running:
                    self.vrchat_running = running
                    self.parser.version += 1
            tick += 1
            try:
                self.poll()
            except OSError as exc:
                self.error = tr("logwatcher.read_error", error=exc)
            except Exception:  # noqa: BLE001 - Watcher darf nie sterben
                log.exception("LogWatcher-Fehler")
            self._stop.wait(self.interval)
