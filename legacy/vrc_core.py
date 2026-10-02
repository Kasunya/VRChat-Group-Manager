"""
vrc_core - API-Schicht und lokale Features für den VRChat Group Manager.

Jede Funktion ist als VRCHAT API oder LOCAL gekennzeichnet (siehe ACTIONS).
Es werden nur Endpunkte aus der Community-Spezifikation (vrchatapi/specification) verwendet.
Cookies/Tokens werden nie geloggt und nie in Fehlermeldungen übernommen.
"""
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
import uuid
from collections import deque
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, urlencode

API_BASE = "https://api.vrchat.cloud/api/1"

# ---------------------------------------------------------------------------
# Kennzeichnung: VRCHAT API / LOCAL / NICHT VERFÜGBAR
# ---------------------------------------------------------------------------
ACTIONS = {
    "warn":          ("LOCAL", "Lokale Warnung. Wird nur in diesem Tool gespeichert, VRChat erfährt davon nichts."),
    "note":          ("LOCAL", "Lokale Notiz zum User."),
    "group_kick":    ("VRCHAT API", "Entfernt den User aus der GRUPPE (DELETE /groups/{groupId}/members/{userId})."),
    "group_ban":     ("VRCHAT API", "Gruppen-Ban (POST /groups/{groupId}/bans)."),
    "group_unban":   ("VRCHAT API", "Gruppen-Ban aufheben (DELETE /groups/{groupId}/bans/{userId})."),
    "block":         ("VRCHAT API", "Persönlicher Block, betrifft NUR deinen Account (POST /auth/user/playermoderations)."),
    "unblock":       ("VRCHAT API", "Block aufheben (PUT /auth/user/unplayermoderate)."),
    "mute":          ("VRCHAT API", "Persönliches Stummschalten, betrifft NUR deinen Account."),
    "unmute":        ("VRCHAT API", "Stummschaltung aufheben (PUT /auth/user/unplayermoderate)."),
    "instance_kick": ("NICHT VERFÜGBAR", "VRChat API unterstützt diese Aktion derzeit nicht direkt. "
                                          "Instanz-Kicks gehen nur im Spiel über das Gruppen-Moderationsmenü."),
}

ERROR_TEXT = {
    401: "VRChat Session abgelaufen. Bitte erneut anmelden.",
    403: "Keine Berechtigung.\nDeine aktuelle VRChat-Gruppenrolle darf diese Aktion nicht ausführen.",
    404: "Objekt/User/Gruppe nicht gefunden.",
    429: "VRChat Rate Limit erreicht. Wartezeit wird eingehalten.",
}


class VRCError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class VRCRest:
    """Minimaler REST-Client: eine Warteschlange (Lock + Mindestabstand), Backoff bei 429/5xx, GET-Cache."""

    def __init__(self, cookie_fn, user_agent, min_interval=0.8):
        self.cookie_fn, self.user_agent, self.min_interval = cookie_fn, user_agent, min_interval
        self._lock = threading.Lock()
        self._last = 0.0
        self._cache = {}

    def request(self, method, path, body=None, params=None, cache_ttl=0):
        url = API_BASE + path + ("?" + urlencode(params) if params else "")
        key = (method, url)
        if method == "GET" and cache_ttl and key in self._cache and self._cache[key][0] > time.monotonic():
            return self._cache[key][1]
        for attempt in range(4):
            with self._lock:  # Request-Queue: immer nur ein Request, mit Mindestabstand
                wait = self._last + self.min_interval - time.monotonic()
                if wait > 0:
                    time.sleep(wait)
                self._last = time.monotonic()
            headers = {"User-Agent": self.user_agent, "Cookie": self.cookie_fn() or ""}
            data = None
            if body is not None:
                data = json.dumps(body).encode("utf-8")
                headers["Content-Type"] = "application/json"
            try:
                req = urllib.request.Request(url, data=data, method=method, headers=headers)
                with urllib.request.urlopen(req, timeout=20) as r:
                    raw = r.read()
                result = json.loads(raw) if raw else None
                if method == "GET" and cache_ttl:
                    self._cache[key] = (time.monotonic() + cache_ttl, result)
                elif method != "GET":
                    self._cache.clear()  # nach Änderungen keine veralteten Daten anzeigen
                return result
            except urllib.error.HTTPError as e:
                retryable = e.code == 429 or e.code >= 500
                if retryable and attempt < 3:
                    ra = e.headers.get("Retry-After", "")
                    time.sleep(min(float(ra) if ra.isdigit() else 2 ** (attempt + 1), 60))
                    continue
                raise VRCError(e.code, ERROR_TEXT.get(e.code) or f"VRChat-Fehler {e.code}: {self._server_msg(e)}")
            except urllib.error.URLError as e:
                raise VRCError(0, f"Keine Verbindung zu VRChat ({e.reason}).")
        raise VRCError(429, ERROR_TEXT[429])

    @staticmethod
    def _server_msg(e):
        try:
            return str(json.loads(e.read()).get("error", {}).get("message", "")).strip('"')[:200]
        except Exception:  # noqa
            return ""

    def paged(self, path, n=100, limit=5000, params=None):
        out, offset = [], 0
        while offset < limit:
            page = self.request("GET", path, params={**(params or {}), "n": n, "offset": offset}) or []
            out += page
            if len(page) < n:
                break
            offset += n
        return out

    # ----- Users / Instances (VRCHAT API) -----
    def user(self, uid):
        return self.request("GET", f"/users/{quote(uid)}", cache_ttl=120)

    def instance(self, location):
        return self.request("GET", "/instances/" + quote(location, safe=":~()_-.,+"), cache_ttl=60)

    def group_instances(self, gid):
        return self.request("GET", f"/groups/{gid}/instances", cache_ttl=30) or []

    # ----- Group-Moderation (VRCHAT API) -----
    def group_member(self, gid, uid):
        return self.request("GET", f"/groups/{gid}/members/{quote(uid)}", cache_ttl=60)

    def group_kick(self, gid, uid):
        return self.request("DELETE", f"/groups/{gid}/members/{quote(uid)}")

    def group_ban(self, gid, uid):
        return self.request("POST", f"/groups/{gid}/bans", body={"userId": uid})

    def group_unban(self, gid, uid):
        return self.request("DELETE", f"/groups/{gid}/bans/{quote(uid)}")

    # ----- Persönliche Player-Moderation (VRCHAT API, nur eigener Account) -----
    def player_moderations(self):
        return self.request("GET", "/auth/user/playermoderations", cache_ttl=30) or []

    def moderate(self, uid, mtype):
        return self.request("POST", "/auth/user/playermoderations", body={"moderated": uid, "type": mtype})

    def unmoderate(self, uid, mtype):
        return self.request("PUT", "/auth/user/unplayermoderate", body={"moderated": uid, "type": mtype})


# ---------------------------------------------------------------------------
# Location-Parser (wrld_x:12345~group(grp_x)~groupAccessType(members)~region(eu))
# ---------------------------------------------------------------------------
GROUP_ACCESS = {"members": "Group", "plus": "Group+", "public": "Group Public"}


def parse_location(loc):
    out = {"raw": loc or "", "world_id": "", "instance_id": "", "name": "", "type": "", "region": "",
           "owner_id": "", "group_id": "", "group_access": "", "valid": False}
    if not loc or ":" not in loc or not loc.startswith("wrld_"):
        out["type"] = loc or ""  # offline / private / traveling
        return out
    world, _, inst = loc.partition(":")
    parts = inst.split("~")
    tags = {}
    for p in parts[1:]:
        m = re.match(r"^([A-Za-z+]+)(?:\((.*)\))?$", p)
        if m:
            tags[m.group(1)] = m.group(2) or ""
    out.update(world_id=world, instance_id=inst, name=parts[0], valid=True,
               region=(tags.get("region") or "us").upper())
    if "group" in tags:
        out.update(group_id=tags["group"], group_access=tags.get("groupAccessType", ""),
                   type=GROUP_ACCESS.get(tags.get("groupAccessType", ""), "Group"))
    elif "hidden" in tags:
        out.update(type="Friends+", owner_id=tags["hidden"])
    elif "friends" in tags:
        out.update(type="Friends", owner_id=tags["friends"])
    elif "private" in tags:
        out.update(type="Invite+" if "canRequestInvite" in tags else "Invite", owner_id=tags["private"])
    else:
        out["type"] = "Public"
    return out


# ---------------------------------------------------------------------------
# LOCAL: VRChat-Logdatei mitlesen (wie VRCX' LogWatcher) - keine API-Requests
# ---------------------------------------------------------------------------
LOG_DIR = Path(os.environ.get("USERPROFILE", str(Path.home()))) / "AppData" / "LocalLow" / "VRChat" / "VRChat"
RE_JOINING = re.compile(r"\[Behaviour\] Joining (wrld_\S+)")
RE_ROOM = re.compile(r"\[Behaviour\] Entering Room: (.+?)\s*$")
RE_PJOIN = re.compile(r"\[Behaviour\] OnPlayerJoined (.+?)(?: \((usr_[0-9a-fA-F-]+)\))?\s*$")
RE_PLEFT = re.compile(r"\[Behaviour\] OnPlayerLeft (.+?)(?: \((usr_[0-9a-fA-F-]+)\))?\s*$")


class LogWatcher:
    """Liest output_log_*.txt von VRChat und leitet Instanz + Spieler + Join/Leave-Events ab."""

    def __init__(self, log_dir=LOG_DIR):
        self.log_dir = log_dir
        self.location, self.world_name = "", ""
        self.players = {}           # key (uid oder Name) -> {"name", "uid", "since"}
        self.events = deque(maxlen=300)
        self.version = 0
        self.synced = False
        self.error = ""
        self._file, self._pos, self._buf = None, 0, ""
        threading.Thread(target=self._loop, daemon=True).start()

    def _newest_log(self):
        try:
            logs = sorted(self.log_dir.glob("output_log_*.txt"), key=lambda p: p.stat().st_mtime)
            return logs[-1] if logs else None
        except Exception:  # noqa
            return None

    def _loop(self):
        while True:
            try:
                f = self._newest_log()
                if f is None:
                    self.error = f"Keine VRChat-Logdatei gefunden in {self.log_dir}"
                elif f != self._file:
                    self._file, self._pos, self._buf = f, 0, ""
                    self.synced = False
                    self._reset("")
                if f is not None:
                    self.error = ""
                    self._read()
                    if not self.synced:
                        self.synced = True
                        self.version += 1
            except Exception as e:  # noqa
                self.error = f"Log konnte nicht gelesen werden: {e}"
            time.sleep(1.0)

    def _read(self):
        with open(self._file, "r", encoding="utf-8", errors="replace") as fh:
            fh.seek(self._pos)
            chunk = fh.read()
            self._pos = fh.tell()
        if not chunk:
            return
        lines = (self._buf + chunk).split("\n")
        self._buf = lines.pop()
        for line in lines:
            self._parse(line)

    def _event(self, text):
        if self.synced:  # beim ersten Einlesen (Verlauf) keine Event-Flut
            self.events.appendleft(f"{datetime.now():%H:%M:%S}  {text}")
        self.version += 1

    def _reset(self, location):
        self.location, self.players = location, {}
        self.version += 1

    def _parse(self, line):
        m = RE_JOINING.search(line)
        if m:
            self._reset(m.group(1))
            self.world_name = ""
            self._event(f"→ Neue Instanz: {m.group(1)}")
            return
        m = RE_ROOM.search(line)
        if m:
            self.world_name = m.group(1)
            self.version += 1
            return
        if "[Behaviour] OnLeftRoom" in line:
            self._reset("")
            self._event("← Instanz verlassen")
            return
        m = RE_PJOIN.search(line)
        if m:
            name, uid = m.group(1), m.group(2) or ""
            self.players[uid or name] = {"name": name, "uid": uid, "since": datetime.now()}
            self._event(f"+ {name} ist beigetreten")
            return
        m = RE_PLEFT.search(line)
        if m:
            name, uid = m.group(1), m.group(2) or ""
            self.players.pop(uid or name, None)
            self._event(f"- {name} hat die Instanz verlassen")


# ---------------------------------------------------------------------------
# LOCAL: Warnungen, Notizen und Moderationshistorie (dauerhaft als JSON)
# ---------------------------------------------------------------------------
class ModStore:
    def __init__(self, path):
        self.path = Path(path)
        self._lock = threading.Lock()
        try:
            self.entries = json.loads(self.path.read_text(encoding="utf-8")).get("entries", [])
        except Exception:  # noqa
            self.entries = []

    def add(self, user_id, user_name, action, reason, moderator, source, group_id=""):
        entry = {"id": uuid.uuid4().hex[:8], "date": datetime.now().isoformat(timespec="seconds"),
                 "user_id": user_id, "user_name": user_name, "action": action, "reason": reason or "",
                 "moderator": moderator, "source": source, "group_id": group_id}
        with self._lock:
            self.entries.append(entry)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"entries": self.entries}, indent=2, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self.path)
        return entry

    def history(self, user_id):
        return sorted((e for e in self.entries if e["user_id"] == user_id), key=lambda e: e["date"], reverse=True)
