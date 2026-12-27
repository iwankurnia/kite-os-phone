"""Answering a message from its notification (kiteshell.notify, kiteshell.replybox). The card, the list and both
keyboards were seen in the sandbox desktop; here the server on a private bus, with Do not disturb on (no cards)."""
import json
import os
import shutil
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SHELL = os.path.normpath(os.path.join(HERE, "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "shell"))
sys.path.insert(0, SHELL)
from kiteshell import notify, replybox  # noqa: E402

CHAT = ("default", "Open", "inline-reply", "Reply", "mute", "Mute")

SERVER = """
import json, sys
sys.path.insert(0, %r)
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib
from kiteshell import notify
app = Gio.Application(application_id="org.kiteos.Test")
app.register(None)
bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
server = notify.start(app)
server.store.last_id = 0          # (else they go on from the clock)
server.on_dnd(app.lookup_action("do-not-disturb"), GLib.Variant("b", True))
ask = ("org.freedesktop.Notifications", "/org/freedesktop/Notifications", "org.freedesktop.Notifications")
loop, heard, private, ids = GLib.MainLoop(), [], [], {}
# (the sender has a connection of its own: it can leave)
other = Gio.DBusConnection.new_for_address_sync(Gio.dbus_address_get_for_bus_sync(Gio.BusType.SESSION, None),
    Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None)
# BUS is a stranger that listens to everything; what only the sender hears is in PRIVATE
bus.signal_subscribe(None, ask[2], None, ask[1], None, 0, lambda *a: heard.append([a[4]] + list(a[5].unpack())))
other.signal_subscribe(None, ask[2], "NotificationReplied", ask[1], None, 0, lambda *a: private.append(list(a[5].unpack())))

def spin(ms=120):
    GLib.timeout_add(ms, loop.quit)
    loop.run()

def send(name, actions, replaces=0):
    def sent(b, r):
        ids[name] = b.call_finish(r).unpack()[0]
    other.call(*ask, "Notify", GLib.Variant("(susssasa{sv}i)", ("Chat", replaces, "", name, "text", list(actions), {}, -1)), None, 0, 2000, None, sent)
    spin()

def told():
    out, heard[:] = list(heard), []
    return out
out = {}
%s
print(json.dumps(out))
"""


def run(code, tmp_path):
    env = dict(os.environ, XDG_STATE_HOME=str(tmp_path / "state"), XDG_CONFIG_HOME=str(tmp_path / "config"), GDK_BACKEND="none")
    done = subprocess.run(["dbus-run-session", "--", sys.executable, "-c", SERVER % (SHELL, code)], capture_output=True, text=True,
                          timeout=40, env=env)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.splitlines()[-1])


bus = pytest.mark.skipif(not shutil.which("dbus-run-session"), reason="no private bus")


@bus
def test_only_a_message_that_takes_an_answer_stays_alive(tmp_path):
    out = run("""
send("plain", ("default", "Open")); out["plain"] = told()
send("chat", %r); out["chat"] = told(); n = ids["chat"]
out["list"] = [r["reply"] is not None for r in server.history()]
out["empty"] = server.reply(n, "  ")
out["sent"] = server.reply(n, " yes "); spin(); out["answer"] = told(); out["private"] = list(private)
out["twice"] = server.reply(n, "yes"); spin(); out["after"] = told()
out["unread"] = [notify.is_unread(r) for r in server.history()]
""" % (CHAT,), tmp_path)
    assert out["plain"] == [["NotificationClosed", 1, notify.EXPIRED]]
    assert out["chat"] == [] and out["list"] == [True, False]
    assert out["empty"] is False and out["sent"] is True and out["twice"] is False
    assert out["private"] == [[2, "yes"]]                   # the app that asked, and nobody else, hears the words
    assert out["answer"] == [["NotificationClosed", 2, notify.DISMISSED]] and out["after"] == []
    assert out["unread"] == [False, True]


def test_on_a_phone_a_tap_reaches_the_sender_as_long_as_it_stands_in_the_list(tmp_path):
    out = run("""
notify.PAUSES = True
send("plain", ("default", "Open")); send("nothing", ()); out["up"] = told()
out["answers"] = [server.takes_answer(n) for n in ids.values()]
server.invoke(ids["plain"], "default"); spin(); out["tapped"] = told()
""", tmp_path)
    assert out["up"] == [["NotificationClosed", 2, notify.EXPIRED]] and out["answers"] == [False, False]
    assert out["tapped"] == [["ActionInvoked", 1, "default"], ["NotificationClosed", 1, notify.DISMISSED]]


@bus
@pytest.mark.parametrize("end,want", [
    ("server.dismiss(n)", [["NotificationClosed", 1, notify.DISMISSED]]),
    ("server.clear_history()", [["NotificationClosed", 1, notify.DISMISSED]]),
    ("server.invoke(n, 'mute')", [["ActionInvoked", 1, "mute"], ["NotificationClosed", 1, notify.DISMISSED]]),
    ("other.call(*ask, 'CloseNotification', GLib.Variant('(u)', (n,)), None, 0, 2000, None, None)", [["NotificationClosed", 1, notify.CLOSED]]),
    ("other.close_sync(None)", []),
    ("server.mark_read([n])", None)])
def test_when_it_is_over_for_the_sender(tmp_path, end, want):
    out = run("""
send("chat", %r); n = ids["chat"]; told()
%s; spin(250)
out["told"] = told(); out["alive"] = len(server.alive); out["watches"] = len(server.senders)
out["reply"] = [r["reply"] is not None for r in server.history()]
""" % (CHAT, end), tmp_path)
    if want is None:                                        # read is not over: it can still be answered
        assert out == {"told": [], "alive": 1, "watches": 1, "reply": [True]}
    else:
        assert out["told"] == want and out["alive"] == out["watches"] == 0 and True not in out["reply"]


def test_what_a_note_says_about_answers():
    note = notify.Note(app="Chat", actions=CHAT, sender=":1.5", reply_hint="Message Anna")
    assert note.record()["reply"] == {"hint": "Message Anna", "send": ""}
    assert note.record()["actions"] == [("default", ""), ("mute", "Mute")]          # not a button like the others
    assert notify.Note(actions=("a", "inline-reply")).reply is None                 # a label that says so is none
    assert "reply" not in notify.saved_form(note.record()) and "sender" not in notify.saved_form(note.record())
    assert "inline-reply" in notify.CAPABILITIES


def test_an_answer_that_outlives_its_sender_is_kept_with_the_list():
    """"x-kite-lasting": the phone's calls and texts, whose service knows its numbers after a restart."""
    note = notify.Note(app="Messages", actions=CHAT, sender=":1.5", reply_hint="Reply", lasting=True)
    note.id = 7
    again = notify.from_saved(notify.saved_form(note.record()))
    assert again["reply"] == {"hint": "Reply", "send": "", "lasting": True} and "sender" not in again
    assert "reply" not in notify.from_saved(dict(notify.saved_form(note.record()), reply={"hint": "x"}))


def test_the_fields_hint():
    assert replybox.hint_words({"hint": "Message\n Anna"}, "Anna") == "Message Anna"
    assert replybox.hint_words({"hint": ""}, "Anna") == "Reply to Anna" and replybox.hint_words(None, "") == "Reply"
    assert len(replybox.hint_words({}, "x" * 200)) < 60


def test_a_buttons_click_is_not_a_click_on_the_card_too():
    """GTK hands the click on: "Mute" on a card also opened the app."""
    with open(notify.__file__, encoding="utf-8") as f:
        text = f.read()
    click = text[text.index("def on_click("):text.index("class Notifications(")]
    assert click.index("Gtk.get_event_widget(event)") < click.index('self.owner.invoke(self.note.id, "default")')


def test_the_keyboard_and_the_words_go_to_nobody_else():
    """A second message rebuilds the card while somebody types elsewhere (a password was sent to a chat so); and an answer
    is for the app that asked, not for every program on the bus."""
    with open(notify.__file__, encoding="utf-8") as f:
        text = f.read()
    fill = text[text.index("        def fill(self):"):text.index("        # ---- an answer ----")]
    assert "had = typed is not None and self.owner.win is not None and self.owner.win.is_active()" in fill
    assert "self.start_reply(typed, had)" in fill
    begin = text[text.index("        def start_reply(self"):text.index("        def stop_reply(self")]
    assert begin.index("if keys:") < begin.index("typing(True)") < begin.index("grab_focus")
    assert text.count('emit_dbus("NotificationReplied", GLib.Variant("(us)", (note_id, text)), to)') == 1
