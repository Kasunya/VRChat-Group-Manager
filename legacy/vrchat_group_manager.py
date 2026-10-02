"""
VRChat Group Manager (Desktop, Python)

Installation:
    pip install customtkinter vrchatapi pillow

Start:
    python vrchat_group_manager.py

Ablauf: Username + Passwort -> 2FA-Code (eigenes Fenster) -> Gruppe wählen.
Gruppen-IDs werden in %APPDATA%\\VRChatGroupManager\\groups.json gespeichert.
Das Passwort wird nie gespeichert. Der Login (Session-Token) wird in
accounts.json im selben Ordner gespeichert, bis er ungültig wird.

Hinweis: Nutzt die inoffizielle VRChat-API. Dein Account braucht in der
Gruppe die passenden Rechte (Ban, Rollen verwalten, Audit-Log).
"""
import io
import json
import re
import traceback
import os
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from datetime import datetime
from types import SimpleNamespace
from urllib.parse import urlparse
import tkinter as tk
from tkinter import filedialog, ttk, messagebox

import customtkinter as ctk
from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageTk
import vrchatapi
from vrchatapi.api import authentication_api, groups_api, users_api
from vrchatapi.exceptions import UnauthorizedException, ApiException
from vrchatapi.models.ban_group_member_request import BanGroupMemberRequest
from vrchatapi.models.two_factor_auth_code import TwoFactorAuthCode
from vrchatapi.models.two_factor_email_code import TwoFactorEmailCode
from vrc_core import ACTIONS, LogWatcher, ModStore, VRCError, VRCRest, parse_location

USER_AGENT = "VRChatGroupManager/0.2"
BAN_DELAY = 1.5  # Sekunden zwischen Requests (Rate-Limit-Schutz)
CONFIG_DIR = Path(os.environ.get("APPDATA", str(Path.home()))) / "VRChatGroupManager"
CONFIG_FILE = CONFIG_DIR / "groups.json"
NEW_GROUP_LABEL = "+ Weitere ID angeben"


# ---------- Gespeicherte Gruppen ----------
def load_groups():
    try:
        data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        return [g for g in data if isinstance(g, dict) and str(g.get("id", "")).startswith("grp_")]
    except Exception:  # noqa
        return []


def save_group(gid, name, icon=""):
    groups = [g for g in load_groups() if g["id"] != gid]
    groups.insert(0, {"id": gid, "name": name, "icon_url": icon})  # zuletzt benutzte zuerst
    try:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        CONFIG_FILE.write_text(json.dumps(groups, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception:  # noqa
        pass


ACCOUNTS_FILE = CONFIG_DIR / "accounts.json"
COOKIE_NAMES = ("auth", "twoFactorAuth")
AVATAR_COLORS = ["#7c4dff", "#2d9cdb", "#27ae60", "#e67e22", "#c0392b", "#16a085"]


def load_accounts():
    try:
        data = json.loads(ACCOUNTS_FILE.read_text(encoding="utf-8"))
        return [a for a in data.get("accounts", [])
                if a.get("id") and "auth" in (a.get("cookies") or {})]
    except Exception:  # noqa
        return []


def write_accounts(accounts):
    try:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        ACCOUNTS_FILE.write_text(json.dumps({"accounts": accounts}, indent=2, ensure_ascii=False), encoding="utf-8")
        return True
    except Exception:  # noqa
        return False


def upsert_account(acc):
    accounts = [a for a in load_accounts() if a["id"] != acc["id"]]
    accounts.insert(0, acc)  # zuletzt benutzter Account zuerst
    return write_accounts(accounts)


def remove_account(uid):
    write_accounts([a for a in load_accounts() if a["id"] != uid])


def remove_legacy_session():
    try:
        (CONFIG_DIR / "session.json").unlink()
    except Exception:  # noqa
        pass


def remove_group(gid):
    groups = [g for g in load_groups() if g["id"] != gid]
    try:
        CONFIG_FILE.write_text(json.dumps(groups, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception:  # noqa
        pass


JSON_TOKEN = re.compile(r'("(?:\\.|[^"\\])*")(\s*:)?|\b(true|false|null)\b|(-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)')


def camel(name):
    head, *rest = name.split("_")
    return head + "".join(w.capitalize() for w in rest)


def to_plain(obj):
    try:
        return obj.to_dict()
    except Exception:  # noqa
        return str(obj)


def user_info(user):
    uid = getattr(user, "id", "") or ""
    name = getattr(user, "display_name", "") or uid
    uname = getattr(user, "username", "") or uid
    return uid, name, uname


def extract_cookies(client):
    cookies = {}
    jar = getattr(getattr(client, "rest_client", None), "cookie_jar", None)
    try:
        for c in jar or []:
            if getattr(c, "name", None) in COOKIE_NAMES:
                cookies[c.name] = c.value
    except Exception:  # noqa
        pass
    return cookies


def apply_cookies(client, cookies):
    header = "; ".join(f"{k}={v}" for k, v in cookies.items())
    if hasattr(client, "set_default_header"):
        client.set_default_header("Cookie", header)
    else:
        client.default_headers["Cookie"] = header


def is_unauthorized(err):
    return isinstance(err, UnauthorizedException) or (isinstance(err, ApiException) and err.status == 401)


BG, PANEL, PANEL2, ACCENT, ACCENT_HOVER = "#0d0d0f", "#17171a", "#141414", "#7c4dff", "#6a3de8"
RING_RGB = (23, 23, 26, 255)
AVATAR_ATTRS = ("user_icon", "icon_url", "profile_pic_override_thumbnail", "thumbnail_url",
                "current_avatar_thumbnail_image_url", "profile_pic_override")
STATUS_COLORS = {"join me": "#3b82f6", "active": "#22c55e", "ask me": "#f59e0b", "busy": "#ef4444"}
RANKS = (("system_trust_veteran", "Trusted User"), ("system_trust_trusted", "Known User"),
         ("system_trust_known", "User"), ("system_trust_basic", "New User"))
PLATFORMS = {"standalonewindows": "PC", "android": "Android", "ios": "iOS"}
LANGS = {"eng": "English", "deu": "Deutsch", "fra": "Français", "spa": "Español", "ita": "Italiano",
         "por": "Português", "nld": "Nederlands", "pol": "Polski", "rus": "Русский", "jpn": "日本語",
         "kor": "한국어", "zho": "中文", "tur": "Türkçe", "swe": "Svenska", "dan": "Dansk", "nor": "Norsk"}


def apply_theme():
    """Passt die customtkinter-Standardfarben an (dunkel + lila, wie VRCX)."""
    t = ctk.ThemeManager.theme

    def setv(widget, **kw):
        if widget in t:
            for k, v in kw.items():
                t[widget][k] = [v, v]
    setv("CTk", fg_color=BG)
    setv("CTkFrame", fg_color=PANEL, top_fg_color="#1f1f23")
    setv("CTkButton", fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color="#ffffff")
    setv("CTkEntry", fg_color="#1c1c20", border_color="#2e2e35", placeholder_text_color="#7a7a85")
    setv("CTkCheckBox", fg_color=ACCENT, hover_color=ACCENT_HOVER, border_color="#555560")
    setv("CTkOptionMenu", fg_color="#1f1f23", button_color=ACCENT, button_hover_color=ACCENT_HOVER,
         dropdown_fg_color="#1f1f23", dropdown_hover_color="#2a2a30")
    setv("CTkSegmentedButton", fg_color="#1f1f23", selected_color=ACCENT, selected_hover_color=ACCENT_HOVER,
         unselected_color="#1f1f23", unselected_hover_color="#2a2a30")
    setv("CTkTextbox", fg_color="#1c1c20", border_color="#2e2e35",
         scrollbar_button_color="#2a2a30", scrollbar_button_hover_color="#3a3a42")
    setv("CTkScrollbar", button_color="#2a2a30", button_hover_color="#3a3a42")


def avatar_url_of(obj):
    for a in AVATAR_ATTRS:
        v = getattr(obj, a, None)
        if v:
            return v
    return ""


def cookie_header(client):
    try:
        h = client.default_headers.get("Cookie")
        if h:
            return h
    except Exception:  # noqa
        pass
    return "; ".join(f"{k}={v}" for k, v in extract_cookies(client).items())


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


_opener = urllib.request.build_opener(_NoRedirect)
_IMG_CACHE = {}


def http_get(url, cookie=""):
    """Lädt eine URL; das Login-Cookie geht nur an vrchat.cloud / vrchat.com, nie an CDN-Weiterleitungen."""
    for _ in range(5):
        host = urlparse(url).hostname or ""
        headers = {"User-Agent": USER_AGENT}
        if cookie and (host.endswith("vrchat.cloud") or host.endswith("vrchat.com")):
            headers["Cookie"] = cookie
        try:
            with _opener.open(urllib.request.Request(url, headers=headers), timeout=15) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            loc = e.headers.get("Location")
            if e.code in (301, 302, 303, 307, 308) and loc:
                url = loc
                continue
            raise
    raise RuntimeError("zu viele Weiterleitungen")


def fetch_image(url, size, cookie="", shape="circle", ring=0):
    """Bild laden und mit Pillow zuschneiden: shape='circle' (rund, optional mit Ring) oder 'round' (abgerundetes Rechteck)."""
    key = (url, size, shape, ring)
    if key in _IMG_CACHE:
        return _IMG_CACHE[key]
    w, h = (size, size) if isinstance(size, int) else size
    S = 4  # Supersampling für glatte Kanten
    img = Image.open(io.BytesIO(http_get(url, cookie))).convert("RGBA")
    if shape == "circle":
        out = Image.new("RGBA", (w * S, h * S), (0, 0, 0, 0))
        if ring:
            ImageDraw.Draw(out).ellipse((0, 0, w * S - 1, h * S - 1), fill=RING_RGB)
        inner = (w - 2 * ring) * S
        pic = ImageOps.fit(img, (inner, inner), Image.LANCZOS)
        mask = Image.new("L", (inner, inner), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, inner - 1, inner - 1), fill=255)
        out.paste(pic, (ring * S, ring * S), mask)
    else:
        out = ImageOps.fit(img, (w * S, h * S), Image.LANCZOS)
        mask = Image.new("L", (w * S, h * S), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, w * S - 1, h * S - 1), radius=10 * S, fill=255)
        out.putalpha(mask)
    result = out.resize((w, h), Image.LANCZOS)
    _IMG_CACHE[key] = result
    return result


def placeholder_image(name, size, color="#2a2a30"):
    """Runder Platzhalter mit Anfangsbuchstabe, solange das Profilbild lädt."""
    S = 4
    img = Image.new("RGBA", (size * S, size * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((0, 0, size * S - 1, size * S - 1), fill=color)
    letter = (name or "?")[:1].upper()
    try:
        d.text((size * S // 2, size * S // 2), letter, fill="white",
               font=ImageFont.truetype("arial.ttf", int(size * S * 0.45)), anchor="mm")
    except Exception:  # noqa
        pass
    return img.resize((size, size), Image.LANCZOS)


def image_holder(parent, w, h, bg=PANEL, pil=None):
    """Bild-Label (tk.Label): Größe ergibt sich exakt aus dem Bild, keine Pillen/Doppelbreite wie bei CTkLabel."""
    photo = ImageTk.PhotoImage(pil or Image.new("RGBA", (w, h), (0, 0, 0, 0)))
    lbl = tk.Label(parent, image=photo, bg=bg, bd=0, highlightthickness=0)
    lbl.image = photo
    return lbl


def make_avatar(parent, name, size, color="#2a2a30", bg=PANEL):
    """Rundes Profilbild-Label mit Platzhalter, bis das echte Bild geladen ist."""
    return image_holder(parent, size, size, bg, placeholder_image(name, size, color))


def set_label_image(label, pil, size=None):
    try:
        photo = ImageTk.PhotoImage(pil)
        label.configure(image=photo)
        label.image = photo
    except Exception:  # noqa
        pass


def chip(parent, text, color="#8b8b95"):
    f = ctk.CTkFrame(parent, fg_color="transparent", border_width=1, border_color=color, corner_radius=8)
    ctk.CTkLabel(f, text=text, text_color=color, font=("", 12)).pack(padx=8, pady=2)
    return f


def apply_dark_style():
    st = ttk.Style()
    st.theme_use("clam")
    st.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])  # entfernt den weißen Rahmen
    st.configure("Treeview", background=PANEL2, fieldbackground=PANEL2, foreground="#e6e6e6", rowheight=34,
                 borderwidth=0, bordercolor=PANEL2, lightcolor=PANEL2, darkcolor=PANEL2)
    st.configure("Treeview.Heading", background="#1f1f23", foreground="#e6e6e6", relief="flat", padding=6,
                 bordercolor="#1f1f23", lightcolor="#1f1f23", darkcolor="#1f1f23")
    st.map("Treeview", background=[("selected", "#3b2a7a")], foreground=[("selected", "white")])
    st.map("Treeview.Heading", background=[("active", "#2a2a30")])
    st.configure("Vertical.TScrollbar", background="#2a2a30", troughcolor=PANEL2, bordercolor=PANEL2,
                 lightcolor="#2a2a30", darkcolor="#2a2a30", arrowcolor="#aaaaaa", relief="flat")
    st.map("Vertical.TScrollbar", background=[("active", "#3a3a42"), ("pressed", "#3a3a42")])


def make_tree(parent, columns, widths, icons=False):
    frame = ctk.CTkFrame(parent, fg_color=PANEL2, corner_radius=10)
    tree = ttk.Treeview(frame, columns=columns, show="tree headings" if icons else "headings", selectmode="extended")
    if icons:
        tree.heading("#0", text="Name", anchor="w")
        tree.column("#0", width=260, anchor="w")
    for col, w in zip(columns, widths):
        tree.heading(col, text=col, anchor="w")
        tree.column(col, width=w, anchor="w")
    sb = ctk.CTkScrollbar(frame, command=tree.yview, fg_color="transparent")
    tree.configure(yscrollcommand=sb.set)
    tree.pack(side="left", fill="both", expand=True, padx=(4, 0), pady=4)
    sb.pack(side="right", fill="y", pady=4, padx=(0, 2))
    return frame, tree


# ---------- 2FA-Fenster ----------
class TwoFADialog(ctk.CTkToplevel):
    def __init__(self, master, kind, verify_fn, on_success, on_cancel):
        super().__init__(master)
        self.title("2FA-Code")
        self.geometry("380x260")
        self.resizable(False, False)
        self.transient(master)
        self.verify_fn, self.on_success, self.on_cancel = verify_fn, on_success, on_cancel

        text = ("Ein Code wurde per E-Mail an dich gesendet."
                if kind == "email" else "Gib den Code aus deiner Authenticator-App ein.")
        ctk.CTkLabel(self, text="Zwei-Faktor-Authentifizierung", font=("", 18, "bold")).pack(pady=(22, 5))
        ctk.CTkLabel(self, text=text, wraplength=330).pack(pady=5)
        self.entry = ctk.CTkEntry(self, placeholder_text="2FA-Code", width=240, justify="center")
        self.entry.pack(pady=8)
        self.btn = ctk.CTkButton(self, text="Bestätigen", width=240, command=self.submit)
        self.btn.pack(pady=5)
        self.msg = ctk.CTkLabel(self, text="", text_color="#ff5555", wraplength=330)
        self.msg.pack(pady=5)
        self.entry.bind("<Return>", lambda e: self.submit())
        self.protocol("WM_DELETE_WINDOW", self.cancel)
        self.after(200, self._focus)

    def _focus(self):
        try:
            self.lift()
            self.grab_set()
            self.entry.focus()
        except Exception:  # noqa
            pass

    def submit(self):
        code = self.entry.get().strip().replace(" ", "")
        if not code:
            return
        self.btn.configure(state="disabled")
        self.msg.configure(text="Prüfe Code ...", text_color="#aaaaaa")

        def work():
            try:
                self.verify_fn(code)
                self.after(0, self.success)
            except Exception as e:  # noqa
                self.after(0, lambda err=e: self.fail(err))
        threading.Thread(target=work, daemon=True).start()

    def success(self):
        self.grab_release()
        self.destroy()
        self.on_success()

    def fail(self, err):
        self.btn.configure(state="normal")
        self.msg.configure(text=f"Code ungültig oder Fehler: {err}", text_color="#ff5555")

    def cancel(self):
        self.grab_release()
        self.destroy()
        self.on_cancel()


class App(ctk.CTk):
    def __init__(self):
        apply_theme()
        super().__init__()
        self.title("VRChat Group Manager")
        self.geometry("1180x740")
        ctk.set_appearance_mode("dark")
        self.configure(fg_color=BG)
        apply_dark_style()
        self.pool = ThreadPoolExecutor(max_workers=6)
        self.photos = {}
        self.blank = ImageTk.PhotoImage(Image.new("RGBA", (28, 28), (0, 0, 0, 0)))
        self.group_name = ""
        self.modstore = ModStore(CONFIG_DIR / "moderation.json")  # LOCAL
        self.rest = VRCRest(lambda: cookie_header(self.client) if self.client else "", USER_AGENT)
        self.watcher = LogWatcher()  # LOCAL, liest nur das VRChat-Log
        self._inst_detail = {}
        self.client = None
        self.auth = None
        self.groups = None
        self.group_id = ""
        self.members = []
        self.roles = {}
        self.status = None
        self.current_user = None
        self.persisted = False
        self.save_failed = False
        self.save_login = True
        self.account_id = ""
        remove_legacy_session()
        self.build_login()

    # ---------- Helpers ----------
    def run(self, fn, done=None):
        def worker():
            try:
                result = fn()
                if done:
                    self.after(0, lambda: done(result))
            except Exception as e:  # noqa
                if is_unauthorized(e):
                    self.after(0, self.session_expired)
                else:
                    self.after(0, lambda err=e: self.set_status(f"Fehler: {err}", error=True))
        threading.Thread(target=worker, daemon=True).start()

    def report_callback_exception(self, exc, val, tb):
        traceback.print_exception(exc, val, tb)
        self.set_status(f"Fehler: {val}", error=True)

    def set_status(self, text, error=False):
        if self.status is not None:
            self.status.configure(text=text, text_color="#ff5555" if error else "#aaaaaa")

    def clear_ui(self):
        self.status = None
        for w in self.winfo_children():
            if not isinstance(w, ctk.CTkToplevel):
                w.destroy()

    # ---------- Login-Seite ----------
    def build_login(self, message=None, error=True):
        self.clear_ui()
        self.title("VRChat Group Manager")
        accounts = load_accounts()
        wrap = ctk.CTkFrame(self, fg_color="transparent")
        wrap.pack(expand=True)

        # linke Spalte: Login-Formular
        left = ctk.CTkFrame(wrap, fg_color="transparent")
        left.grid(row=0, column=0, padx=40, sticky="n")
        ctk.CTkLabel(left, text="Login", font=("", 18, "bold")).pack(pady=(0, 12))
        ctk.CTkLabel(left, text="Benutzername oder E-Mail", font=("", 13, "bold"), anchor="w").pack(fill="x")
        self.e_user = ctk.CTkEntry(left, placeholder_text="Benutzername oder E-Mail", width=360, height=38)
        self.e_user.pack(pady=(4, 14))
        ctk.CTkLabel(left, text="Passwort", font=("", 13, "bold"), anchor="w").pack(fill="x")
        pw = ctk.CTkFrame(left, fg_color="transparent")
        pw.pack(pady=(4, 12))
        self.e_pass = ctk.CTkEntry(pw, placeholder_text="Passwort", show="*", width=318, height=38)
        self.e_pass.pack(side="left")
        self.pw_visible = False
        ctk.CTkButton(pw, text="👁", width=38, height=38, fg_color="transparent", border_width=1,
                      command=self.toggle_pw).pack(side="left", padx=(4, 0))
        self.var_save = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(left, text="Login speichern", variable=self.var_save).pack(anchor="w", pady=(0, 14))
        self.btn_login = ctk.CTkButton(left, text="Anmelden", command=self.do_login, width=360, height=40,
                                       fg_color="#7c4dff", hover_color="#6a3de8", font=("", 14, "bold"))
        self.btn_login.pack()
        self.login_msg = ctk.CTkLabel(left, text="", text_color="#ff5555", wraplength=360)
        self.login_msg.pack(pady=(10, 0))
        if message:
            self.login_msg.configure(text=message, text_color="#ff5555" if error else "#aaaaaa")
        self.e_user.bind("<Return>", lambda e: self.do_login())
        self.e_pass.bind("<Return>", lambda e: self.do_login())
        self.e_user.focus()

        # rechte Spalte: gespeicherte Accounts
        if accounts:
            right = ctk.CTkFrame(wrap, fg_color="transparent")
            right.grid(row=0, column=1, padx=40, sticky="n")
            ctk.CTkFrame(right, width=360, height=1, fg_color="transparent").pack()
            ctk.CTkLabel(right, text="Gespeicherte Accounts", font=("", 18, "bold")).pack(pady=(0, 12))
            for acc in accounts:
                self.account_row(right, acc)

    def toggle_pw(self):
        self.pw_visible = not self.pw_visible
        self.e_pass.configure(show="" if self.pw_visible else "*")

    def card_row(self, parent, title, subtitle, url, cookie, color, on_click, on_delete):
        """Klickbare Karte mit rundem Profilbild (gespeicherte Accounts und Gruppen)."""
        row = ctk.CTkFrame(parent, fg_color=PANEL, corner_radius=10, border_width=1, border_color=PANEL)
        row.pack(fill="x", pady=4)
        av = make_avatar(row, title or "?", 44, color)
        av.grid(row=0, column=0, rowspan=2, padx=(10, 12), pady=10)
        if url:
            self.load_img(url, 44, cookie, lambda img: set_label_image(av, img))
        n = ctk.CTkLabel(row, text=title, font=("", 14, "bold"), anchor="w")
        n.grid(row=0, column=1, sticky="sw")
        s = ctk.CTkLabel(row, text=subtitle, text_color="#aaaaaa", font=("", 12), anchor="w")
        s.grid(row=1, column=1, sticky="nw")
        row.grid_columnconfigure(1, weight=1)
        ctk.CTkButton(row, text="🗑", width=34, height=34, fg_color="transparent", hover_color="#3a3a3a",
                      command=on_delete).grid(row=0, column=2, rowspan=2, padx=8)

        def enter(_):
            row.configure(border_color=ACCENT)

        def leave(_):
            try:
                w = row.winfo_containing(*row.winfo_pointerxy())
                if w is not None and str(w).startswith(str(row)):
                    return
            except Exception:  # noqa
                pass
            row.configure(border_color=PANEL)

        for w in (row, av, n, s):
            w.bind("<Enter>", enter)
            w.bind("<Leave>", leave)
            w.bind("<Button-1>", lambda e: on_click())
        return row

    def account_row(self, parent, acc):
        ck = "; ".join(f"{k}={v}" for k, v in acc["cookies"].items())
        color = AVATAR_COLORS[sum(map(ord, acc["id"])) % len(AVATAR_COLORS)]
        self.card_row(parent, acc.get("display_name") or "?", acc.get("username", ""), acc.get("avatar_url", ""),
                      ck, color, lambda: self.login_saved(acc), lambda: self.delete_account(acc))

    def delete_account(self, acc):
        remove_account(acc["id"])
        self.build_login()

    # ---------- Login mit gespeichertem Account ----------
    def login_saved(self, acc):
        self.clear_ui()
        ctk.CTkLabel(self, text=f"Melde {acc.get('display_name', '')} an ...", font=("", 16)).pack(expand=True)

        def work():
            client = vrchatapi.ApiClient(vrchatapi.Configuration())
            client.user_agent = USER_AGENT
            apply_cookies(client, acc["cookies"])
            auth = authentication_api.AuthenticationApi(client)
            user = auth.get_current_user()
            return client, auth, user

        def worker():
            try:
                res = work()
                self.after(0, lambda: self.saved_ok(acc, *res))
            except Exception as e:  # noqa
                self.after(0, lambda err=e: self.saved_failed(acc, err))
        threading.Thread(target=worker, daemon=True).start()

    def saved_ok(self, acc, client, auth, user):
        self.client, self.auth, self.current_user = client, auth, user
        self.groups = groups_api.GroupsApi(client)
        self.persisted, self.save_failed, self.account_id = True, False, acc["id"]
        upsert_account({**acc, "display_name": user_info(user)[1], "avatar_url": avatar_url_of(user)})
        self.build_group_select()

    def saved_failed(self, acc, err):
        if is_unauthorized(err):
            remove_account(acc["id"])
            self.build_login(message=f"Login für {acc.get('display_name', '')} ist abgelaufen "
                                     "(Missing Credentials). Bitte neu anmelden.")
        else:
            self.build_login(message=f"Gespeicherter Login konnte nicht geprüft werden: {err}")

    def session_expired(self):
        if self.client is None:
            return
        if self.account_id:
            remove_account(self.account_id)
        self.client = self.auth = self.groups = None
        self.persisted = False
        self.members, self.roles = [], {}
        self.build_login(message="Login abgelaufen (Missing Credentials). Bitte neu anmelden.")

    # ---------- Normaler Login ----------
    def do_login(self):
        u, p = self.e_user.get().strip(), self.e_pass.get()
        if not (u and p):
            self.login_msg.configure(text="Benutzername und Passwort eingeben.", text_color="#ff5555")
            return
        self.save_login = self.var_save.get()
        self.btn_login.configure(state="disabled")
        self.login_msg.configure(text="Melde an ...", text_color="#aaaaaa")

        def work():
            cfg = vrchatapi.Configuration(username=u, password=p)
            client = vrchatapi.ApiClient(cfg)
            client.user_agent = USER_AGENT
            auth = authentication_api.AuthenticationApi(client)
            try:
                user = auth.get_current_user()
                return client, auth, None, user
            except UnauthorizedException as e:
                if e.status != 200:
                    raise RuntimeError("Benutzername oder Passwort falsch.")
                reason = e.reason or ""
                if "Email" in reason:
                    return client, auth, "email", None
                if "2 Factor" in reason or "Two-Factor" in reason:
                    return client, auth, "totp", None
                raise

        def done(res):
            client, auth, kind, user = res
            self.client, self.auth, self.current_user = client, auth, user
            self.groups = groups_api.GroupsApi(client)
            if kind is None:
                self.complete_login()
            else:
                self.login_msg.configure(text="")
                self.open_2fa(kind)

        def worker():
            try:
                res = work()
                self.after(0, lambda: done(res))
            except Exception as e:  # noqa
                self.after(0, lambda err=e: self.login_failed(err))
        threading.Thread(target=worker, daemon=True).start()

    def login_failed(self, err):
        self.btn_login.configure(state="normal")
        self.login_msg.configure(text=f"Login fehlgeschlagen: {err}", text_color="#ff5555")

    def complete_login(self):
        """Nach erfolgreichem Login (inkl. 2FA): optional Session speichern."""
        uid, name, uname = user_info(self.current_user)
        self.account_id = uid
        self.persisted = self.save_failed = False
        if self.save_login:
            cookies = extract_cookies(self.client)
            if "auth" in cookies and upsert_account(
                    {"id": uid, "display_name": name, "username": uname, "cookies": cookies,
                     "avatar_url": avatar_url_of(self.current_user)}):
                self.persisted = True
            else:
                self.save_failed = True
        self.build_group_select()

    # ---------- 2FA in neuem Fenster ----------
    def open_2fa(self, kind):
        def verify(code):
            if kind == "email":
                res = self.auth.verify2_fa_email_code(TwoFactorEmailCode(code))
            else:
                res = self.auth.verify2_fa(TwoFactorAuthCode(code))
            if getattr(res, "verified", True) is False:
                raise RuntimeError("Code wurde nicht akzeptiert.")
            self.current_user = self.auth.get_current_user()

        TwoFADialog(
            self, kind, verify,
            on_success=self.complete_login,
            on_cancel=lambda: self.btn_login.configure(state="normal"),
        )

    # ---------- Schritt 3: Gruppe wählen ----------
    def build_group_select(self):
        self.clear_ui()
        self.title("VRChat Group Manager")
        wrap = ctk.CTkFrame(self, fg_color="transparent")
        wrap.pack(expand=True)
        ctk.CTkFrame(wrap, width=460, height=1, fg_color="transparent").pack()
        ctk.CTkLabel(wrap, text="Gruppe auswählen", font=("", 20, "bold")).pack(pady=(0, 14))
        saved = load_groups()
        for g in saved:
            self.card_row(wrap, g["name"], g["id"], g.get("icon_url", ""), self.cookie(), "#2a2a30",
                          lambda g=g: self.open_group(g["id"]), lambda g=g: self.delete_group(g))
        ctk.CTkLabel(wrap, text="Weitere Gruppe" if saved else "Gruppen-ID eingeben", font=("", 13, "bold"),
                     anchor="w", text_color="#aaaaaa").pack(fill="x", pady=(14, 4))
        row = ctk.CTkFrame(wrap, fg_color="transparent")
        row.pack(fill="x")
        self.e_group = ctk.CTkEntry(row, placeholder_text="Gruppen-ID (grp_...)", height=40)
        self.e_group.pack(side="left", fill="x", expand=True)
        self.btn_open = ctk.CTkButton(row, text="Öffnen", width=90, height=40,
                                      command=lambda: self.open_group(self.e_group.get().strip()))
        self.btn_open.pack(side="right", padx=(8, 0))
        self.e_group.bind("<Return>", lambda e: self.open_group(self.e_group.get().strip()))
        ctk.CTkButton(wrap, text="Account wechseln", height=36, fg_color="transparent", border_width=1,
                      border_color="#33333a", hover_color="#26262b", command=self.logout).pack(fill="x", pady=(18, 0))
        self.group_msg = ctk.CTkLabel(wrap, text="", text_color="#ff5555", wraplength=460)
        self.group_msg.pack(pady=(8, 0))
        if self.save_failed:
            self.group_msg.configure(
                text="Hinweis: Der Login konnte nicht gespeichert werden - beim nächsten Start musst du dich neu anmelden.",
                text_color="#aaaaaa")

    def delete_group(self, g):
        remove_group(g["id"])
        self.build_group_select()

    def open_group(self, gid):
        if not gid.startswith("grp_"):
            self.group_msg.configure(text="Ungültige Gruppen-ID (muss mit grp_ beginnen).", text_color="#ff5555")
            return
        self.btn_open.configure(state="disabled")
        self.group_msg.configure(text="Prüfe Gruppe ...", text_color="#aaaaaa")

        def worker():
            try:
                group = self.groups.get_group(gid)
                name = getattr(group, "name", None) or gid
                icon = getattr(group, "icon_url", "") or ""
                self.after(0, lambda: self.group_ok(gid, name, icon))
            except Exception as e:  # noqa
                self.after(0, lambda err=e: self.group_failed(err))
        threading.Thread(target=worker, daemon=True).start()

    def group_failed(self, err):
        if is_unauthorized(err):
            self.session_expired()
            return
        self.btn_open.configure(state="normal")
        self.group_msg.configure(text=f"Gruppe nicht gefunden oder kein Zugriff: {err}", text_color="#ff5555")

    def group_ok(self, gid, name, icon=""):
        save_group(gid, name, icon)
        self.group_id = gid
        self.group_name = name
        self.title(f"VRChat Group Manager - {name}")
        self.build_main()

    # ---------- Abmelden / Gruppe wechseln ----------
    def logout(self):
        auth, persisted = self.auth, self.persisted

        def do():
            try:
                auth.logout()
            except Exception:  # noqa
                pass
        # gespeicherte Accounts bleiben gültig, nur nicht gespeicherte Sessions werden bei VRChat abgemeldet
        if auth and not persisted:
            threading.Thread(target=do, daemon=True).start()
        self.client = self.auth = self.groups = None
        self.persisted = False
        self.members, self.roles = [], {}
        self.build_login()

    def switch_group(self):
        self.members, self.roles = [], {}
        self.build_group_select()

    # ---------- Hauptfenster (Seitenleiste wie VRCX) ----------
    NAV = (("Instanzen", "🌐"), ("Mitglieder", "👥"), ("Massen-Ban", "🚫"), ("Rollen", "🛡"), ("Audit-Log", "📜"))

    def tab(self, name):
        return self.pages[name]

    def cookie(self):
        return cookie_header(self.client)

    def load_img(self, url, size, cookie, cb, **kw):
        def work():
            try:
                img = fetch_image(url, size, cookie, **kw)
                self.after(0, lambda: cb(img))
            except Exception:  # noqa
                pass
        self.pool.submit(work)

    def build_main(self):
        self.clear_ui()
        self.tabs = self  # build_* greifen über self.tabs.tab(name) auf die Seiten zu
        side = ctk.CTkFrame(self, width=230, fg_color=PANEL, corner_radius=0)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        ctk.CTkLabel(side, text="Group Manager", font=("", 18, "bold"), text_color=ACCENT).pack(anchor="w", padx=18, pady=(18, 2))
        ctk.CTkLabel(side, text=self.group_name, text_color="#aaaaaa", wraplength=190,
                     anchor="w", justify="left").pack(anchor="w", padx=18, pady=(0, 14))
        self.nav = {}
        for name, icon in self.NAV:
            b = ctk.CTkButton(side, text=f"  {icon}   {name}", anchor="w", height=38, fg_color="transparent",
                              hover_color="#26262b", font=("", 14), command=lambda n=name: self.show_page(n))
            b.pack(fill="x", padx=10, pady=2)
            self.nav[name] = b
        for text, cmd in (("Account wechseln", self.logout), ("Gruppe wechseln", self.switch_group)):
            ctk.CTkButton(side, text=text, height=34, fg_color="transparent", border_width=1, border_color="#33333a",
                          hover_color="#26262b", command=cmd).pack(side="bottom", fill="x", padx=10, pady=(2, 10))

        content = ctk.CTkFrame(self, fg_color="transparent")
        content.pack(side="right", fill="both", expand=True)
        self.status = ctk.CTkLabel(content, text="Eingeloggt.", anchor="w", text_color="#aaaaaa")
        self.status.pack(side="bottom", fill="x", padx=16, pady=6)
        host = ctk.CTkFrame(content, fg_color="transparent")
        host.pack(fill="both", expand=True)
        self.pages = {n: ctk.CTkFrame(host, fg_color="transparent") for n in [x[0] for x in self.NAV] + ["Profil"]}
        self.build_members()
        self.build_bulk()
        self.build_roles()
        self.build_audit()
        self.build_instances()
        self.show_page("Mitglieder")
        self.load_roles()
        self.load_members()

    def show_page(self, name):
        for f in self.pages.values():
            f.pack_forget()
        self.pages[name].pack(fill="both", expand=True, padx=14, pady=(14, 0))
        for n, b in self.nav.items():
            b.configure(fg_color="#2a2a30" if n == name else "transparent")

    # ---------- Mitglieder ----------
    def build_members(self):
        tab = self.tabs.tab("Mitglieder")
        bar = ctk.CTkFrame(tab, fg_color="transparent")
        bar.pack(fill="x", pady=(0, 8))
        ctk.CTkButton(bar, text="Laden", command=self.load_members, width=90, fg_color=ACCENT, hover_color="#6a3de8").pack(side="left")
        self.e_search = ctk.CTkEntry(bar, placeholder_text="Suche (Name oder ID)", width=260)
        self.e_search.pack(side="left", padx=8)
        self.e_search.bind("<KeyRelease>", lambda e: self.render_members())
        ctk.CTkButton(bar, text="Auswahl bannen", fg_color="#b32d2d", command=self.ban_selected, width=130).pack(side="right", padx=(8, 0))
        ctk.CTkButton(bar, text="Auswahl kicken", fg_color="#8a5a00", command=self.kick_selected, width=130).pack(side="right", padx=(8, 0))
        ctk.CTkButton(bar, text="Profil", command=self.open_selected_profile, width=90, fg_color="#2a2a30").pack(side="right")
        frame, self.tree_members = make_tree(tab, ("User-ID", "Rollen", "Beigetreten"), (280, 220, 150), icons=True)
        frame.pack(fill="both", expand=True)
        self.tree_members.bind("<Double-1>", lambda e: self.open_selected_profile())

    def load_members(self):
        self.set_status("Lade Mitglieder ...")

        def fetch():
            out, offset, n = [], 0, 100
            while True:
                page = self.groups.get_group_members(self.group_id, n=n, offset=offset)
                out += page
                if len(page) < n:
                    break
                offset += n
                time.sleep(0.5)
            return out

        def done(res):
            self.members = res
            self.render_members()
            self.set_status(f"{len(res)} Mitglieder geladen. Doppelklick öffnet das Profil.")
        self.run(fetch, done)

    def member_name(self, m):
        u = getattr(m, "user", None)
        return getattr(u, "display_name", "") or ""

    def render_members(self):
        q = self.e_search.get().lower().strip()
        tree = self.tree_members
        tree.delete(*tree.get_children())
        cookie, loaded = self.cookie(), 0
        for m in self.members:
            name, uid = self.member_name(m), m.user_id
            if q and q not in name.lower() and q not in uid.lower():
                continue
            roles = ", ".join(self.roles.get(r, r) for r in (m.role_ids or []))
            joined = str(getattr(m, "joined_at", "") or "")[:16]
            tree.insert("", "end", iid=uid, text="  " + name, image=self.photos.get(uid, self.blank),
                        values=(uid, roles, joined))
            url = avatar_url_of(getattr(m, "user", None))
            if url and uid not in self.photos and loaded < 300:
                loaded += 1
                self.load_img(url, 28, cookie, lambda img, u=uid: self.set_row_photo(u, img))

    def set_row_photo(self, uid, img):
        photo = ImageTk.PhotoImage(img)
        self.photos[uid] = photo
        try:
            self.tree_members.item(uid, image=photo)
        except Exception:  # noqa
            pass

    def selected_ids(self):
        return list(self.tree_members.selection())

    def open_selected_profile(self):
        ids = self.selected_ids()
        if ids:
            self.show_profile(ids[0])

    # ---------- Mitglieder-Profil (wie VRCX) ----------
    def show_profile(self, uid):
        page = self.pages["Profil"]
        for w in page.winfo_children():
            w.destroy()
        self.show_page("Profil")
        ctk.CTkButton(page, text="← Zurück", width=90, fg_color="#2a2a30", hover_color="#34343c",
                      command=lambda: self.show_page("Mitglieder")).pack(anchor="w")
        ctk.CTkLabel(page, text="Lade Profil ...", font=("", 16)).pack(pady=40)

        def fetch():
            users = users_api.UsersApi(self.client)
            user = users.get_user(uid)
            try:
                groups = users.get_user_groups(uid)
            except Exception:  # noqa
                groups = None  # Gruppen sind evtl. privat
            raw = {}
            try:
                raw = json.loads(users.get_user(uid, _preload_content=False).data)
            except Exception:  # noqa
                pass
            return user, groups, raw
        self.run(fetch, lambda res: self.render_profile(uid, *res))

    def profile_action(self, uid, name, action):
        verb = "bannen" if action == "ban" else "kicken"
        if messagebox.askyesno("Bestätigen", f"{name} {verb}?"):
            self.bulk_action([uid], action)

    def highlight_json(self, tb, text):
        for tag, color in (("key", "#b69cff"), ("str", "#7ee787"), ("num", "#ffa657"), ("kw", "#79c0ff")):
            tb.tag_config(tag, foreground=color)
        tb.tag_config("match", background="#5b3fd0")
        for ln, line in enumerate(text.split("\n"), 1):
            for m in JSON_TOKEN.finditer(line):
                if m.group(1):
                    tag, (a, b) = ("key" if m.group(2) else "str"), m.span(1)
                elif m.group(3):
                    tag, (a, b) = "kw", m.span(3)
                else:
                    tag, (a, b) = "num", m.span(4)
                tb.tag_add(tag, f"{ln}.{a}", f"{ln}.{b}")
        tb._textbox.tag_raise("match")

    def build_json_view(self, parent, sources, title="profil"):
        """JSON-Ansicht mit Quellenwahl, Syntax-Farben, Suche, Kopieren und Speichern."""
        bar = ctk.CTkFrame(parent, fg_color="transparent")
        bar.pack(fill="x", padx=10, pady=(10, 4))
        seg = ctk.CTkSegmentedButton(bar, values=list(sources), command=lambda v: show(v))
        seg.pack(side="left")
        ctk.CTkButton(bar, text="Speichern", width=90, fg_color="#2a2a30", hover_color="#34343c",
                      command=lambda: save()).pack(side="right", padx=(6, 0))
        ctk.CTkButton(bar, text="Kopieren", width=90, fg_color="#2a2a30", hover_color="#34343c",
                      command=lambda: copy()).pack(side="right")
        q = ctk.CTkEntry(bar, placeholder_text="Suchen", width=170)
        q.pack(side="right", padx=8)
        hits = ctk.CTkLabel(bar, text="", text_color="#8b8b95")
        hits.pack(side="right")
        tb = ctk.CTkTextbox(parent, font=("Consolas", 12), wrap="none")
        tb.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        state = {"text": ""}

        def find(_=None):
            tb.tag_remove("match", "1.0", "end")
            term = q.get().strip()
            if not term:
                hits.configure(text="")
                return
            n, idx = 0, "1.0"
            while n < 2000:
                idx = tb.search(term, idx, stopindex="end", nocase=True)
                if not idx:
                    break
                end = f"{idx}+{len(term)}c"
                tb.tag_add("match", idx, end)
                idx, n = end, n + 1
            hits.configure(text=f"{n} Treffer")

        def show(name):
            state["text"] = json.dumps(sources[name], indent=2, default=str)  # ASCII-sicher (Emojis als \uXXXX)
            tb.configure(state="normal")
            tb.delete("1.0", "end")
            tb.insert("1.0", state["text"])
            self.highlight_json(tb, state["text"])
            tb.configure(state="disabled")
            find()

        def copy():
            self.clipboard_clear()
            self.clipboard_append(state["text"])
            self.set_status("JSON in die Zwischenablage kopiert.")

        def save():
            path = filedialog.asksaveasfilename(
                defaultextension=".json", filetypes=[("JSON", "*.json")],
                initialfile=re.sub(r"[^\w.-]+", "_", f"{title}-{seg.get()}") + ".json")
            if path:
                Path(path).write_text(state["text"], encoding="utf-8")
                self.set_status(f"Gespeichert: {path}")
        q.bind("<KeyRelease>", find)
        first = list(sources)[0]
        seg.set(first)
        show(first)

    def section(self, parent, title):
        card = ctk.CTkFrame(parent, fg_color=PANEL, corner_radius=12)
        ctk.CTkLabel(card, text=title.upper(), font=("", 11, "bold"), text_color="#8b8b95",
                     anchor="w").pack(fill="x", padx=14, pady=(10, 4))
        ctk.CTkFrame(card, height=1, fg_color="#2a2a30").pack(fill="x", padx=14)
        body = ctk.CTkFrame(card, fg_color="transparent")
        body.pack(fill="x", padx=14, pady=10)
        return card, body

    def kv_rows(self, body, rows):
        body.grid_columnconfigure(1, weight=1)
        for i, (k, v) in enumerate(rows):
            ctk.CTkLabel(body, text=k, text_color="#8b8b95", anchor="w").grid(row=i, column=0, sticky="w", pady=3)
            ctk.CTkLabel(body, text=v, anchor="e", justify="right", wraplength=200).grid(
                row=i, column=1, sticky="e", padx=(12, 0), pady=3)

    def render_profile(self, uid, user, groups, raw=None):
        try:
            self._render_profile(uid, user, groups, raw)
        except Exception:  # noqa
            err = traceback.format_exc()
            print(err)
            page = self.pages["Profil"]
            ctk.CTkLabel(page, text="Das Profil konnte nicht vollständig angezeigt werden:",
                         text_color="#ff5555").pack(anchor="w", pady=(10, 2))
            box = ctk.CTkTextbox(page, height=150)
            box.pack(fill="x")
            box.insert("1.0", err)
            box.configure(state="disabled")

    def _render_profile(self, uid, user, groups, raw=None):
        raw = raw or {}
        page = self.pages["Profil"]
        for w in page.winfo_children():
            w.destroy()
        cookie = self.cookie()
        g = lambda attr, default="": (getattr(user, attr, None) or raw.get(camel(attr)) or raw.get(attr) or default)  # noqa
        name = g("display_name", uid)
        tags = g("tags", [])
        fmt = lambda v: (str(v or "-")[:16]).replace("T", " ")  # noqa

        # ----- Kopfzeile mit Aktionen
        top = ctk.CTkFrame(page, fg_color="transparent")
        top.pack(fill="x", pady=(0, 8))
        ctk.CTkButton(top, text="← Zurück", width=90, fg_color="#2a2a30", hover_color="#34343c",
                      command=lambda: self.show_page("Mitglieder")).pack(side="left")
        ctk.CTkButton(top, text="ID kopieren", width=100, fg_color="#2a2a30", hover_color="#34343c",
                      command=lambda: (self.clipboard_clear(), self.clipboard_append(uid))).pack(side="right")
        ctk.CTkButton(top, text="Kicken", width=90, fg_color="#8a5a00", hover_color="#a06a00",
                      command=lambda: self.profile_action(uid, name, "kick")).pack(side="right", padx=8)
        ctk.CTkButton(top, text="Bannen", width=90, fg_color="#b32d2d", hover_color="#c83a3a",
                      command=lambda: self.profile_action(uid, name, "ban")).pack(side="right")

        # ----- linke Spalte: Profilkarte
        left = ctk.CTkScrollableFrame(page, width=320, fg_color="transparent")
        left.pack(side="left", fill="y", padx=(0, 12))
        head = ctk.CTkFrame(left, fg_color=PANEL, corner_radius=14)
        head.pack(fill="x", pady=(0, 10))
        banner = image_holder(head, 310, 130, PANEL)
        banner.pack(padx=4, pady=(4, 0))
        info = ctk.CTkFrame(head, fg_color="transparent")
        info.pack(fill="x", padx=14, pady=(52, 14))
        av = make_avatar(head, name, 88)
        av.place(x=16, y=84)
        banner_url = g("profile_pic_override") or g("current_avatar_image_url")
        if banner_url:
            self.load_img(banner_url, (310, 130), cookie, lambda img: set_label_image(banner, img, (310, 130)), shape="round")
        circle_url = g("user_icon") or g("current_avatar_thumbnail_image_url") or avatar_url_of(user)
        if circle_url:
            self.load_img(circle_url, 88, cookie, lambda img: set_label_image(av, img, 88), ring=4)

        ctk.CTkLabel(info, text=name, font=("", 22, "bold"), anchor="w", justify="left", wraplength=290).pack(fill="x")
        if g("pronouns"):
            ctk.CTkLabel(info, text=g("pronouns"), font=("Consolas", 12), text_color="#cfcfd6", anchor="w",
                         justify="left", wraplength=290).pack(fill="x", pady=(2, 0))
        raw = g("status")
        status = str(getattr(raw, "value", raw)).lower()
        ctk.CTkLabel(info, text=f"●  {g('status_description') or status}", anchor="w", justify="left",
                     text_color=STATUS_COLORS.get(status, "#6b7280"), wraplength=290).pack(fill="x", pady=(6, 6))
        row1 = ctk.CTkFrame(info, fg_color="transparent")
        row1.pack(fill="x", pady=2)
        rank = next((label for tag, label in RANKS if tag in tags), "Visitor")
        chip(row1, rank, ACCENT).pack(side="left", padx=(0, 4))
        plat = PLATFORMS.get(str(g("last_platform")).lower())
        if plat:
            chip(row1, plat, "#3b82f6").pack(side="left", padx=4)
        if g("is_friend", False):
            chip(row1, "Freund", "#22c55e").pack(side="left", padx=4)
        langs = [t[9:] for t in tags if t.startswith("language_")][:4]
        if langs:
            row2 = ctk.CTkFrame(info, fg_color="transparent")
            row2.pack(fill="x", pady=2)
            for code in langs:
                chip(row2, f"{LANGS.get(code, code.upper())} ({code})", "#cfcfd6").pack(side="left", padx=(0, 4))
        badges = [SimpleNamespace(badge_image_url=b.get("badgeImageUrl", ""), showcased=b.get("showcased", True))
                  if isinstance(b, dict) else b for b in g("badges", [])]
        badges = [b for b in badges if getattr(b, "showcased", True)][:8]
        if badges:
            row3 = ctk.CTkFrame(info, fg_color="transparent")
            row3.pack(fill="x", pady=(8, 0))
            for b in badges:
                lbl = image_holder(row3, 34, 34, PANEL)
                lbl.pack(side="left", padx=2)
                if getattr(b, "badge_image_url", ""):
                    self.load_img(b.badge_image_url, 34, cookie, lambda img, l=lbl: set_label_image(l, img, 34), shape="round")
        clone = getattr(user, "allow_avatar_copying", None)
        if clone is not None:
            sub = ctk.CTkFrame(info, fg_color="transparent")
            sub.pack(fill="x", pady=(10, 0))
            self.kv_rows(sub, [("Avatar Cloning", "Aktiviert" if clone else "Deaktiviert")])

        card, body = self.section(left, "Avatar")
        card.pack(fill="x", pady=(0, 10))
        thumb = image_holder(body, 64, 64, PANEL)
        thumb.pack(side="right")
        if g("current_avatar_thumbnail_image_url"):
            self.load_img(g("current_avatar_thumbnail_image_url"), (64, 64), cookie,
                          lambda img: set_label_image(thumb, img, (64, 64)), shape="round")
        atags = [t.replace("author_tag_", "") for t in g("current_avatar_tags", [])][:6]
        ctk.CTkLabel(body, text=", ".join(atags) if atags else "Keine Avatar-Tags", wraplength=200, justify="left",
                     anchor="w", text_color="#cfcfd6").pack(side="left", fill="x", expand=True)

        rep = next((x for x in (groups or []) if getattr(x, "is_representing", False)), None)
        if rep:
            card, body = self.section(left, "Repräsentierte Gruppe")
            card.pack(fill="x")
            ctk.CTkLabel(body, text=getattr(rep, "name", ""), font=("", 14, "bold"), anchor="w").pack(fill="x")
            ctk.CTkLabel(body, text=f"({getattr(rep, 'member_count', 0)})", text_color="#8b8b95", anchor="w").pack(fill="x")
            rb = image_holder(body, 282, 80, PANEL)
            rb.pack(pady=(8, 0))
            if getattr(rep, "banner_url", ""):
                self.load_img(rep.banner_url, (282, 80), cookie, lambda img: set_label_image(rb, img, (282, 80)), shape="round")

        # ----- rechte Seite: Tabs Info / Gruppen
        right = ctk.CTkFrame(page, fg_color="transparent")
        right.pack(side="left", fill="both", expand=True)
        info_tab = ctk.CTkScrollableFrame(right, fg_color="transparent")
        grp = ctk.CTkFrame(right, fg_color=PANEL, corner_radius=12)
        jf = ctk.CTkFrame(right, fg_color=PANEL, corner_radius=12)
        views = {"Info": info_tab, "Gruppen": grp, "JSON": jf}

        def switch(v):
            for f in views.values():
                f.pack_forget()
            views[v].pack(fill="both", expand=True)
        seg = ctk.CTkSegmentedButton(right, values=list(views), command=switch)
        seg.pack(anchor="w", pady=(0, 8))
        seg.set("Info")
        switch("Info")

        info_tab.grid_columnconfigure(0, weight=3)
        info_tab.grid_columnconfigure(1, weight=2, minsize=300)
        c, b = self.section(info_tab, "Bio")
        c.grid(row=0, column=0, sticky="nsew", padx=(0, 6), pady=(0, 8))
        box = ctk.CTkTextbox(b, height=220, wrap="word")
        box.pack(fill="x")
        bio_text = g("bio") or "Keine Bio hinterlegt (oder von VRChat nicht freigegeben)."
        try:
            box.insert("1.0", bio_text)
        except Exception:  # noqa  (z. B. Zeichen, die Tk nicht darstellen kann)
            box.insert("1.0", "".join(c if ord(c) <= 0xFFFF else "□" for c in bio_text))
        box.configure(state="disabled")
        for link in (g("bio_links", []) or raw.get("bioLinks") or [])[:5]:
            ctk.CTkLabel(b, text=link, text_color=ACCENT, anchor="w", wraplength=360).pack(fill="x", pady=(4, 0))
        if g("note"):
            c, b = self.section(info_tab, "Notiz")
            c.grid(row=1, column=0, sticky="nsew", padx=(0, 6), pady=(0, 8))
            ctk.CTkLabel(b, text=g("note"), anchor="w", justify="left", wraplength=360).pack(fill="x")

        loc = str(g("location", "")).lower()
        loc_text = ("Offline" if loc in ("", "offline") else "Privat" if loc == "private"
                    else "Unterwegs" if loc == "traveling" else "In einer Instanz")
        c, b = self.section(info_tab, "Info")
        c.grid(row=0, column=1, sticky="nsew", padx=(6, 0), pady=(0, 8))
        self.kv_rows(b, [("Letzte Aktivität", fmt(g("last_activity"))), ("Letzter Login", fmt(g("last_login"))),
                         ("VRChat-Beitritt", str(g("date_joined", "-"))), ("Standort", loc_text)])
        member = next((m for m in self.members if m.user_id == uid), None)
        sources = {}
        if raw:
            sources["Benutzer (API)"] = raw
        sources["Benutzer (Modell)"] = to_plain(user)
        sources["Gruppen-Mitglied"] = to_plain(member) if member else None
        sources["Gruppen des Users"] = [to_plain(x) for x in groups] if groups is not None else None
        self.build_json_view(jf, sources, name)
        ids = getattr(member, "role_ids", None) or []
        roles = ", ".join(self.roles.get(r, r[:12] + "…") for r in ids) or "-"
        c, b = self.section(info_tab, "In dieser Gruppe")
        c.grid(row=1, column=1, sticky="nsew", padx=(6, 0), pady=(0, 8))
        self.kv_rows(b, [("Beigetreten", fmt(getattr(member, "joined_at", ""))), ("Rollen", roles), ("User-ID", uid)])

        # ----- Gruppen-Tab (Raster wie VRCX)
        gl = groups or []
        gh = ctk.CTkFrame(grp, fg_color="transparent")
        gh.pack(fill="x", padx=14, pady=(12, 6))
        ctk.CTkLabel(gh, text=f"Gesamt {len(gl)}" if groups is not None else "Gruppen nicht einsehbar",
                     font=("", 14, "bold")).pack(side="left")
        q = ctk.CTkEntry(gh, placeholder_text="Gruppen suchen", width=220)
        q.pack(side="right")
        sc = ctk.CTkScrollableFrame(grp, fg_color="transparent")
        sc.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        def render(_=None):
            for w in sc.winfo_children():
                w.destroy()
            t = q.get().lower().strip()
            items = [x for x in gl if t in (getattr(x, "name", "") or "").lower()]
            for i, x in enumerate(items):
                gname = getattr(x, "name", "") or ""
                cell = ctk.CTkFrame(sc, fg_color="transparent")
                cell.grid(row=i // 3, column=i % 3, sticky="w", padx=8, pady=6)
                ic = make_avatar(cell, gname, 38)
                ic.grid(row=0, column=0, rowspan=2, padx=(0, 8))
                if getattr(x, "icon_url", ""):
                    self.load_img(x.icon_url, 38, cookie, lambda img, l=ic: set_label_image(l, img, 38))
                ctk.CTkLabel(cell, text=gname if len(gname) < 20 else gname[:19] + "…", font=("", 13, "bold"),
                             anchor="w").grid(row=0, column=1, sticky="sw")
                ctk.CTkLabel(cell, text=f"({getattr(x, 'member_count', 0)})", text_color="#8b8b95",
                             anchor="w").grid(row=1, column=1, sticky="nw")
        q.bind("<KeyRelease>", render)
        render()

    def ban_selected(self):
        ids = self.selected_ids()
        if ids and messagebox.askyesno("Bannen", f"{len(ids)} Mitglied(er) bannen?"):
            self.bulk_action(ids, "ban")

    def kick_selected(self):
        ids = self.selected_ids()
        if ids and messagebox.askyesno("Kicken", f"{len(ids)} Mitglied(er) kicken?"):
            self.bulk_action(ids, "kick")

    # ================= BEREICH 1: INSTANCE MODERATION =================
    def mod_name(self):
        return user_info(self.current_user)[1] if self.current_user else "?"

    def name_of(self, uid):
        m = next((m for m in self.members if m.user_id == uid), None)
        if m:
            return self.member_name(m)
        p = next((p for p in self.watcher.players.values() if p["uid"] == uid), None)
        return p["name"] if p else uid

    def _tag(self, parent, title, tag, color):
        h = ctk.CTkFrame(parent, fg_color="transparent")
        h.pack(fill="x", padx=14, pady=(10, 4))
        ctk.CTkLabel(h, text=title, font=("", 11, "bold"), text_color="#8b8b95").pack(side="left")
        ctk.CTkLabel(h, text=tag, font=("", 11, "bold"), text_color=color).pack(side="left", padx=8)
        return h

    def build_instances(self):
        tab = self.pages["Instanzen"]
        top = ctk.CTkFrame(tab, fg_color=PANEL, corner_radius=12)
        top.pack(fill="x", pady=(0, 10))
        self._tag(top, "AKTUELLE INSTANZ", "LOCAL · aus dem VRChat-Log", "#7ee787")
        self.inst_info = ctk.CTkLabel(top, text="", anchor="w", justify="left", font=("Consolas", 12))
        self.inst_info.pack(fill="x", padx=16, pady=(0, 12))

        mid = ctk.CTkFrame(tab, fg_color="transparent")
        mid.pack(fill="both", expand=True)
        feed = ctk.CTkFrame(mid, fg_color=PANEL, corner_radius=12, width=290)
        feed.pack(side="right", fill="y", padx=(10, 0))
        feed.pack_propagate(False)
        ctk.CTkLabel(feed, text="JOIN / LEAVE", font=("", 11, "bold"), text_color="#8b8b95",
                     anchor="w").pack(fill="x", padx=12, pady=(10, 4))
        self.inst_feed = ctk.CTkTextbox(feed, fg_color="transparent", font=("Consolas", 11))
        self.inst_feed.pack(fill="both", expand=True, padx=6, pady=(0, 6))
        frame, self.inst_tree = make_tree(mid, ("User-ID", "Seit", "Gruppe / Rollen"), (270, 70, 200), icons=True)
        frame.pack(side="left", fill="both", expand=True)
        self.inst_tree.bind("<Double-1>", lambda e: self.open_moderation_selected())

        bottom = ctk.CTkFrame(tab, fg_color=PANEL, corner_radius=12)
        bottom.pack(fill="x", pady=(10, 0))
        h = self._tag(bottom, "AKTIVE GRUPPEN-INSTANZEN", "VRCHAT API", "#79c0ff")
        ctk.CTkButton(h, text="Aktualisieren", width=110, command=self.load_group_instances).pack(side="right")
        f2, self.ginst_tree = make_tree(bottom, ("Welt", "Instanz", "Region", "Typ", "Gruppenmitglieder"),
                                        (230, 130, 70, 110, 130))
        f2.configure(height=170)
        f2.pack(fill="x", padx=10, pady=(0, 10))
        f2.pack_propagate(False)
        self.ginst_tree.bind("<Double-1>", lambda e: self.show_instance_details())
        self._inst_seen, self._inst_loc_fetched, self._ginst_age = -1, "", 0
        self.after(500, self._tick_instances)
        self.after(1500, self.load_group_instances)

    def _tick_instances(self):
        try:
            if not self.inst_tree.winfo_exists():
                return
        except Exception:  # noqa
            return
        if self.watcher.version != self._inst_seen:
            self._inst_seen = self.watcher.version
            self.render_instance()
        self._ginst_age += 1
        if self._ginst_age >= 60 and self.pages["Instanzen"].winfo_ismapped():
            self._ginst_age = 0
            self.load_group_instances()  # Gruppen-Instanzen nur jede Minute und nur bei sichtbarer Seite
        self.after(1000, self._tick_instances)

    def render_instance(self):
        w = self.watcher
        loc = parse_location(w.location)
        d = self._inst_detail if self._inst_detail.get("_loc") == w.location else {}
        if not loc["valid"]:
            text = w.error or "Du bist gerade in keiner Instanz (oder VRChat läuft nicht)."
        else:
            gname = self.group_name if loc["group_id"] and loc["group_id"] == self.group_id else loc["group_id"]
            cap = d.get("capacity")
            text = "\n".join([
                f"WELT      {w.world_name or (d.get('world') or {}).get('name') or loc['world_id']}",
                f"INSTANZ   #{loc['name']}   {loc['type']}   Region {loc['region']}",
                f"GRUPPE    {gname or '-'}" + (f"  ({loc['group_access']})" if loc["group_access"] else ""),
                f"OWNER     {loc['owner_id'] or d.get('ownerId') or '-'}",
                f"SPIELER   {len(w.players)}" + (f" / {cap}" if cap else ""),
                f"ID        {loc['raw']}"])
        self.inst_info.configure(text=text)

        tree = self.inst_tree
        tree.delete(*tree.get_children())
        for p in sorted(w.players.values(), key=lambda p: p["name"].lower()):
            uid = p["uid"]
            member = next((m for m in self.members if uid and m.user_id == uid), None)
            if member:
                grp = ", ".join(self.roles.get(r, r) for r in (member.role_ids or [])) or "Mitglied"
            else:
                grp = "—"
            tree.insert("", "end", iid=uid or "name:" + p["name"], text="  " + p["name"], image=self.blank,
                        values=(uid or "(keine ID im Log)", f"{p['since']:%H:%M}", grp))
        self.inst_feed.configure(state="normal")
        self.inst_feed.delete("1.0", "end")
        self.inst_feed.insert("1.0", "\n".join(w.events) or "Noch keine Ereignisse seit dem Start.")
        self.inst_feed.configure(state="disabled")

        if loc["valid"] and w.location != self._inst_loc_fetched and self.client:
            self._inst_loc_fetched = location = w.location

            def done(res):
                self._inst_detail = {**(res or {}), "_loc": location}
                self._inst_seen = -1
            self.run(lambda: self.rest.instance(location), done)  # einmal pro Instanzwechsel (Kapazität, Owner)

    def open_moderation_selected(self):
        sel = self.inst_tree.selection()
        if not sel:
            return
        if sel[0].startswith("name:"):
            messagebox.showinfo("Keine User-ID", "Für diesen Spieler steht keine User-ID im VRChat-Log.\n"
                                "Moderationsaktionen brauchen die User-ID.")
            return
        self.open_moderation(sel[0], self.name_of(sel[0]))

    def load_group_instances(self):
        if not self.client:
            return

        def done(items):
            t = self.ginst_tree
            if not t.winfo_exists():
                return
            t.delete(*t.get_children())
            for it in items or []:
                loc = it.get("location") or ""
                p, world = parse_location(loc), it.get("world") or {}
                t.insert("", "end", iid=loc or it.get("instanceId"),
                         values=(world.get("name", p["world_id"]), "#" + p["name"], p["region"], p["type"],
                                 it.get("memberCount", "")))
            self.set_status(f"{len(items or [])} aktive Gruppen-Instanzen.")
        self.run(lambda: self.rest.group_instances(self.group_id), done)

    def show_instance_details(self):
        sel = self.ginst_tree.selection()
        if not sel:
            return
        loc = sel[0]

        def done(d):
            d, p = d or {}, parse_location(loc)
            lines = [f"Welt: {(d.get('world') or {}).get('name', p['world_id'])}",
                     f"Instanz: #{p['name']} ({p['type']}, Region {p['region']})",
                     f"Spieler: {d.get('userCount', d.get('n_users', '?'))} / {d.get('capacity', '?')}",
                     f"Owner: {d.get('ownerId') or p['owner_id'] or '-'}", f"Location: {loc}", ""]
            users = d.get("users") or []
            if users:
                lines += ["Spieler laut API:"] + [f"  {u.get('displayName')} ({u.get('id')})" for u in users[:40]]
            else:
                lines.append("Die API liefert für diese Instanz keine Spielerliste.\n"
                             "Eine Live-Spielerliste gibt es nur für die Instanz, in der du selbst bist (lokal, VRChat-Log).")
            messagebox.showinfo("Instanz-Details", "\n".join(lines))
        self.run(lambda: self.rest.instance(loc), done)

    # ---------- Moderationspanel ----------
    MOD_LABELS = {"warn": "Warnen", "note": "Notiz", "group_kick": "Aus Gruppe entfernen", "group_ban": "Gruppen-Ban",
                  "group_unban": "Ban aufheben", "block": "Blockieren", "unblock": "Entblocken",
                  "mute": "Stummschalten", "unmute": "Entmuten", "instance_kick": "Aus Instanz kicken"}

    def open_moderation(self, uid, name):
        win = ctk.CTkToplevel(self)
        win.title(f"Moderation - {name}")
        win.geometry("580x760")
        win.configure(fg_color=BG)
        win.transient(self)
        win.after(200, win.lift)
        sc = ctk.CTkScrollableFrame(win, fg_color="transparent")
        sc.pack(fill="both", expand=True, padx=12, pady=12)
        ctk.CTkLabel(sc, text=name, font=("", 22, "bold"), anchor="w").pack(fill="x")
        info = ctk.CTkLabel(sc, text=f"User ID:   {uid}\nLade Infos ...", anchor="w", justify="left",
                            font=("Consolas", 12))
        info.pack(fill="x", pady=(4, 8))

        def section(title, tag, color, keys):
            f = ctk.CTkFrame(sc, fg_color=PANEL, corner_radius=12)
            f.pack(fill="x", pady=5)
            self._tag(f, title, tag, color)
            row = ctk.CTkFrame(f, fg_color="transparent")
            row.pack(fill="x", padx=10, pady=(0, 10))
            colors = {"group_ban": "#b32d2d", "group_kick": "#8a5a00", "block": "#7a2d2d"}
            for k in keys:
                ctk.CTkButton(row, text=self.MOD_LABELS[k], width=124, fg_color=colors.get(k, "#2a2a30"),
                              hover_color="#3a3a42",
                              command=lambda k=k: self.mod_action(win, uid, name, k, refresh)).pack(side="left", padx=3, pady=3)
            return f

        section("LOKAL", "LOCAL", "#7ee787", ["warn", "note"])
        g = section("GRUPPE " + self.group_name.upper(), "VRCHAT API", "#79c0ff", ["group_kick", "group_ban", "group_unban"])
        ctk.CTkButton(g, text="Profil / Rollen öffnen", fg_color="#2a2a30", hover_color="#3a3a42",
                      command=lambda: (win.destroy(), self.show_profile(uid))).pack(anchor="w", padx=13, pady=(0, 10))
        section("PERSÖNLICH", "VRCHAT API · betrifft nur deinen Account", "#79c0ff",
                ["block", "unblock", "mute", "unmute"])
        f = ctk.CTkFrame(sc, fg_color=PANEL, corner_radius=12)
        f.pack(fill="x", pady=5)
        self._tag(f, "INSTANZ", "⚠ NICHT VERFÜGBAR", "#f59e0b")
        ctk.CTkLabel(f, text=ACTIONS["instance_kick"][1], wraplength=520, justify="left", anchor="w",
                     text_color="#bbbbbb").pack(fill="x", padx=16, pady=(0, 12))

        msg = ctk.CTkLabel(sc, text="", anchor="w", justify="left", wraplength=520)
        msg.pack(fill="x", pady=(6, 0))
        hf = ctk.CTkFrame(sc, fg_color=PANEL, corner_radius=12)
        hf.pack(fill="x", pady=5)
        self._tag(hf, "MODERATIONSHISTORIE", "LOCAL", "#7ee787")
        hist = ctk.CTkTextbox(hf, height=220, fg_color="transparent", font=("Consolas", 12))
        hist.pack(fill="x", padx=8, pady=(0, 8))

        def refresh(text="", error=False):
            if not hist.winfo_exists():
                return
            if text:
                msg.configure(text=text, text_color="#ff5555" if error else "#7ee787")
            entries = self.modstore.history(uid)
            hist.configure(state="normal")
            hist.delete("1.0", "end")
            hist.insert("1.0", "\n\n".join(
                f"{datetime.fromisoformat(e['date']):%d.%m.%Y %H:%M}  {e['action']}  [{e['source']}]\n"
                f"{e['reason'] or '-'}   (von {e['moderator']})" for e in entries) or "Noch keine Einträge.")
            hist.configure(state="disabled")
        refresh()

        def load():
            lines = [f"User ID:   {uid}"]
            try:
                u = self.rest.user(uid) or {}
                rank = next((lbl for t, lbl in RANKS if t in (u.get("tags") or [])), "Visitor")
                lines += [f"Status:    {u.get('status', '?')}  {u.get('statusDescription') or ''}".rstrip(),
                          f"Platform:  {u.get('last_platform', '?')}", f"Trust:     {rank}"]
            except VRCError as e:
                lines.append(f"Userdaten: {e}")
            p = parse_location(self.watcher.location)
            if p["valid"] and any(pl["uid"] == uid for pl in self.watcher.players.values()):
                lines.append(f"Instanz:   {self.watcher.world_name or p['world_id']} #{p['name']} (mit dir)")
            try:
                m = self.rest.group_member(self.group_id, uid) or {}
                roles = [self.roles.get(r, r) for r in m.get("roleIds", [])]
                lines.append(f"Gruppe:    Mitglied, Rollen: {', '.join(roles) or 'keine'}")
            except VRCError as e:
                lines.append("Gruppe:    kein Mitglied" if e.status == 404 else f"Gruppe:    {e}")
            try:
                mods = {x.get("type") for x in self.rest.player_moderations() if x.get("targetUserId") == uid}
                if mods:
                    lines.append("Bei dir:   " + ", ".join(sorted(mods)))
            except VRCError:
                pass
            text = "\n".join(lines)
            self.after(0, lambda: info.winfo_exists() and info.configure(text=text))
        threading.Thread(target=load, daemon=True).start()

    def mod_action(self, win, uid, name, key, done_cb):
        kind, desc = ACTIONS[key]
        label = self.MOD_LABELS[key]
        reason = ""
        if key in ("warn", "note", "group_kick", "group_ban"):
            reason = ctk.CTkInputDialog(title=label, text=f"{desc}\n\nGrund / Text:").get_input()
            if reason is None or (kind == "LOCAL" and not reason.strip()):
                return
        if key in ("group_kick", "group_ban", "group_unban", "block") and not messagebox.askyesno(
                "Bestätigen", f"{label}: {name}?\n\n{desc}", parent=win):
            return
        if kind == "LOCAL":
            self.modstore.add(uid, name, key.upper(), reason, self.mod_name(), "LOCAL", self.group_id)
            done_cb(f"✓ {label} lokal gespeichert.")
            return
        gid = self.group_id
        calls = {"group_kick": lambda: self.rest.group_kick(gid, uid),
                 "group_ban": lambda: self.rest.group_ban(gid, uid),
                 "group_unban": lambda: self.rest.group_unban(gid, uid),
                 "block": lambda: self.rest.moderate(uid, "block"),
                 "unblock": lambda: self.rest.unmoderate(uid, "block"),
                 "mute": lambda: self.rest.moderate(uid, "mute"),
                 "unmute": lambda: self.rest.unmoderate(uid, "mute")}

        def worker():
            try:
                calls[key]()
                self.modstore.add(uid, name, key.upper(), reason, self.mod_name(), "VRCHAT API", gid)
                self.after(0, lambda: done_cb(f"✓ {label} ausgeführt (VRChat API)."))
            except VRCError as e:
                self.after(0, lambda err=e: done_cb(f"✗ {label} fehlgeschlagen:\n{err}", error=True))
                if e.status == 401:
                    self.after(0, self.session_expired)
        threading.Thread(target=worker, daemon=True).start()

    def bulk_action(self, ids, action, log=None):
        gid = self.group_id

        def work():
            ok = 0
            for i, uid in enumerate(ids, 1):
                try:
                    if action == "ban":
                        self.groups.ban_group_member(gid, BanGroupMemberRequest(user_id=uid))
                    else:
                        self.groups.kick_group_member(gid, uid)
                    ok += 1
                    self.modstore.add(uid, self.name_of(uid), "GROUP_BAN" if action == "ban" else "GROUP_KICK",
                                      "", self.mod_name(), "VRCHAT API", gid)
                    msg = f"[{i}/{len(ids)}] OK {action}: {uid}"
                except ApiException as e:
                    msg = f"[{i}/{len(ids)}] FEHLER {uid}: {e.status} {e.reason}"
                    if e.status == 401:
                        self.after(0, self.session_expired)
                        return ok
                self.after(0, lambda m=msg: (self.set_status(m), log and log(m)))
                time.sleep(BAN_DELAY)
            return ok
        self.run(work, lambda ok: self.set_status(f"Fertig: {ok}/{len(ids)} erfolgreich."))

    # ---------- Massen-Ban ----------
    def build_bulk(self):
        tab = self.tabs.tab("Massen-Ban")
        ctk.CTkLabel(tab, text="User-IDs (usr_...), eine pro Zeile:").pack(anchor="w", padx=5, pady=5)
        self.t_ids = ctk.CTkTextbox(tab, height=250)
        self.t_ids.pack(fill="x", padx=5)
        ctk.CTkButton(tab, text="Alle bannen", fg_color="#b32d2d", command=self.bulk_ban).pack(anchor="w", padx=5, pady=8)
        self.t_log = ctk.CTkTextbox(tab, height=200)
        self.t_log.pack(fill="both", expand=True, padx=5, pady=5)

    def bulk_ban(self):
        ids = [l.strip() for l in self.t_ids.get("1.0", "end").splitlines() if l.strip().startswith("usr_")]
        if not ids:
            messagebox.showinfo("Hinweis", "Keine gültigen User-IDs gefunden.")
            return
        if messagebox.askyesno("Massen-Ban", f"{len(ids)} User bannen?"):
            self.bulk_action(ids, "ban", log=lambda m: (self.t_log.insert("end", m + "\n"), self.t_log.see("end")))

    # ---------- Rollen ----------
    def build_roles(self):
        tab = self.tabs.tab("Rollen")
        bar = ctk.CTkFrame(tab, fg_color="transparent")
        bar.pack(fill="x", pady=5)
        ctk.CTkButton(bar, text="Rollen laden", command=self.load_roles, width=110).pack(side="left", padx=5)
        self.e_role_user = ctk.CTkEntry(bar, placeholder_text="User-ID (usr_...)", width=260)
        self.e_role_user.pack(side="left", padx=5)
        ctk.CTkButton(bar, text="Rolle zuweisen", command=lambda: self.change_role(True), width=120).pack(side="left", padx=5)
        ctk.CTkButton(bar, text="Rolle entziehen", command=lambda: self.change_role(False), width=120).pack(side="left", padx=5)
        frame, self.tree_roles = make_tree(tab, ("Name", "Rollen-ID", "Beschreibung"), (200, 280, 380))
        frame.pack(fill="both", expand=True)

    def load_roles(self):
        def done(roles):
            self.roles = {r.id: r.name for r in roles}
            self.tree_roles.delete(*self.tree_roles.get_children())
            for r in roles:
                self.tree_roles.insert("", "end", values=(r.name, r.id, getattr(r, "description", "") or ""))
            self.set_status(f"{len(roles)} Rollen geladen.")
            if self.members:
                self.render_members()
        self.run(lambda: self.groups.get_group_roles(self.group_id), done)

    def change_role(self, add):
        uid = self.e_role_user.get().strip()
        sel = self.tree_roles.selection()
        if not uid.startswith("usr_") or not sel:
            messagebox.showinfo("Hinweis", "User-ID eingeben und eine Rolle in der Liste auswählen.")
            return
        role_id = self.tree_roles.item(sel[0])["values"][1]

        def work():
            if add:
                self.groups.add_group_member_role(self.group_id, uid, role_id)
            else:
                self.groups.remove_group_member_role(self.group_id, uid, role_id)
        self.run(work, lambda _: self.set_status("Rolle aktualisiert."))

    # ---------- Audit-Log ----------
    def build_audit(self):
        tab = self.tabs.tab("Audit-Log")
        bar = ctk.CTkFrame(tab, fg_color="transparent")
        bar.pack(fill="x", pady=5)
        ctk.CTkButton(bar, text="Log laden (letzte 100)", command=self.load_audit, width=170).pack(side="left", padx=5)
        frame, self.tree_audit = make_tree(tab, ("Zeit", "Akteur", "Ereignis", "Beschreibung"), (140, 160, 160, 440))
        frame.pack(fill="both", expand=True)

    def load_audit(self):
        def done(res):
            self.tree_audit.delete(*self.tree_audit.get_children())
            for e in res.results:
                self.tree_audit.insert("", "end", values=(
                    str(getattr(e, "created_at", ""))[:16],
                    getattr(e, "actor_display_name", "") or "",
                    getattr(e, "event_type", "") or "",
                    getattr(e, "description", "") or "",
                ))
            self.set_status(f"{len(res.results)} Log-Einträge geladen.")
        self.run(lambda: self.groups.get_group_audit_logs(self.group_id, n=100, offset=0), done)


if __name__ == "__main__":
    App().mainloop()
