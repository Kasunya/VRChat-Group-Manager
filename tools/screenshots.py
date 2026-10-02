"""Rendert alle Seiten gegen die Fake-API als PNG (Design-Prüfung ohne VRChat-Login).

Aufruf:  .venv\\Scripts\\python tools\\screenshots.py <Zielordner> [Theme-Name]
"""
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from uiharness import build, login_and_open, pump  # noqa: E402

PAGES = ["dashboard", "members", "instances", "moderation", "bans", "requests", "invites", "roles", "posts",
         "audit", "massban", "groupsettings", "settings"]


def main() -> None:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "screenshots")
    out.mkdir(parents=True, exist_ok=True)
    theme_name = sys.argv[2] if len(sys.argv) > 2 else None
    with tempfile.TemporaryDirectory() as tmp:
        app, ctx, win = build(Path(tmp), theme_name)
        ctx.settings.set("animations", False)
        win.show()
        pump(300)
        win.grab().save(str(out / "00-login.png"))
        login_and_open(ctx, win)
        for i, key in enumerate(PAGES, 1):
            win.shell.navigate(key)
            pump(700)
            win.grab().save(str(out / f"{i:02d}-{key}.png"))
        from fakeapi import MEMBERS
        ctx.open_profile.emit(MEMBERS[1]["userId"])
        pump(900)
        win.grab().save(str(out / "20-profile.png"))
        from vrcgm.ui.modpanel import ModerationPanel
        panel = ModerationPanel(ctx, MEMBERS[1]["userId"], "Bjarne", "Test", win)
        panel.show()
        pump(800)
        panel.grab().save(str(out / "21-modpanel.png"))
        panel.close()
        win.close()
        ctx.db.close()
    print("Screenshots in", out.resolve())


if __name__ == "__main__":
    main()
