import shutil
from pathlib import Path

from vrcgm.core.logwatcher import LogParser, LogWatcher

DATA = Path(__file__).parent / "data"


def test_parser_live_events():
    p = LogParser()
    p.live = True
    p.feed("2026.10.02 12:00:00 Debug - [Behaviour] Joining wrld_a:1~region(eu)")
    p.feed("2026.10.02 12:00:01 Debug - [Behaviour] Entering Room: Testwelt")
    p.feed("2026.10.02 12:00:02 Debug - [Behaviour] OnPlayerJoined Bob (usr_abcdef12-0000-0000-0000-000000000000)")
    assert p.location == "wrld_a:1~region(eu)" and p.world_name == "Testwelt"
    assert list(p.players) == ["usr_abcdef12-0000-0000-0000-000000000000"]
    assert [e["kind"] for e in p.events] == ["join", "instance"]
    p.feed("2026.10.02 12:00:03 Debug - [Behaviour] OnPlayerLeft Bob (usr_abcdef12-0000-0000-0000-000000000000)")
    assert p.players == {}
    p.feed("2026.10.02 12:00:04 Debug - [Behaviour] OnLeftRoom")
    assert p.location == ""


def test_watcher_initial_read_has_no_event_flood(tmp_path):
    shutil.copy(DATA / "output_log_2026-10-02_12-00-00.txt", tmp_path)
    w = LogWatcher(tmp_path, autostart=False)
    w.poll()
    s = w.snapshot()
    assert s["location"].startswith("wrld_abc:12345")
    assert s["world_name"] == "Gruppenwelt"
    names = sorted(p["name"] for p in s["players"])
    assert names == ["Anna", "Ich"]
    assert s["events"] == []  # Verlauf erzeugt keine Ereignisse
    assert s["synced"]


def test_watcher_tails_new_lines(tmp_path):
    f = tmp_path / "output_log_2026-10-02_12-00-00.txt"
    shutil.copy(DATA / f.name, f)
    w = LogWatcher(tmp_path, autostart=False)
    w.poll()
    with open(f, "a", encoding="utf-8") as fh:
        fh.write("2026.10.02 12:20:00 Debug      -  [Behaviour] OnPlayerJoined Neu (usr_33333333-3333-3333-3333-333333333333)\n")
        fh.write("2026.10.02 12:20:01 Debug      -  [Behaviour] OnPlayerLeft Anna (usr_22222222-2222-2222-2222-222222222222)\n")
        fh.write("2026.10.02 12:20:02 Debug      -  [Behaviour] OnPlayerJoined Halb")  # unvollständige Zeile
    w.poll()
    s = w.snapshot()
    assert sorted(p["name"] for p in s["players"]) == ["Ich", "Neu"]
    assert [e["kind"] for e in s["events"]] == ["leave", "join"]
    with open(f, "a", encoding="utf-8") as fh:
        fh.write(" (usr_44444444-4444-4444-4444-444444444444)\n")
    w.poll()
    assert "Halb" in [p["name"] for p in w.snapshot()["players"]]


def test_watcher_switches_to_newer_log(tmp_path):
    import os
    import time
    old = tmp_path / "output_log_2026-10-02_12-00-00.txt"
    shutil.copy(DATA / old.name, old)
    w = LogWatcher(tmp_path, autostart=False)
    w.poll()
    new = tmp_path / "output_log_2026-10-02_13-00-00.txt"
    new.write_text("2026.10.02 13:00:00 Debug - [Behaviour] Joining wrld_new:1\n", encoding="utf-8")
    t = time.time() + 10
    os.utime(new, (t, t))
    w.poll()
    s = w.snapshot()
    assert s["location"] == "wrld_new:1" and s["players"] == [] and s["events"] == []


def test_missing_log_dir(tmp_path):
    w = LogWatcher(tmp_path / "gibtsnicht", autostart=False)
    w.poll()
    assert "Keine VRChat-Logdatei" in w.snapshot()["error"]
