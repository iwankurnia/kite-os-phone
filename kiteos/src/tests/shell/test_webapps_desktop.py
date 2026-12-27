"""Web apps on the rest of the desktop: the taskbar, Start, Task Manager, the
notifications of an open window, and what a click on a message does."""
import importlib.machinery
import importlib.util
import os

import pytest

pytest.importorskip("gi")
from webapps_common import KITE, home, record  # noqa: E402
from kiteshell import notify, startcommands, startdata, taskbar, webapps  # noqa: E402
from kitewebapps import store  # noqa: E402

ID = "kite-webapp-chat1"


def test_two_apps_of_one_site_have_two_buttons_whatever_page_they_began_with():
    index = taskbar.build_index([("brave-browser.desktop", None, "/usr/bin/brave-browser-stable %U"),
                                 (ID + ".desktop", "brave-a.org__-" + ID, "/usr/lib/kite/webapps/kite-webapp open chat1 %u"),
                                 ("kite-webapp-chat2.desktop", "brave-a.org__-kite-webapp-chat2", "/usr/lib/kite/webapps/kite-webapp open chat2 %u")])
    assert taskbar.match_app(["brave-a.org__-kite-webapp-chat1"], index) == ID + ".desktop"
    assert taskbar.match_app(["brave-a.org__room_7-kite-webapp-chat2"], index) == "kite-webapp-chat2.desktop"
    assert taskbar.match_app(["brave-a.org__-kite-webapp-gone9"], index) is None
    assert taskbar.match_app(["brave-browser"], index) == "brave-browser.desktop"


def test_starts_pins_of_a_removed_app_go_and_others_stay():
    cfg = {"order": [], "folders": {}, "known": [], "recent": [], "pinned": [ID + ".desktop", "phone.x.desktop", "a.desktop"], "pins_made": True}
    apps = [{"id": "a.desktop", "name": "A", "categories": [], "phone": "", "exec": "a"}]
    assert startdata.sync_config(cfg, apps)["pinned"] == ["phone.x.desktop", "a.desktop"]


def test_ending_one_from_start_ends_only_that_one(monkeypatch):
    app = {"id": ID + ".desktop", "name": "Chat", "command": "/usr/lib/kite/webapps/kite-webapp open chat1 %u", "wmclass": "brave-a.org__-" + ID}
    of = {10: ID, 11: ID, 20: "kite-webapp-chat2", 21: "kite-webapp-chat2", 30: None}
    monkeypatch.setattr(webapps, "of_pid", of.get)

    def process(name, ppid):
        return {"name": name, "comm": name[:15], "ppid": ppid, "start": 1, "cgroup": ""}
    procs = {10: process("kite-webapp", 1), 11: process("brave", 10), 20: process("kite-webapp", 1), 21: process("brave", 20), 30: process("brave", 1)}
    assert startcommands.running(app, procs, own=999) == ([10, 11], 1)
    assert startcommands.short_name(app) == "Chat"


# ---- Task Manager
@pytest.fixture(scope="module")
def tasks():
    path = os.path.join(os.path.dirname(os.path.dirname(KITE)), "bin", "kite-tasks")
    loader = importlib.machinery.SourceFileLoader("kite_tasks_webapps", path)
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    return module


def test_task_manager_calls_it_by_its_name(tasks, tmp_path, monkeypatch):
    home(tmp_path, monkeypatch)
    record(store, name="Chat at work")
    index = tasks.AppIndex([os.path.dirname(store.launcher_path("chat1"))])
    assert index.find_id("brave-chat.example.org__room_7-kite-webapp-chat1")["name"] == "Chat at work"

    class P:
        def __init__(self, pid, ppid, exe, *argv):
            self.pid, self.ppid, self.exe, self.argv, self.uid = pid, ppid, exe, list(argv), 1000
            self.comm, self.start, self.state, self.cgroup = os.path.basename(exe)[:15], pid, "S", ""
    brave = "/opt/brave.com/brave/brave"
    procs = {p.pid: p for p in (
        P(50, 1, "/usr/bin/python3.13", "/usr/bin/python3", "-I", "/usr/lib/kite/webapps/kite-webapp", "stay", "chat1"),
        P(51, 50, brave, brave + " --user-data-dir=/home/a/.local/share/kite/webapps/chat1/profile --headless=new"),
        P(60, 1, brave, brave, "--user-data-dir=/home/a/.config/BraveSoftware"))}
    groups = {g["key"]: g for g in tasks.group_processes(procs, 1000, index, window_pids=set())}
    assert groups["50:50"]["name"] == "Chat at work" and groups["50:50"]["pids"] == [50, 51] and groups["50:50"]["kind"] == "background"
    assert groups["60:60"]["name"] != "Chat at work"


# ---- notifications
def note(**more):
    return notify.Note(**dict({"app": "Brave", "summary": "Ann", "body": "chat.example.org\nhello", "desktop_entry": "brave-browser",
                               "icon": "file:///tmp/logo.png", "actions": ["default", "Activate", "settings", "Settings", "inline-reply", "Reply"]}, **more))


def test_a_windows_message_is_the_apps_own():
    n = note()
    notify.as_web_app(n, {"id": "chat1", "name": "Chat", "url": "https://chat.example.org/x", "notifications": True})
    assert (n.app, n.desktop_entry, n.icon, n.body) == ("Chat", ID, "", "hello")
    assert n.actions == ["default", "Activate", "inline-reply", "Reply"] and n.reply is not None
    n = note(body="elsewhere.example\nhello")                           # (words that only look like it stay)
    notify.as_web_app(n, {"id": "chat1", "name": "Chat", "url": "https://chat.example.org/x", "notifications": True})
    assert n.body == "elsewhere.example\nhello"


def test_a_messages_address_is_kept_with_it():
    n = note(address="https://chat.example.org/room/7")
    rec = notify.from_saved(notify.saved_form(n.record() | {"id": 5}))
    assert rec["address"] == "https://chat.example.org/room/7"
    for bad in ("file:///etc/passwd", "javascript:alert(1)", "https://a b", "", "https://x\nExec=y", "x" * 9000):
        assert note(address=bad).address == ""
    assert notify.from_saved({"id": 5, "address": "file:///x"})["address"] == "" and notify.from_saved({"id": 5})["address"] == ""


def test_a_click_opens_the_app_at_the_address():
    asked = []

    class Info:
        launch = launch_uris = lambda _self, what, _context: asked.append(what)
    notify.launch(Info(), "https://chat.example.org/room/7", None)
    notify.launch(Info(), "", None)
    assert asked == [["https://chat.example.org/room/7"], []]
