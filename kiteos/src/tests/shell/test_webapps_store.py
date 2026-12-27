"""Web Apps: the records and launchers (kitewebapps/store.py), one browser at a
time (lock.py), and Brave's settings for an app (brave.py)."""
import json
import os
import shlex
import subprocess
import sys
import time

import pytest

pytest.importorskip("gi")
from webapps_common import BRAVE, KITE, PROGRAM, home, record  # noqa: E402
from kitewebapps import brave, lock, made, store  # noqa: E402


@pytest.fixture(autouse=True)
def place(tmp_path, monkeypatch):
    return home(tmp_path, monkeypatch)


def launcher(ident):
    with open(store.launcher_path(ident), encoding="utf-8") as f:
        return f.read()


def test_an_id_is_letters_and_digits_only():
    for name in ("WhatsApp Web", "../../etc", "Ångström", "漢字", "", "a" * 90, "x; rm -rf ~"):
        assert store.is_id(store.new_id(name)), name
    assert store.new_id("WhatsApp Web").startswith("whatsapp") and store.new_id("漢字").startswith("app")
    for bad in ("", "a", "../x", "A1234", "a-b-c", "abcd\n", "a" * 25, None, 7):
        assert not store.is_id(bad)


def test_the_launcher_has_nothing_of_the_site_in_its_commands(monkeypatch):
    monkeypatch.setattr(store, "PROGRAM", PROGRAM)
    app = made.add("https://chat.example.org/a?b=%22;$(x)&c='d'", name="Evil\nExec=rm -rf ~\n[Desktop Action x]\\")
    text = launcher(app["id"])
    commands = [line for line in text.split("\n") if line.startswith("Exec=")]
    assert commands == ["Exec=%s open %s %%u" % (PROGRAM, app["id"]),
                        "Exec=%s check %s --now --tell" % (PROGRAM, app["id"]), "Exec=/usr/bin/kite-webapps --app " + app["id"]]
    assert text.count("[Desktop Action") == 2 + 1 and "\n[Desktop Action x]" not in text       # (once in the name, as words)
    from gi.repository import Gio
    info = Gio.DesktopAppInfo.new_from_filename(store.launcher_path(app["id"]))
    assert info.get_name() == "Evil Exec=rm -rf ~ [Desktop Action x]\\" and info.list_actions() == ["check", "settings"]
    assert shlex.split(info.get_commandline())[2] == app["id"]
    if subprocess.run(["which", "desktop-file-validate"], stdout=subprocess.DEVNULL).returncode == 0:
        assert "error" not in subprocess.run(["desktop-file-validate", store.launcher_path(app["id"])], stdout=subprocess.PIPE, text=True).stdout


@pytest.mark.parametrize("bad", ["javascript:alert(1)", "file:///etc/passwd", "https://", "https://a b/", "https://x\"y/", "x", "", "https://u:p@h/",
                                 "https://a/\nExec=x"])
def test_only_web_addresses(bad):
    assert store.web_address(bad) is None
    with pytest.raises(ValueError):
        made.add(bad, name="x")
    assert store.ids() == []


def test_a_record_somebody_damaged():
    os.makedirs(store.config_dir())
    path = os.path.join(store.config_dir(), "chat1.json")
    for text in ("", "[]", "{", '{"url": 7}', '{"name": "x"}', "\0\0\0", '{"url": "file:///x"}', "[" * 100000):
        with open(path, "w") as f:
            f.write(text)
        assert store.load("chat1") is None and store.every_app() == []
    with open(path, "w") as f:
        json.dump({"url": "https://a.example/", "every": "x", "longest": 99, "background": "always?", "metered": 1, "name": ["x"], "icon": "../../x"}, f)
    app = store.load("chat1")
    assert (app["every"], app["longest"], app["background"], app["metered"], app["name"]) == (15, 3, "off", False, "Web app")
    assert store.icon_of(app) == "kite-webapps"
    assert store.load("../chat1") is None


def test_windows_are_told_apart_by_the_end_of_their_app_id():
    app = record(store, url="https://chat.example.org/a/b?c")
    assert store.window_class(app) == "brave-chat.example.org__a_b-kite-webapp-chat1"
    assert store.of_window(store.window_class(app)) == "kite-webapp-chat1"
    assert store.of_window("brave-chat.example.org__room_7-kite-webapp-chat1") == "kite-webapp-chat1"
    for other in ("brave-browser", "", None, "brave-a__-Default", "brave-a__-kite-webapp-../x"):
        assert store.of_window(other) is None


HALF = "\ud83d"                    # half an emoji, as a site leaves it that cuts a preview by its length


def test_a_strangers_text_is_made_whole():
    assert store.whole("a" + HALF + "…") == "a\ufffd…" and store.whole("\ud83d\ude00") == "\U0001f600"
    assert store.whole("x\0y\x1b\u202ez\nnext\tone") == "xyz\nnext\tone" and store.whole(None) == ""
    assert store.whole("שלום\u200f 👩‍💻") == "שלום\u200f 👩‍💻"          # marks that belong to the words stay
    assert HALF not in store.clean("x" + HALF)
    england = "\U0001f3f4" + "".join(chr(0xE0000 + ord(c)) for c in "gbeng") + "\U000e007f"
    assert store.clean("face \U0001fae9 \U0001facf " + england) == "face \U0001fae9 \U0001facf " + england     # newer than this Python
    assert store.clean("a\uffff\ufdd0\ue000\u202e\u200eb") == "ab"
    store.note("chat1", tags={"a" + HALF: 5}, when=7)                     # and what got through all the same does not stop the writing
    assert store.state("chat1")["when"] == 7


def test_removing_leaves_nothing(tmp_path):
    app = made.add("https://chat.example.org/", name="Chat")
    brave.prepare(app)
    store.note(app["id"], when=5)
    os.close(lock.take(app["id"], "check"))
    assert len(sum([[os.path.join(d, n) for n in f] for d, _s, f in os.walk(tmp_path)], [])) >= 6
    store.remove(app["id"])
    left = [os.path.join(d, n) for d, _s, f in os.walk(tmp_path) for n in f if app["id"] in os.path.join(d, n)]
    assert left == [] and store.ids() == [] and not os.path.exists(store.data_dir(app["id"]))


def test_clearing_keeps_the_app():
    app = made.add("https://chat.example.org/", name="Chat")
    brave.prepare(app)
    store.note(app["id"], when=5)
    store.forget_data(app["id"])
    assert store.load(app["id"]) and os.path.isfile(store.icon_of(app)) and not os.path.exists(store.profile_dir(app["id"]))
    assert store.state(app["id"])["when"] == 0


def test_a_name_changes_its_letter_and_a_picture_stays():
    app = made.add("https://chat.example.org/", name="Chat")
    first = store.icon_of(app)
    app = made.rename(app, "Work")
    assert store.icon_of(app) != first and not os.path.exists(first)
    assert "Name=Work\n" in launcher(app["id"]) and "Icon=" + store.icon_of(app) in launcher(app["id"])
    assert made.rename(app, " \n ") == app


# ---- the browser's settings
def test_the_profile_is_its_own_and_only_the_owner_can_look():
    app = record(store)
    brave.prepare(app)
    assert os.stat(store.profile_dir("chat1")).st_mode & 0o777 == 0o700
    with open(os.path.join(store.profile_dir("chat1"), "kite-webapp-chat1", "Preferences")) as f:
        have = json.load(f)
    allowed = have["profile"]["content_settings"]["exceptions"]["notifications"]
    assert allowed == {"https://chat.example.org:443,*": {"setting": 1}} and have["profile"]["exit_type"] == "Normal"


def test_what_the_person_set_in_brave_stays():
    app = record(store)
    path = os.path.join(store.profile_dir("chat1"), "kite-webapp-chat1", "Preferences")
    store.write(path, json.dumps({"browser": {"zoom": 2}, "profile": {"content_settings": {"exceptions": {
        "notifications": {"https://other.example:443,*": {"setting": 2}}, "sound": {"a": 1}}}}}))
    brave.prepare(dict(app, notifications=False))
    with open(path) as f:
        have = json.load(f)
    rules = have["profile"]["content_settings"]["exceptions"]
    assert have["browser"]["zoom"] == 2 and rules["sound"] == {"a": 1}
    assert rules["notifications"] == {"https://other.example:443,*": {"setting": 2}, "https://chat.example.org:443,*": {"setting": 2}}


def test_what_a_killed_browser_left_does_not_stop_the_next():
    app = record(store)
    os.makedirs(store.profile_dir("chat1"))
    os.symlink("another-computer-77", os.path.join(store.profile_dir("chat1"), "SingletonLock"))
    brave.prepare(app)
    assert not os.path.lexists(os.path.join(store.profile_dir("chat1"), "SingletonLock"))


def test_the_same_browser_with_and_without_a_window(monkeypatch):
    app = record(store)
    window, hidden = brave.window_command("b", app), brave.hidden_command("b", app, "Agent")
    shared = brave.common("b", "chat1")
    assert window[:len(shared)] == hidden[:len(shared)] == shared and window[-1] == "--app=https://chat.example.org/"
    assert not any("debugging" in a or "headless" in a or "password-store" in a for a in window)
    assert "--remote-debugging-pipe" in hidden and not any("debugging-port" in a or "password-store" in a for a in hidden)
    monkeypatch.setenv("KITE_WEBAPPS_BROWSER", BRAVE)
    known = brave.learn(brave.find())
    assert "Headless" not in known["agent"] and "Chrome/159" in known["agent"] and known["hints"]["brands"][0]["brand"] == "Brave"
    monkeypatch.setattr(brave, "HIDDEN", ("never started",))
    assert brave.learn(brave.find(), start=None) == known               # known until Brave is another one


def test_without_a_browser(monkeypatch):
    monkeypatch.delenv("KITE_WEBAPPS_BROWSER", raising=False)
    assert brave.find(which=lambda _n: None) is None
    assert brave.find(which=lambda n: "/usr/bin/" + n if n == "chromium" else None) == "/usr/bin/chromium"


# ---- taking turns
def test_one_at_a_time_and_free_when_the_holder_dies():
    code = ("import sys,time; sys.path[:0]=%r; from kitewebapps import lock; fd=lock.take('chat1','check'); print('ok',flush=True); time.sleep(60)"
            % ([os.path.join(KITE, "webapps"), os.path.join(KITE, "shell")],))
    other = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE)
    assert other.stdout.readline() == b"ok\n"
    assert lock.read("chat1") == ("check", other.pid) and lock.take("chat1", "window") is None
    other.kill()
    other.wait()
    assert lock.holder("chat1") is None
    fd = lock.take("chat1", "window")
    assert fd is not None and lock.holder("chat1") == "window"
    os.close(fd)


def test_asking_who_has_it_never_keeps_anybody_out():
    """read() holds the lock for a blink: a take() at that instant must not fail."""
    code = ("import sys; sys.path[:0]=%r; from kitewebapps import lock\nfor _ in range(4000): lock.read('chat1')" % ([os.path.join(KITE, "webapps"), os.path.join(KITE, "shell")],))
    os.close(lock.take("chat1", "check"))
    others = [subprocess.Popen([sys.executable, "-c", code]) for _ in range(2)]
    missed, end = 0, time.monotonic() + 10
    while any(o.poll() is None for o in others) and time.monotonic() < end:
        fd = lock.take("chat1", "check")
        missed += fd is None
        if fd is not None:
            os.close(fd)
    for o in others:
        o.kill()
        o.wait()
    assert missed == 0
